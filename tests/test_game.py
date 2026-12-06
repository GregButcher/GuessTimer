from pathlib import Path

import pytest

from guesstimer.config import load_config
from guesstimer.game import (
    MAX_NAME_LENGTH,
    PLAYER_COLORS,
    RECONNECT_GRACE_SECONDS,
    Game,
    GameError,
    Phase,
)
from guesstimer.pictures import Picture
from guesstimer.scoring import ScoringRules

RULES = ScoringRules(year_min=1900, year_max=2025)
ROUND_TIME = 60

PICTURES = [
    Picture(0, Path("a.jpg"), year=1989, lat=52.5163, lon=13.3777, title="Berlin"),
    Picture(1, Path("b.jpg"), year=1969, lat=28.5729, lon=-80.6490),
    Picture(2, Path("c.jpg"), year=1973, lat=-33.8568, lon=151.2153),
]


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def game(clock):
    return Game(PICTURES, RULES, max_players=4, round_time_seconds=ROUND_TIME, clock=clock)


def exact(picture):
    return picture.year, picture.lat, picture.lon


def expect_error(code, action, *args):
    with pytest.raises(GameError) as info:
        action(*args)
    assert info.value.code == code
    return info.value


@pytest.fixture
def two_players(game):
    alice = game.join("Alice")
    bob = game.join("Bob")
    return alice, bob


# --- lobby ---------------------------------------------------------------------

def test_new_game_starts_in_lobby(game):
    assert game.phase is Phase.LOBBY
    assert game.total_rounds == 3
    assert game.current_round is None
    assert game.remaining_seconds() == 0


def test_join_assigns_id_token_and_distinct_colors(game):
    a, b = game.join("Alice"), game.join("  Bob  ")
    assert b.name == "Bob"
    assert a.id != b.id and a.token != b.token
    assert (a.color, b.color) == (PLAYER_COLORS[0], PLAYER_COLORS[1])
    assert list(game.players) == [a.id, b.id]


@pytest.mark.parametrize("name", ["", "   ", "x" * (MAX_NAME_LENGTH + 1), None])
def test_invalid_names_rejected(game, name):
    expect_error("invalid_name", game.join, name)


def test_duplicate_name_rejected_case_insensitive(game):
    game.join("Alice")
    expect_error("name_taken", game.join, "ALICE")


def test_game_full(game):
    for name in "ABCD":
        game.join(name)
    expect_error("game_full", game.join, "E")


def test_kicked_player_frees_seat_and_color(game):
    a = game.join("A")
    for name in "BCD":
        game.join(name)
    game.kick_player(a.id)
    e = game.join("E")
    assert e.color == PLAYER_COLORS[0]


def test_colors_beyond_palette_are_generated(clock):
    big = Game(PICTURES, RULES, max_players=20, round_time_seconds=ROUND_TIME, clock=clock)
    players = [big.join(f"P{i}") for i in range(15)]
    assert len({p.color for p in players}) == 15
    assert players[-1].color.startswith("hsl(")


def test_start_requires_players(game):
    expect_error("no_players", game.start_game)
    assert game.phase is Phase.LOBBY


def test_start_drops_players_who_left_the_lobby(game, two_players):
    alice, bob = two_players
    game.disconnect(bob.id)
    game.start_game()
    assert list(game.players) == [alice.id]
    expect_error("game_running", game.join, "Bob", bob.token)


def test_cannot_join_after_start(game, two_players):
    game.start_game()
    expect_error("game_running", game.join, "Carol")


# --- reconnect -------------------------------------------------------------------

def test_reconnect_with_token_keeps_seat_and_score(game, two_players, clock):
    alice, bob = two_players
    game.start_game()
    game.submit(alice.id, *exact(PICTURES[0]))
    game.disconnect(alice.id)
    assert not alice.connected
    again = game.join("whatever", alice.token)
    assert again is alice and alice.connected
    assert alice.total == 0  # round not closed yet
    game.submit(bob.id, 1900, 0.0, 0.0)
    assert alice.total == 200


