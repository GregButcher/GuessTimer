"""The game state machine (architecture §7–§12).

Pure logic: no networking, no asyncio. Time comes from an injectable clock so tests can
fast-forward. The server calls the action methods, then broadcasts the new state, and
calls ``check_timer()`` periodically while a round is running.

Every action validates the current phase and raises ``GameError`` otherwise.
"""

import math
import secrets
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional

from guesstimer.config import Config
from guesstimer.pictures import Picture
from guesstimer.scoring import RankEntry, RoundScore, ScoringRules, rank_players, score_guess

MAX_NAME_LENGTH = 20

# A player who disconnects mid-round still holds the round open this long, so a page
# reload or a short network hiccup doesn't end the round for everyone.
RECONNECT_GRACE_SECONDS = 5

# Distinct, festive-friendly marker colours; generated hues are used beyond this list.
PLAYER_COLORS = [
    "#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4",
    "#f032e6", "#bfef45", "#469990", "#9a6324", "#800000", "#000075",
]


class Phase(str, Enum):
    LOBBY = "lobby"
    GUESSING = "guessing"
    GUESSES_SHOWN = "guesses_shown"
    ANSWER_REVEALED = "answer_revealed"
    ROUND_SCOREBOARD = "round_scoreboard"
    FINAL_REVEAL = "final_reveal"
    FINISHED = "finished"


