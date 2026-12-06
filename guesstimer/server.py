"""FastAPI application: HTTP routes, WebSocket endpoints and the round timer."""

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Callable, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from guesstimer import __version__
from guesstimer.config import Config
from guesstimer.connections import ConnectionManager
from guesstimer.game import Game, GameError, Phase
from guesstimer.pictures import Picture
from guesstimer.protocol import (
    ROUND_PHASES,
    AuthMessage,
    GuessDraftMessage,
    JoinMessage,
    KickMessage,
    ProtocolError,
    SubmitMessage,
    build_state,
    client_settings,
    error_message,
    parse_host_message,
    parse_player_message,
    timer_message,
    welcome_message,
)

log = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

# WebSocket close codes (4000-4999 are free for applications).
CLOSE_UNAUTHORIZED = 4401
CLOSE_KICKED = 4403
CLOSE_REPLACED = 4409


def _same_secret(given: str, expected: str) -> bool:
    return secrets.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def create_app(
    config: Config,
    host_key: str,
    pictures: List[Picture],
    *,
    clock: Callable[[], float] = time.monotonic,
    tick_interval: float = 0.2,
) -> FastAPI:
    game = Game.from_config(config, pictures, clock=clock)
    settings = client_settings(config)
    manager = ConnectionManager()
    # Serialises every game action + broadcast; created inside the running event loop.
    lock: Optional[asyncio.Lock] = None

    async def broadcast_state() -> None:
        await manager.broadcast(lambda viewer: build_state(game, settings, viewer))

    async def ticker() -> None:
        """Closes rounds when time is up and sends a timer message whenever the second changes."""
        last_sent = None
        while True:
            await asyncio.sleep(tick_interval)
            try:
                async with lock:
                    if game.phase is not Phase.GUESSING:
                        last_sent = None
                        continue
                    if game.check_timer():
                        last_sent = None
                        await broadcast_state()
                        continue
                    remaining = game.remaining_seconds()
                    if remaining != last_sent:
                        last_sent = remaining
                        await manager.broadcast_all(timer_message(remaining))
            except Exception:  # noqa: BLE001 - keep the timer alive no matter what
                log.exception("timer tick failed")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal lock
        lock = asyncio.Lock()
        task = asyncio.create_task(ticker())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="GuessTimer", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan
    )
    app.state.config = config
    app.state.game = game
    app.state.connections = manager

    @app.middleware("http")
    async def revalidate_pages_and_static(request, call_next):
        # Browsers must re-check pages and JS/CSS on every load (cheap 304 if unchanged),
        # otherwise an updated game can run with a stale cached script.
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # --- HTTP -----------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def player_page() -> FileResponse:
        return FileResponse(WEB_DIR / "player" / "index.html")

    @app.get("/host", include_in_schema=False)
    def host_page() -> FileResponse:
        return FileResponse(WEB_DIR / "host" / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        # Browsers request /favicon.ico automatically; answer with the SVG icon.
        return FileResponse(WEB_DIR / "shared" / "favicon.svg", media_type="image/svg+xml")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/round-image")
    async def round_image(round: int) -> FileResponse:  # noqa: A002 - query parameter name
        """Only ever serves the picture of the round currently on screen; no file names leak."""
        current = game.current_round
        if current is None or current.index != round or game.phase not in ROUND_PHASES:
            raise HTTPException(status_code=404, detail="No such picture right now.")
        return FileResponse(
            current.picture.path,
            media_type=current.picture.media_type,
            headers={"Cache-Control": "no-store"},
        )

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

    # --- player WebSocket ------------------------------------------------------------

    @app.websocket("/ws/player")
    async def player_socket(ws: WebSocket) -> None:
        await ws.accept()
        player_id: Optional[str] = None
        try:
            while True:
                text = await ws.receive_text()
                try:
                    message = parse_player_message(text)
                except ProtocolError as exc:
                    await manager.send(ws, error_message("bad_message", str(exc)))
                    continue

                async with lock:
                    try:
                        if player_id is None:
                            if not isinstance(message, JoinMessage):
                                raise GameError("not_joined", "Join the game first.")
                            player = game.join(message.name, message.token)
                            player_id = player.id
                            previous = manager.register_player(player_id, ws)
                            if previous is not None:
                                await manager.send(previous, error_message(
                                    "replaced", "You opened the game in another window."))
                                await manager.close(previous, CLOSE_REPLACED)
                            await manager.send(ws, welcome_message(player))
                            await broadcast_state()
                        elif isinstance(message, JoinMessage):
                            raise GameError("already_joined", "You have already joined.")
                        elif isinstance(message, GuessDraftMessage):
                            game.update_draft(player_id, message.year, message.lat, message.lon)
                        elif isinstance(message, SubmitMessage):
                            game.submit(player_id, message.year, message.lat, message.lon)
                            await broadcast_state()
                    except GameError as exc:
                        await manager.send(ws, error_message(exc.code, exc.message))
        except WebSocketDisconnect:
            pass
        finally:
            if player_id is not None:
                async with lock:
                    if manager.unregister_player(player_id, ws) and player_id in game.players:
                        game.disconnect(player_id)
                        await broadcast_state()

    # --- host WebSocket --------------------------------------------------------------

    @app.websocket("/ws/host")
    async def host_socket(ws: WebSocket) -> None:
        await ws.accept()
        authenticated = False
        try:
            while True:
                text = await ws.receive_text()
                try:
                    message = parse_host_message(text)
                except ProtocolError as exc:
                    await manager.send(ws, error_message("bad_message", str(exc)))
                    continue

                if not authenticated:
                    if isinstance(message, AuthMessage) and _same_secret(message.host_key, host_key):
                        authenticated = True
                        async with lock:
                            manager.add_host(ws)
                            await manager.send(ws, build_state(game, settings))
                        continue
                    await manager.send(ws, error_message("unauthorized", "Wrong or missing host key."))
                    await manager.close(ws, CLOSE_UNAUTHORIZED)
                    return

                if isinstance(message, AuthMessage):
                    continue  # already authenticated

                async with lock:
                    try:
                        if isinstance(message, KickMessage):
                            game.kick_player(message.player_id)
                            kicked_ws = manager.players.get(message.player_id)
                            if kicked_ws is not None:
                                manager.unregister_player(message.player_id, kicked_ws)
                                await manager.send(kicked_ws, error_message(
                                    "kicked", "The host removed you from the game."))
                                await manager.close(kicked_ws, CLOSE_KICKED)
                        else:
                            getattr(game, message.type)()
                        await broadcast_state()
                    except GameError as exc:
                        await manager.send(ws, error_message(exc.code, exc.message))
        except WebSocketDisconnect:
            pass
        finally:
            manager.remove_host(ws)

    return app