def test_reconnect_restores_draft(game, two_players):
    alice, _ = two_players
    game.start_game()
    game.update_draft(alice.id, 1950, None, None)
    game.disconnect(alice.id)
    game.join("", alice.token)
    assert game.current_round.guesses[alice.id].year == 1950


def test_unknown_token_in_lobby_joins_as_new_player(game):
    player = game.join("Alice", "not-a-real-token-ü")
    assert player.name == "Alice"


# --- guessing ---------------------------------------------------------------------

def test_start_opens_first_round_with_timer(game, two_players, clock):
    game.start_game()
    assert game.phase is Phase.GUESSING
    assert game.current_round.picture is PICTURES[0]
    assert game.remaining_seconds() == ROUND_TIME
    clock.advance(10.2)
    assert game.remaining_seconds() == 50  # rounded up
    clock.advance(100)
    assert game.remaining_seconds() == 0


def test_round_closes_when_all_connected_players_submitted(game, two_players):
    alice, bob = two_players
    game.start_game()
    game.submit(alice.id, *exact(PICTURES[0]))
    assert game.phase is Phase.GUESSING
    assert game.submitted_ids() == [alice.id]
    game.submit(bob.id, 1999, 48.85, 2.35)
    assert game.phase is Phase.GUESSES_SHOWN
    results = game.current_round.results
    assert results[alice.id].total == 200
    assert results[bob.id].valid and results[bob.id].year_diff == 10
    assert alice.total == 200 and bob.total == results[bob.id].total


def test_disconnected_player_blocks_round_only_for_grace_period(game, two_players, clock):
    alice, bob = two_players
    game.start_game()
    game.submit(alice.id, *exact(PICTURES[0]))
    game.disconnect(bob.id)  # last unsubmitted player leaves
    assert game.phase is Phase.GUESSING
    clock.advance(RECONNECT_GRACE_SECONDS - 0.1)
    assert game.check_timer() is False
    clock.advance(0.1)
    assert game.check_timer() is True
    assert game.phase is Phase.GUESSES_SHOWN
    assert not game.current_round.results[bob.id].valid


def test_reload_within_grace_period_keeps_round_open(game, two_players, clock):
    alice, bob = two_players
    game.start_game()
    game.submit(alice.id, *exact(PICTURES[0]))
    game.disconnect(bob.id)  # page reload ...
    clock.advance(1)
    game.join("", bob.token)  # ... and back
    clock.advance(RECONNECT_GRACE_SECONDS * 2)
    assert game.check_timer() is False
    assert game.phase is Phase.GUESSING
    game.submit(bob.id, 1950, 1.0, 2.0)
    assert game.phase is Phase.GUESSES_SHOWN


def test_round_does_not_close_when_everyone_disconnects(game, two_players):
    alice, bob = two_players
    game.start_game()
    game.disconnect(alice.id)
    game.disconnect(bob.id)
    assert game.phase is Phase.GUESSING


def test_disconnected_players_draft_still_counts(game, two_players, clock):
    alice, bob = two_players
    game.start_game()
    game.update_draft(bob.id, *exact(PICTURES[0]))
    game.disconnect(bob.id)
    clock.advance(ROUND_TIME)
    game.check_timer()
    assert game.current_round.results[bob.id].total == 200


def test_timeout_auto_submits_complete_draft_and_invalidates_partial(game, clock):
    full = game.join("Full")
    year_only = game.join("YearOnly")
    marker_only = game.join("MarkerOnly")
    nothing = game.join("Nothing")
    game.start_game()
    game.update_draft(full.id, *exact(PICTURES[0]))
    game.update_draft(year_only.id, 1989, None, None)
    game.update_draft(marker_only.id, None, 52.5163, 13.3777)

    clock.advance(ROUND_TIME - 0.5)
    assert game.check_timer() is False
    clock.advance(0.5)
    assert game.check_timer() is True
    assert game.phase is Phase.GUESSES_SHOWN

    results = game.current_round.results
    assert results[full.id].total == 200
    assert game.current_round.guesses[full.id].submitted  # auto-submitted
    for player in (year_only, marker_only, nothing):
        assert not results[player.id].valid
        assert results[player.id].total == 0
        assert player.total == 0


