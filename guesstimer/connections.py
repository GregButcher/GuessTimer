"""Tracks open WebSockets and sends messages to them."""

import asyncio
import logging
from typing import Any, Callable, Dict, Optional, Set

from fastapi import WebSocket

log = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self.players: Dict[str, WebSocket] = {}  # player id -> its current socket
        self.hosts: Set[WebSocket] = set()
        self._send_locks: Dict[WebSocket, asyncio.Lock] = {}

    # --- registration -----------------------------------------------------------

    def register_player(self, player_id: str, ws: WebSocket) -> Optional[WebSocket]:
        """Bind ``ws`` to the player. Returns the player's previous socket, if any."""
        previous = self.players.get(player_id)
        self.players[player_id] = ws
        return previous if previous is not ws else None

    def unregister_player(self, player_id: str, ws: WebSocket) -> bool:
        """Unbind ``ws``. Returns False if the player has meanwhile got a newer socket."""
        self._send_locks.pop(ws, None)
        if self.players.get(player_id) is ws:
            del self.players[player_id]
            return True
        return False

    def add_host(self, ws: WebSocket) -> None:
        self.hosts.add(ws)

    def remove_host(self, ws: WebSocket) -> None:
        self.hosts.discard(ws)
        self._send_locks.pop(ws, None)

    # --- sending ------------------------------------------------------------------

    async def send(self, ws: WebSocket, message: Dict[str, Any]) -> None:
        """Send one JSON message; a dead socket is ignored (its handler cleans it up)."""
        lock = self._send_locks.setdefault(ws, asyncio.Lock())
        async with lock:
            try:
                await ws.send_json(message)
            except Exception:  # noqa: BLE001 - socket already closed
                log.debug("send failed, socket probably closed", exc_info=True)

    async def close(self, ws: WebSocket, code: int, reason: str = "") -> None:
        try:
            await ws.close(code=code, reason=reason)
        except Exception:  # noqa: BLE001 - already closed
            log.debug("close failed, socket probably closed", exc_info=True)

    async def broadcast(self, build: Callable[[Optional[str]], Dict[str, Any]]) -> None:
        """Send a per-recipient message: ``build(player_id)`` for players, ``build(None)`` for hosts."""
        for player_id, ws in list(self.players.items()):
            await self.send(ws, build(player_id))
        for ws in list(self.hosts):
            await self.send(ws, build(None))

    async def broadcast_all(self, message: Dict[str, Any]) -> None:
        await self.broadcast(lambda _viewer: message)
