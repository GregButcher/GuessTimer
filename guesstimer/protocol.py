"""WebSocket protocol (architecture §11).

* Incoming messages (player -> server, host -> server) are validated with Pydantic.
* Outgoing messages are plain dicts built here, so what each screen may see is decided
  in one place: the answer is hidden until ANSWER_REVEALED, other players' guesses until
  GUESSES_SHOWN, totals until the round scoreboard.
"""

import json
from typing import Annotated, Any, Dict, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, TypeAdapter, ValidationError

from guesstimer.config import Config, format_validation_error
from guesstimer.game import Game, Phase
from guesstimer.scoring import ScoringRules, scoring_disclaimer

Number = Union[StrictInt, StrictFloat]

MAX_MESSAGE_BYTES = 4096

# Phases in which the current round's picture is on screen.
ROUND_PHASES = (Phase.GUESSING, Phase.GUESSES_SHOWN, Phase.ANSWER_REVEALED, Phase.ROUND_SCOREBOARD)
RESULT_PHASES = (Phase.GUESSES_SHOWN, Phase.ANSWER_REVEALED, Phase.ROUND_SCOREBOARD)
ANSWER_PHASES = (Phase.ANSWER_REVEALED, Phase.ROUND_SCOREBOARD)
FINAL_PHASES = (Phase.FINAL_REVEAL, Phase.FINISHED)

HOST_ACTIONS = (
    "start_game", "end_round", "reveal_answer", "show_scoreboard",
    "next_picture", "show_final", "reveal_next_rank", "new_game",
)


class ProtocolError(Exception):
    """A message that could not be parsed or validated."""


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- player -> server -----------------------------------------------------------

class JoinMessage(_Message):
    type: Literal["join"]
    name: str = Field(default="", max_length=100)
    token: Optional[str] = Field(default=None, max_length=200)


class GuessDraftMessage(_Message):
    type: Literal["guess_draft"]
    year: Optional[StrictInt] = None
    lat: Optional[Number] = None
    lon: Optional[Number] = None


class SubmitMessage(_Message):
    type: Literal["submit"]
    year: StrictInt
    lat: Number
    lon: Number


PlayerMessage = Annotated[
    Union[JoinMessage, GuessDraftMessage, SubmitMessage], Field(discriminator="type")
]


# --- host -> server ---------------------------------------------------------------

class AuthMessage(_Message):
    type: Literal["auth"]
    host_key: str = Field(max_length=200)


class HostActionMessage(_Message):
    type: Literal[HOST_ACTIONS]  # type: ignore[valid-type]


class KickMessage(_Message):
    type: Literal["kick_player"]
    player_id: str = Field(max_length=100)


HostMessage = Annotated[
    Union[AuthMessage, HostActionMessage, KickMessage], Field(discriminator="type")
]

_player_adapter = TypeAdapter(PlayerMessage)
_host_adapter = TypeAdapter(HostMessage)


def _parse(text: str, adapter: TypeAdapter):
    if len(text.encode("utf-8")) > MAX_MESSAGE_BYTES:
        raise ProtocolError("Message too large.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise ProtocolError("Message is not valid JSON.") from None
    try:
        return adapter.validate_python(data)
    except ValidationError as exc:
        raise ProtocolError(format_validation_error("Invalid message:", exc)) from None


def parse_player_message(text: str):
    return _parse(text, _player_adapter)


def parse_host_message(text: str):
    return _parse(text, _host_adapter)


# --- server -> clients ---------------------------------------------------------------

def error_message(code: str, message: str) -> Dict[str, Any]:
    return {"type": "error", "code": code, "message": message}


def timer_message(remaining_seconds: int) -> Dict[str, Any]:
    return {"type": "timer", "remaining_seconds": remaining_seconds}


def welcome_message(player) -> Dict[str, Any]:
    return {
        "type": "welcome",
        "player_id": player.id,
        "token": player.token,
        "name": player.name,
        "color": player.color,
    }


def client_settings(config: Config) -> Dict[str, Any]:
    """Static settings every screen needs; included in each state snapshot."""
    return {
        "year_min": config.year_min,
        "year_max": config.year_max,
        "round_time_seconds": config.round_time_seconds,
        "map_tile_url": config.map_tile_url,
        "scoring_disclaimer": scoring_disclaimer(ScoringRules.from_config(config)),
    }


def image_url(round_index: int) -> str:
    return f"/api/round-image?round={round_index}"


def build_state(game: Game, settings: Dict[str, Any], viewer_id: Optional[str] = None) -> Dict[str, Any]:
    """Full snapshot of what a screen may show right now.

    ``viewer_id`` is the receiving player's id (None for host screens); it only adds the
    viewer's own current guess so a reloaded page can restore it.
    """
    phase = game.phase
    current = game.current_round
    submitted = set(game.submitted_ids()) if phase is Phase.GUESSING else set()

    state: Dict[str, Any] = {
        "type": "state",
        "phase": phase.value,
        "settings": settings,
        "round": {"number": len(game.rounds), "total": game.total_rounds},
        "remaining_seconds": game.remaining_seconds(),
        "players": [
            {
                "id": p.id,
                "name": p.name,
                "color": p.color,
                "connected": p.connected,
                "submitted": p.id in submitted,
            }
            for p in game.players.values()
        ],
    }

    if phase in ROUND_PHASES:
        picture: Dict[str, Any] = {"image_url": image_url(current.index)}
        if phase in RESULT_PHASES:
            picture["title"] = current.picture.title
            picture["description"] = current.picture.description
        state["picture"] = picture

    if phase in RESULT_PHASES:
        guesses = []
        for player_id in game.players:
            result = current.results[player_id]
            guess = current.guesses.get(player_id)
            shown = result.valid and guess is not None
            guesses.append({
                "player_id": player_id,
                "valid": result.valid,
                "year": guess.year if shown else None,
                "lat": guess.lat if shown else None,
                "lon": guess.lon if shown else None,
            })
        state["guesses"] = guesses

    if phase in ANSWER_PHASES:
        state["answer"] = {
            "year": current.picture.year,
            "lat": current.picture.lat,
            "lon": current.picture.lon,
        }
        state["results"] = [
            {
                "player_id": player_id,
                "valid": result.valid,
                "year_score": result.year_score,
                "location_score": result.location_score,
                "total": result.total,
                "year_diff": result.year_diff,
                "distance_km": None if result.distance_km is None else round(result.distance_km, 1),
            }
            for player_id, result in ((pid, current.results[pid]) for pid in game.players)
        ]

    if phase is Phase.ROUND_SCOREBOARD:
        state["scoreboard"] = [
            {
                "player_id": entry.player_id,
                "position": entry.position,
                "previous_position": current.previous_positions.get(entry.player_id),
                "round_points": current.results[entry.player_id].total,
                "total": entry.total,
            }
            for entry in game.ranking()
        ]

    if phase in FINAL_PHASES:
        state["final"] = {
            "player_count": len(game.players),
            "revealed": [
                {"player_id": e.player_id, "position": e.position, "total": e.total}
                for e in game.revealed_final_entries()
            ],
        }

    if viewer_id is not None and viewer_id in game.players:
        you: Dict[str, Any] = {"player_id": viewer_id, "guess": None}
        if phase is Phase.GUESSING:
            guess = current.guesses.get(viewer_id)
            if guess is not None:
                you["guess"] = {
                    "year": guess.year, "lat": guess.lat, "lon": guess.lon,
                    "submitted": guess.submitted,
                }
        state["you"] = you

    return state