def test_check_timer_outside_guessing_is_noop(game, clock):
    assert game.check_timer() is False
    game.join("A")
    game.start_game()
    game.end_round()
    clock.advance(1000)
    assert game.check_timer() is False
    assert game.phase is Phase.GUESSES_SHOWN


def test_host_can_end_round_early(game, two_players):
    alice, _ = two_players
    game.start_game()
    game.update_draft(alice.id, *exact(PICTURES[0]))
    game.end_round()
    assert game.phase is Phase.GUESSES_SHOWN
    assert game.current_round.results[alice.id].total == 200


def test_draft_can_be_changed_and_cleared(game, two_players):
    alice, _ = two_players
    game.start_game()
    game.update_draft(alice.id, 1950, 10.0, 20.0)
    game.update_draft(alice.id, None, None, None)
    assert not game.current_round.guesses[alice.id].complete


def test_cannot_change_after_submit(game, two_players):
    alice, _ = two_players
    game.start_game()
    game.submit(alice.id, 1950, 10.0, 20.0)
    expect_error("already_submitted", game.submit, alice.id, 1951, 10.0, 20.0)
    expect_error("already_submitted", game.update_draft, alice.id, 1951, None, None)


@pytest.mark.parametrize("year, lat, lon", [
    (None, 10.0, 20.0),     # incomplete
    (1950, None, None),     # incomplete
    (1899, 10.0, 20.0),     # year below range
    (2026, 10.0, 20.0),     # year above range
    (1950.5, 10.0, 20.0),   # not a whole year
    (True, 10.0, 20.0),     # bool is not a year
    ("1950", 10.0, 20.0),   # string
    (1950, 91.0, 20.0),     # lat out of range
    (1950, 10.0, -180.5),   # lon out of range
    (1950, float("nan"), 20.0),
    (1950, "10", 20.0),
])
def test_invalid_submissions_rejected(game, two_players, year, lat, lon):
    alice, _ = two_players
    game.start_game()
    expect_error("invalid_guess", game.submit, alice.id, year, lat, lon)
    assert alice.id not in game.submitted_ids()


def test_draft_needs_lat_and_lon_together(game, two_players):
    alice, _ = two_players
    game.start_game()
    expect_error("invalid_guess", game.update_draft, alice.id, None, 10.0, None)


def test_unknown_player_rejected(game, two_players):
    game.start_game()
    expect_error("unknown_player", game.submit, "nobody", 1950, 1.0, 2.0)


# --- phase rules -------------------------------------------------------------------

@pytest.mark.parametrize("action", [
    "end_round", "reveal_answer", "show_scoreboard", "next_picture",
    "show_final", "reveal_next_rank", "new_game",
])
def test_host_actions_rejected_in_lobby(game, action):
    game.join("A")
    expect_error("invalid_action", getattr(game, action))


def test_player_actions_rejected_outside_guessing(game, two_players):
    alice, _ = two_players
    expect_error("invalid_action", game.update_draft, alice.id, 1950, None, None)
    expect_error("invalid_action", game.submit, alice.id, 1950, 1.0, 2.0)


def test_kick_only_in_lobby(game, two_players):
    alice, _ = two_players
    game.start_game()
    expect_error("invalid_action", game.kick_player, alice.id)


def test_cannot_skip_reveal(game, two_players):
    game.start_game()
    game.end_round()
    expect_error("invalid_action", game.next_picture)
    expect_error("invalid_action", game.show_scoreboard)


def test_next_picture_allowed_without_scoreboard(game, two_players):
    game.start_game()
    game.end_round()
    game.reveal_answer()
    game.next_picture()
    assert game.phase is Phase.GUESSING
    assert game.current_round.index == 1