class GameError(Exception):
    """An action that is not allowed. ``code`` is sent to the client."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Player:
    id: str
    token: str
    name: str
    color: str
    connected: bool = True
    total: int = 0
    disconnected_at: Optional[float] = None


@dataclass
class Guess:
    year: Optional[int] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    submitted: bool = False

    @property
    def complete(self) -> bool:
        return self.year is not None and self.lat is not None and self.lon is not None


@dataclass
class Round:
    index: int
    picture: Picture
    deadline: float
    guesses: Dict[str, Guess] = field(default_factory=dict)
    # Filled when the round closes:
    closed: bool = False
    results: Dict[str, RoundScore] = field(default_factory=dict)
    previous_positions: Dict[str, int] = field(default_factory=dict)

    def guess_of(self, player_id: str) -> Guess:
        return self.guesses.setdefault(player_id, Guess())


class Game:
    def __init__(
        self,
        pictures: List[Picture],
        rules: ScoringRules,
        max_players: int,
        round_time_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not pictures:
            raise ValueError("a game needs at least one picture")
        self.pictures = list(pictures)
        self.rules = rules
        self.max_players = max_players
        self.round_time_seconds = round_time_seconds
        self._clock = clock

        self.phase = Phase.LOBBY
        self.players: Dict[str, Player] = {}  # insertion order = join order
        self.rounds: List[Round] = []
        self.final_revealed = 0  # number of final ranking rows revealed so far

    @classmethod
    def from_config(cls, config: Config, pictures: List[Picture], **kwargs) -> "Game":
        return cls(
            pictures,
            ScoringRules.from_config(config),
            max_players=config.max_players,
            round_time_seconds=config.round_time_seconds,
            **kwargs,
        )

    # ------------------------------------------------------------------ queries

    @property
    def current_round(self) -> Optional[Round]:
        return self.rounds[-1] if self.rounds else None

    @property
    def total_rounds(self) -> int:
        return len(self.pictures)

    @property
    def is_last_round(self) -> bool:
        return len(self.rounds) == self.total_rounds

    def connected_players(self) -> List[Player]:
        return [p for p in self.players.values() if p.connected]

    def remaining_seconds(self) -> int:
        """Whole seconds left in the running round (rounded up), 0 otherwise."""
        if self.phase is not Phase.GUESSING:
            return 0
        return max(0, math.ceil(self.current_round.deadline - self._clock()))

    def submitted_ids(self) -> List[str]:
        current = self.current_round
        if current is None:
            return []
        return [pid for pid, guess in current.guesses.items() if guess.submitted]

    def ranking(self) -> List[RankEntry]:
        return rank_players({pid: p.total for pid, p in self.players.items()})

    def final_reveal_order(self) -> List[RankEntry]:
        """Final ranking in reveal order: last place first, winner last."""
        return list(reversed(self.ranking()))

    def revealed_final_entries(self) -> List[RankEntry]:
        return self.final_reveal_order()[: self.final_revealed]

    def player_by_token(self, token: str) -> Optional[Player]:
        given = token.encode("utf-8")
        for player in self.players.values():
            if secrets.compare_digest(player.token.encode("utf-8"), given):
                return player
        return None

    # ------------------------------------------------------------------ players

    def join(self, name: str, token: Optional[str] = None) -> Player:
        """Join the lobby, or reconnect with a token in any phase."""
        if token:
            player = self.player_by_token(token)
            if player is not None:
                player.connected = True
                player.disconnected_at = None
                return player

        if self.phase is not Phase.LOBBY:
            raise GameError("game_running", "The game has already started.")

        name = (name or "").strip()
        if not 1 <= len(name) <= MAX_NAME_LENGTH:
            raise GameError("invalid_name", f"Name must be 1-{MAX_NAME_LENGTH} characters.")
        if any(p.name.casefold() == name.casefold() for p in self.players.values()):
            raise GameError("name_taken", f"The name '{name}' is already taken.")
        if len(self.players) >= self.max_players:
            raise GameError("game_full", "The game is full.")

        player = Player(
            id=uuid.uuid4().hex[:8],
            token=secrets.token_urlsafe(16),
            name=name,
            color=self._free_color(),
        )
        self.players[player.id] = player
        return player

    def disconnect(self, player_id: str) -> None:
        player = self._player(player_id)
        player.connected = False
        player.disconnected_at = self._clock()
        # The round is not closed here: the player gets RECONNECT_GRACE_SECONDS to come
        # back first; check_timer() closes it afterwards if everyone else has submitted.

    def kick_player(self, player_id: str) -> None:
        self._require(Phase.LOBBY)
        self._player(player_id)
        del self.players[player_id]

    # ------------------------------------------------------------------ host actions

    def start_game(self) -> None:
        self._require(Phase.LOBBY)
        # Players who left the lobby page are dropped so they don't count as participants.
        for player_id in [p.id for p in self.players.values() if not p.connected]:
            del self.players[player_id]
        if not self.players:
            raise GameError("no_players", "At least one player must join before starting.")
        self._start_round()

    def end_round(self) -> None:
        self._require(Phase.GUESSING)
        self._close_round()

    def reveal_answer(self) -> None:
        self._require(Phase.GUESSES_SHOWN)
        self.phase = Phase.ANSWER_REVEALED

    def show_scoreboard(self) -> None:
        self._require(Phase.ANSWER_REVEALED)
        self.phase = Phase.ROUND_SCOREBOARD

    def next_picture(self) -> None:
        self._require(Phase.ANSWER_REVEALED, Phase.ROUND_SCOREBOARD)
        if self.is_last_round:
            raise GameError("invalid_action", "That was the last picture - show the final results.")
        self._start_round()

    def show_final(self) -> None:
        self._require(Phase.ANSWER_REVEALED, Phase.ROUND_SCOREBOARD)
        if not self.is_last_round:
            raise GameError("invalid_action", "There are still pictures left.")
        self.final_revealed = 0
        self.phase = Phase.FINAL_REVEAL

    def reveal_next_rank(self) -> None:
        self._require(Phase.FINAL_REVEAL)
        self.final_revealed += 1
        if self.final_revealed >= len(self.players):
            self.final_revealed = len(self.players)
            self.phase = Phase.FINISHED

    def new_game(self) -> None:
        """Back to the lobby with the same players and zero points."""
        self._require(Phase.FINISHED)
        for player in self.players.values():
            player.total = 0
        self.rounds = []
        self.final_revealed = 0
        self.phase = Phase.LOBBY

    # ------------------------------------------------------------------ player actions

    def update_draft(
        self, player_id: str, year: Optional[int], lat: Optional[float], lon: Optional[float]
    ) -> None:
        """Store what the player currently has on screen (used for auto-submit)."""
        self._require(Phase.GUESSING)
        self._player(player_id)
        self._validate(year, lat, lon, require_complete=False)
        guess = self.current_round.guess_of(player_id)
        if guess.submitted:
            raise GameError("already_submitted", "Your guess is already locked in.")
        guess.year, guess.lat, guess.lon = year, lat, lon

    def submit(self, player_id: str, year: int, lat: float, lon: float) -> None:
        self._require(Phase.GUESSING)
        self._player(player_id)
        self._validate(year, lat, lon, require_complete=True)
        guess = self.current_round.guess_of(player_id)
        if guess.submitted:
            raise GameError("already_submitted", "Your guess is already locked in.")
        guess.year, guess.lat, guess.lon, guess.submitted = year, lat, lon, True
        self._close_round_if_everyone_submitted()

    # ------------------------------------------------------------------ timer

    def check_timer(self) -> bool:
        """Close the round if its time is up, or if the only players still missing are
        disconnected ones whose grace period has run out. Returns True if it closed."""
        if self.phase is not Phase.GUESSING:
            return False
        if self._clock() >= self.current_round.deadline:
            self._close_round()
            return True
        return self._close_round_if_everyone_submitted()

    # ------------------------------------------------------------------ internals

    def _start_round(self) -> None:
        index = len(self.rounds)
        self.rounds.append(
            Round(
                index=index,
                picture=self.pictures[index],
                deadline=self._clock() + self.round_time_seconds,
            )
        )
        self.phase = Phase.GUESSING

    def _waiting_for(self, player: Player) -> bool:
        """Whether the round should still wait for this player's guess."""
        if player.connected:
            return True
        return (
            player.disconnected_at is not None
            and self._clock() - player.disconnected_at < RECONNECT_GRACE_SECONDS
        )

    def _close_round_if_everyone_submitted(self) -> bool:
        waiting = [p for p in self.players.values() if self._waiting_for(p)]
        submitted = set(self.submitted_ids())
        # Nobody left to wait for (everyone gone) -> let the timer run out instead.
        if waiting and all(p.id in submitted for p in waiting):
            self._close_round()
            return True
        return False

    def _close_round(self) -> None:
        current = self.current_round
        picture = current.picture
        # Before the first round everyone is tied at 0, so there is no meaningful "previous
        # position" to compare against (it would show everyone but the leader as dropping).
        if current.index > 0:
            current.previous_positions = {e.player_id: e.position for e in self.ranking()}

        for player in self.players.values():
            guess = current.guess_of(player.id)
            if guess.complete:
                guess.submitted = True  # auto-submit a complete draft
                result = score_guess(
                    guess.year, guess.lat, guess.lon,
                    picture.year, picture.lat, picture.lon, self.rules,
                )
            else:
                result = RoundScore(valid=False)
            current.results[player.id] = result
            player.total += result.total

        current.closed = True
        self.phase = Phase.GUESSES_SHOWN

    def _validate(self, year, lat, lon, require_complete: bool) -> None:
        if require_complete and (year is None or lat is None or lon is None):
            raise GameError("invalid_guess", "Pick a year and place a marker first.")
        if (lat is None) != (lon is None):
            raise GameError("invalid_guess", "A location needs both latitude and longitude.")
        if year is not None:
            if isinstance(year, bool) or not isinstance(year, int):
                raise GameError("invalid_guess", "Year must be a whole number.")
            if not self.rules.year_min <= year <= self.rules.year_max:
                raise GameError("invalid_guess", "Year is outside the allowed range.")
        if lat is not None:
            for value, limit in ((lat, 90), (lon, 180)):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise GameError("invalid_guess", "Coordinates must be numbers.")
                if not math.isfinite(value) or not -limit <= value <= limit:
                    raise GameError("invalid_guess", "Coordinates are out of range.")

    def _require(self, *phases: Phase) -> None:
        if self.phase not in phases:
            raise GameError(
                "invalid_action", f"Not possible right now (game phase: {self.phase.value})."
            )

    def _player(self, player_id: str) -> Player:
        try:
            return self.players[player_id]
        except KeyError:
            raise GameError("unknown_player", "Unknown player.") from None

    def _free_color(self) -> str:
        used = {p.color for p in self.players.values()}
        for color in PLAYER_COLORS:
            if color not in used:
                return color
        # Beyond the palette: spread hues with the golden angle.
        hue = (len(self.players) * 137.508) % 360
        return f"hsl({hue:.0f}, 70%, 50%)"
