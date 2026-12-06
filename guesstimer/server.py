"""FastAPI application: HTTP routes (WebSocket endpoints follow in phase 4)."""

from pathlib import Path
from typing import List

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from guesstimer import __version__
from guesstimer.config import Config
from guesstimer.pictures import Picture

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def create_app(config: Config, host_key: str, pictures: List[Picture]) -> FastAPI:
    app = FastAPI(title="GuessTimer", version=__version__, docs_url=None, redoc_url=None)
    app.state.config = config
    app.state.host_key = host_key
    app.state.pictures = pictures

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

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