def test_show_final_only_after_last_picture(game, two_players):
    game.start_game()
    game.end_round()
    game.reveal_answer()
    expect_error("invalid_action", game.show_final)


# --- full game ----------------------------------------------------------------------

def play_round(game, guesses):
    """guesses: [(player, (year, lat, lon) or None), ...]"""
    for player, guess in guesses:
        if guess is not None:
            game.submit(player.id, *guess)
    if game.phase is Phase.GUESSING:
        game.end_round()
    game.reveal_answer()
    game.show_scoreboard()


def test_full_game_with_final_reveal(game, clock):
    alice, bob, carol = game.join("Alice"), game.join("Bob"), game.join("Carol")
    game.start_game()

    # Round 1: Alice perfect, Bob okay, Carol nothing.
    play_round(game, [(alice, exact(PICTURES[0])), (bob, (1980, 48.85, 2.35)), (carol, None)])
    assert game.current_round.previous_positions == {}  # no movement arrows after round 1
    game.next_picture()

    # Round 2: Carol perfect.
    play_round(game, [(alice, (1900, 0.0, 0.0)), (bob, (1960, 25.0, -80.0)), (carol, exact(PICTURES[1]))])
    assert game.current_round.previous_positions[carol.id] == 3
    game.next_picture()

    # Round 3 (last): nobody submits, timer runs out.
    game.check_timer()  # not yet
    assert game.phase is Phase.GUESSING
    clock.advance(ROUND_TIME)
    game.check_timer()
    game.reveal_answer()
    expect_error("invalid_action", game.next_picture)

    ranking = game.ranking()
    assert game.is_last_round
    game.show_final()
    assert game.phase is Phase.FINAL_REVEAL
    assert game.revealed_final_entries() == []

    revealed = []
    for _ in range(3):
        assert game.phase is Phase.FINAL_REVEAL
        game.reveal_next_rank()
        revealed = game.revealed_final_entries()
    assert game.phase is Phase.FINISHED
    assert revealed == list(reversed(ranking))  # last place first, winner last
    assert revealed[-1].position == 1

    totals = {p.name: p.total for p in game.players.values()}
    assert totals["Alice"] == 200 + game.rounds[1].results[alice.id].total
    assert sum(r.results[carol.id].total for r in game.rounds) == totals["Carol"]
    assert len(game.rounds) == 3


def test_final_reveal_with_ties(game):
    a, b = game.join("A"), game.join("B")
    game.start_game()
    for index in range(3):
        play_round(game, [(a, exact(PICTURES[index])), (b, exact(PICTURES[index]))])
        if index < 2:
            game.next_picture()
    game.show_final()
    order = game.final_reveal_order()
    assert [e.position for e in order] == [1, 1]
    game.reveal_next_rank()
    game.reveal_next_rank()
    assert game.phase is Phase.FINISHED
    expect_error("invalid_action", game.reveal_next_rank)


def test_new_game_resets_scores_keeps_players(game, two_players):
    alice, bob = two_players
    game.start_game()
    for index in range(3):
        play_round(game, [(alice, exact(PICTURES[index])), (bob, None)])
        if index < 2:
            game.next_picture()
    game.show_final()
    game.reveal_next_rank()
    game.reveal_next_rank()
    game.new_game()
    assert game.phase is Phase.LOBBY
    assert alice.total == 0 and game.rounds == []
    assert list(game.players) == [alice.id, bob.id]


def test_from_config(make_config, clock):
    config = load_config(make_config(max_players=7, round_time_seconds=45))
    game = Game.from_config(config, PICTURES, clock=clock)
    assert game.max_players == 7
    assert game.round_time_seconds == 45
    assert game.rules == ScoringRules.from_config(config)


def test_game_needs_pictures():
    with pytest.raises(ValueError):
        Game([], RULES, max_players=2, round_time_seconds=30)
