"""End-to-end WebSocket tests: a host and players play through the real server."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from guesstimer.config import load_config
from guesstimer.pictures import load_pictures
from guesstimer.server import CLOSE_KICKED, CLOSE_REPLACED, CLOSE_UNAUTHORIZED, create_app

HOST_KEY = "test-host-key"
ROUND_TIME = 30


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
def setup(make_config, two_picture_dir, clock):
    config = load_config(make_config(
        pictures_dir=str(two_picture_dir), round_time_seconds=ROUND_TIME, max_players=3,
    ))
    pictures = load_pictures(config.pictures_dir, config.year_min, config.year_max)
    app = create_app(config, HOST_KEY, pictures, clock=clock, tick_interval=0.01)
    with TestClient(app) as client:
        client.open_sockets = []
        yield client, pictures
        # Sockets must be closed before the TestClient can shut down.
        for ws in reversed(client.open_sockets):
            close(client, ws)


@pytest.fixture
def client(setup):
    return setup[0]


@pytest.fixture
def pictures(setup):
    return setup[1]


# --- helpers ------------------------------------------------------------------------

def next_message(ws, msg_type, predicate=lambda m: True):
    """Read messages until one of ``msg_type`` matches ``predicate`` (others are skipped)."""
    while True:
        message = ws.receive_json()
        if message["type"] == msg_type and predicate(message):
            return message


def next_state(ws, phase=None, predicate=lambda m: True):
    return next_message(
        ws, "state", lambda m: (phase is None or m["phase"] == phase) and predicate(m)
    )


def next_error(ws):
    return next_message(ws, "error")


def open_socket(client, path):
    ws = client.websocket_connect(path)
    ws.__enter__()
    client.open_sockets.append(ws)
    return ws


def close(client, ws):
    """Close a socket opened with open_socket (like closing the browser tab)."""
    if ws in client.open_sockets:
        client.open_sockets.remove(ws)
        try:
            ws.__exit__(None, None, None)
        except Exception:  # noqa: BLE001 - already closed by the server
            pass


def connect_host(client):
    ws = open_socket(client, "/ws/host")
    ws.send_json({"type": "auth", "host_key": HOST_KEY})
    return ws


def join(client, name, token=None):
    ws = open_socket(client, "/ws/player")
    message = {"type": "join", "name": name}
    if token:
        message["token"] = token
    ws.send_json(message)
    welcome = next_message(ws, "welcome")
    return ws, welcome


def by_player(items, key="player_id"):
    return {item[key]: item for item in items}


# --- host authentication ---------------------------------------------------------------

def test_host_with_wrong_key_is_rejected(client):
    with client.websocket_connect("/ws/host") as ws:
        ws.send_json({"type": "auth", "host_key": "wrong"})
        assert next_error(ws)["code"] == "unauthorized"
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
        assert info.value.code == CLOSE_UNAUTHORIZED


def test_host_must_authenticate_before_actions(client):
    with client.websocket_connect("/ws/host") as ws:
        ws.send_json({"type": "start_game"})
        assert next_error(ws)["code"] == "unauthorized"


def test_host_gets_lobby_state(client):
    host = connect_host(client)
    state = next_state(host)
    assert state["phase"] == "lobby"
    assert state["players"] == []
    assert state["round"] == {"number": 0, "total": 2}
    assert state["settings"]["year_min"] == 1900
    assert "half the points" in state["settings"]["scoring_disclaimer"]
    assert "you" not in state


# --- joining ------------------------------------------------------------------------------

def test_join_welcome_and_lobby_broadcast(client):
    host = connect_host(client)
    next_state(host)
    alice, welcome = join(client, "Alice")
    assert welcome["name"] == "Alice" and welcome["token"] and welcome["color"]

    state = next_state(alice, "lobby")
    assert [p["name"] for p in state["players"]] == ["Alice"]
    assert state["you"]["player_id"] == welcome["player_id"]

    host_state = next_state(host, "lobby", lambda m: len(m["players"]) == 1)
    assert host_state["players"][0]["connected"] is True


def test_name_taken_then_retry_on_same_socket(client):
    join(client, "Alice")
    with client.websocket_connect("/ws/player") as ws:
        ws.send_json({"type": "join", "name": "alice"})
        assert next_error(ws)["code"] == "name_taken"
        ws.send_json({"type": "join", "name": "Bob"})
        assert next_message(ws, "welcome")["name"] == "Bob"


def test_game_full(client):
    for name in ("A", "B", "C"):
        join(client, name)
    with client.websocket_connect("/ws/player") as ws:
        ws.send_json({"type": "join", "name": "D"})
        assert next_error(ws)["code"] == "game_full"


def test_messages_before_join_and_bad_messages(client):
    with client.websocket_connect("/ws/player") as ws:
        ws.send_json({"type": "submit", "year": 1950, "lat": 1, "lon": 2})
        assert next_error(ws)["code"] == "not_joined"
        ws.send_text("not json")
        assert next_error(ws)["code"] == "bad_message"
        ws.send_json({"type": "fly_away"})
        assert next_error(ws)["code"] == "bad_message"
        ws.send_json({"type": "join", "name": "x" * 5000})
        assert next_error(ws)["code"] == "bad_message"


def test_string_year_rejected_by_protocol(client):
    host = connect_host(client)
    alice, _ = join(client, "Alice")
    host.send_json({"type": "start_game"})
    next_state(alice, "guessing")
    alice.send_json({"type": "submit", "year": "1950", "lat": 1, "lon": 2})
    assert next_error(alice)["code"] == "bad_message"


def test_kick_in_lobby(client):
    host = connect_host(client)
    alice, welcome = join(client, "Alice")
    host.send_json({"type": "kick_player", "player_id": welcome["player_id"]})
    assert next_error(alice)["code"] == "kicked"
    with pytest.raises(WebSocketDisconnect) as info:
        alice.receive_json()
    assert info.value.code == CLOSE_KICKED
    state = next_state(host, "lobby", lambda m: m["players"] == [])
    assert state["players"] == []


# --- the game ---------------------------------------------------------------------------------

def test_full_game(client, pictures, clock):
    host = connect_host(client)
    alice, alice_welcome = join(client, "Alice")
    bob, bob_welcome = join(client, "Bob")
    a_id, b_id = alice_welcome["player_id"], bob_welcome["player_id"]
    first, second = pictures

    # Round 1 starts.
    host.send_json({"type": "start_game"})
    state = next_state(alice, "guessing")
    assert state["round"] == {"number": 1, "total": 2}
    assert state["remaining_seconds"] == ROUND_TIME
    assert set(state["picture"]) == {"image_url"}  # no title/description while guessing
    for secret_key in ("answer", "guesses", "results", "scoreboard"):
        assert secret_key not in state
    assert str(first.year) not in json.dumps(state["picture"])

    image = client.get(state["picture"]["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert "content-disposition" not in image.headers  # no file name leak
    assert client.get("/api/round-image?round=1").status_code == 404

    assert next_message(host, "timer")["remaining_seconds"] == ROUND_TIME

    # Alice submits a perfect guess; Bob only drafts a complete guess.
    alice.send_json({"type": "submit", "year": first.year, "lat": first.lat, "lon": first.lon})
    host_state = next_state(host, "guessing", lambda m: by_player(m["players"], "id")[a_id]["submitted"])
    assert by_player(host_state["players"], "id")[b_id]["submitted"] is False
    bob.send_json({"type": "guess_draft", "year": first.year + 10, "lat": 48.85, "lon": 2.35})

    # Timer: a timer message for the new second, then timeout closes the round.
    clock.advance(10.5)
    assert next_message(host, "timer", lambda m: m["remaining_seconds"] == 20)
    clock.advance(20)
    state = next_state(bob, "guesses_shown")
    guesses = by_player(state["guesses"])
    assert guesses[a_id] == {"player_id": a_id, "valid": True, "year": first.year,
                             "lat": first.lat, "lon": first.lon}
    assert guesses[b_id]["valid"] is True  # draft was auto-submitted
    assert state["picture"]["title"] == first.title
    assert "answer" not in state and "results" not in state

    # Reveal.
    host.send_json({"type": "reveal_answer"})
    state = next_state(alice, "answer_revealed")
    assert state["answer"] == {"year": first.year, "lat": first.lat, "lon": first.lon}
    results = by_player(state["results"])
    assert results[a_id]["total"] == 200
    assert results[b_id]["year_diff"] == 10
    assert results[b_id]["distance_km"] > 800

    # Scoreboard.
    host.send_json({"type": "show_scoreboard"})
    state = next_state(host, "round_scoreboard")
    board = state["scoreboard"]
    assert [row["player_id"] for row in board] == [a_id, b_id]
    assert board[0] == {"player_id": a_id, "position": 1, "previous_position": None,
                        "round_points": 200, "total": 200}

    # Round 2: nobody guesses, host ends it early.
    host.send_json({"type": "next_picture"})
    state = next_state(alice, "guessing", lambda m: m["round"]["number"] == 2)
    assert state["remaining_seconds"] == ROUND_TIME
    assert state["you"]["guess"] is None
    assert client.get("/api/round-image?round=0").status_code == 404
    assert client.get(state["picture"]["image_url"]).status_code == 200

    host.send_json({"type": "end_round"})
    state = next_state(host, "guesses_shown")
    assert all(not g["valid"] and g["year"] is None for g in state["guesses"])

    host.send_json({"type": "next_picture"})
    assert next_error(host)["code"] == "invalid_action"  # must reveal first

    host.send_json({"type": "reveal_answer"})
    next_state(host, "answer_revealed")
    host.send_json({"type": "next_picture"})
    assert next_error(host)["code"] == "invalid_action"  # last picture

    # Final reveal: last place first.
    host.send_json({"type": "show_final"})
    state = next_state(alice, "final_reveal")
    assert state["final"] == {"player_count": 2, "revealed": []}
    assert "picture" not in state

    host.send_json({"type": "reveal_next_rank"})
    state = next_state(alice, "final_reveal", lambda m: len(m["final"]["revealed"]) == 1)
    assert state["final"]["revealed"][0]["player_id"] == b_id

    host.send_json({"type": "reveal_next_rank"})
    state = next_state(bob, "finished")
    revealed = state["final"]["revealed"]
    assert [r["player_id"] for r in revealed] == [b_id, a_id]
    assert revealed[-1]["position"] == 1
    assert revealed[-1]["total"] == 200 + 0

    host.send_json({"type": "new_game"})
    state = next_state(alice, "lobby")
    assert len(state["players"]) == 2


def test_round_closes_when_everyone_submitted(client, pictures):
    host = connect_host(client)
    alice, _ = join(client, "Alice")
    host.send_json({"type": "start_game"})
    next_state(alice, "guessing")
    alice.send_json({"type": "submit", "year": 1950, "lat": 1.5, "lon": 2})
    assert next_state(host, "guesses_shown")


def test_errors_go_only_to_the_sender(client):
    host = connect_host(client)
    alice, _ = join(client, "Alice")
    host.send_json({"type": "start_game"})
    next_state(alice, "guessing")
    alice.send_json({"type": "submit", "year": 1800, "lat": 1, "lon": 2})
    assert next_error(alice)["code"] == "invalid_guess"


# --- reconnects ---------------------------------------------------------------------------------

def test_reconnect_restores_seat_and_draft(client):
    host = connect_host(client)
    alice, welcome = join(client, "Alice")
    join(client, "Bob")
    host.send_json({"type": "start_game"})
    next_state(alice, "guessing")
    alice.send_json({"type": "guess_draft", "year": 1975, "lat": None, "lon": None})

    close(client, alice)  # page closed
    next_state(host, "guessing", lambda m: by_player(m["players"], "id")[welcome["player_id"]]["connected"] is False)

    again, welcome_again = join(client, "", token=welcome["token"])
    assert welcome_again["player_id"] == welcome["player_id"]
    state = next_state(again, "guessing")
    assert state["you"]["guess"] == {"year": 1975, "lat": None, "lon": None, "submitted": False}
    next_state(host, "guessing", lambda m: by_player(m["players"], "id")[welcome["player_id"]]["connected"])


def test_second_window_replaces_first(client):
    host = connect_host(client)
    first, welcome = join(client, "Alice")
    second, _ = join(client, "", token=welcome["token"])
    assert next_error(first)["code"] == "replaced"
    with pytest.raises(WebSocketDisconnect) as info:
        first.receive_json()
    assert info.value.code == CLOSE_REPLACED

    # The replaced socket closing must not mark the player as disconnected.
    second.send_json({"type": "join", "name": "again"})
    assert next_error(second)["code"] == "already_joined"
    host.send_json({"type": "start_game"})
    state = next_state(host, "guessing")
    assert state["players"][0]["connected"] is True


def test_join_after_start_rejected(client):
    host = connect_host(client)
    join(client, "Alice")
    host.send_json({"type": "start_game"})
    next_state(host, "guessing")
    with client.websocket_connect("/ws/player") as ws:
        ws.send_json({"type": "join", "name": "Late"})
        assert next_error(ws)["code"] == "game_running"
