# GuessTimer – Implementation Plan

See [architecture.md](architecture.md) for the design and [open-questions.md](open-questions.md)
for decisions still pending. Each phase ends in something runnable/testable.

## Phase 0 – Environment & skeleton
- [x] Install **Python 3.10** (3.10.11 available via `py -3.10`).
- [x] Create a venv: `py -3.10 -m venv .venv`.
- [x] `requirements.txt`: `fastapi`, `uvicorn[standard]`, `pydantic>=2`; dev: `pytest`, `httpx`.
- [x] `.gitignore` (`.venv/`, `config.json`, `__pycache__/`), `config.example.json`, `README.md`
      with start instructions.
- [x] `python -m guesstimer --config config.json` starts an empty FastAPI app on
      `bind_host:port` and prints the player URL and the host URL including the host key.

**Done when:** the server starts on 3.10 and serves a placeholder page.

## Phase 1 – Config & pictures
- [x] `config.py`: Pydantic model, absolute-path check, `year_min < year_max`, optional keys
      (`host_key`, `year_decay_years`, `location_decay_km`, `map_tile_url`) with defaults,
      readable errors.
- [x] `pictures.py`: read `pictures.json` from `pictures_dir`, validate each entry
      (file exists, extension, lat/lon range, year within slider range, plain file name,
      no duplicates). All problems reported together.
- [x] Sample picture set under `samples/pictures`: generated placeholder images + manifest
      with real events (`samples/generate_samples.py`).
- [x] Tests: `test_config.py`, `test_pictures.py`.

**Done when:** bad configs/manifests produce clear errors; good ones load.

## Phase 2 – Scoring
- [x] `scoring.py`: normalised exponential `decay()`, `year_score()`, `haversine_km()`,
      `location_score()`, `score_guess()` (incomplete guess → invalid, 0 + 0), `rank_players()`,
      `scoring_disclaimer()` (lobby text built from τ values), `ScoringRules.from_config()`.
- [x] Tests: exact hit = 100, worst case (full slider range / antipode) = 0, round-up,
      clamping, the example values in architecture §10, ties share position.

**Done when:** all scoring tests pass.

## Phase 3 – Game state machine
- [x] `game.py`: `Game` class with phases (`LOBBY … FINISHED`), player registry
      (join/reconnect/disconnect, colours, `max_players`), guess drafts and submissions,
      round closing (timeout / all submitted), score accumulation, final reveal order.
      Also: host `end_round`, `kick_player` (lobby), `new_game` (after FINISHED).
- [x] Every action validates the current phase and raises `GameError(code, message)` otherwise.
- [x] Clock injected so tests can fast-forward time; server calls `check_timer()` periodically.
- [x] Tests: full 3-round game, early end, timeout with/without drafts, invalid actions,
      reconnect keeps score, game-full rejection, ties in the final reveal.

**Done when:** a whole game can be played in a unit test without any network.

## Phase 4 – Server & protocol
- [x] `protocol.py`: Pydantic models for every incoming message (strict types, 4 KB limit) and
      the per-recipient `state` snapshot builder (answer hidden until reveal, etc.).
- [x] `connections.py`: player sockets, host sockets, per-socket send locks, broadcast helpers.
- [x] `server.py`: routes `/`, `/host`, `/static`, `/api/round-image`; `/ws/player`, `/ws/host`;
      host-key authentication (random key per start unless configured); one background ticker
      that closes rounds on timeout and broadcasts `timer`; one lock around all game actions.
- [x] Integration test with `TestClient`: host + 2 players, 2 pictures, end-to-end; plus auth,
      kick, reconnect, second window, bad messages. `pytest-timeout` guards against hangs.
- [x] Checked against a real running server with a scripted `websockets` client.

**Done when:** a game can be played by scripted WebSocket clients.

## Phase 5 – Player GUI
- [x] `shared/ws.js` with auto-reconnect and token in `localStorage` (per `?slot=` for testing).
- [x] Lobby view: name entry, waiting screen, scoring disclaimer, error messages
      (full / name taken / game already running), kicked / opened-elsewhere screens.
- [x] Guessing view: picture (tap to enlarge), Leaflet map with click-to-place / move marker,
      year slider starting "unset" with ± buttons, big year label, countdown, Submit (enabled
      when both set), "submitted – waiting for others" state, guess restored after reload.
- [x] Results views: timeline, all markers, answer reveal with lines + points, scoreboard.
- [x] Final reveal view.
- [x] Responsive layout (phone portrait + laptop), checked at 375 px and 1280 px.
- [x] Server: 5 s reconnect grace period so a reload doesn't end the round; no movement
      arrows after round 1; `Cache-Control: no-cache` so updated scripts are always loaded.

**Done when:** a player can play a full game against the scripted host. ✔ (played in the browser)

## Phase 6 – Host GUI
- [x] Host key handling: read from URL fragment, store in `localStorage`, key prompt if missing/wrong.
- [x] Lobby: player list (live) with remove buttons, join URL, scoring disclaimer, **Start**.
- [x] Guessing: picture, large countdown, submitted indicators, **End round now**.
- [x] Results: timeline + map, **Reveal answer**, **Show scoreboard**, **Next picture** /
      **Final results**, **Reveal next** during the final reveal, **New game** at the end.
- [x] Big-screen friendly typography; double clicks blocked until the next state arrives.

**Done when:** a full game runs with real host + player browsers on one machine. ✔

## Phase 7 – Christmas polish
- [ ] Theme: palette, fonts, snowfall animation, festive scoreboard (e.g. winner gets a star).
- [ ] Animations: markers dropping, timeline dots sliding in, scoreboard rows flipping,
      drum-roll style one-by-one final reveal.
- [ ] Optional sounds (tick in last 10 s, reveal jingle) – mutable, host screen only.

## Phase 8 – Windows remote server deployment & hardening
- [ ] README section "Running on the remote server": install Python 3.10 + venv, start command
      (optionally a `start_server.bat`), where the host key appears.
- [ ] NTFS permissions: `pictures_dir` (and `config.json` if it holds a fixed `host_key`)
      readable only by the account running the server.
- [ ] Check that the server has internet access for the OpenStreetMap tiles (proxy/firewall).
- [ ] Manual test checklist (below) with 4+ RDP sessions.

## Manual test checklist
- [ ] Join with max players; extra player gets "game full".
- [ ] Duplicate name rejected; joining after start rejected.
- [ ] Refresh a player's browser mid-round → same seat, same score, draft restored.
- [ ] Round ends early when all connected players submit.
- [ ] Timer expiry: complete but unsubmitted guess → auto-submitted; only year or only marker → 0 + 0.
- [ ] Answer never visible in network traffic before reveal.
- [ ] `/host` without or with a wrong key cannot control the game.
- [ ] Other Windows accounts cannot open `pictures_dir`.
- [ ] Last picture → final results → one-by-one reveal (last place first) → finished on all screens.

## Milestone order
Phases 0–4 give a fully tested backend; phases 5–6 give a playable game (MVP);
phases 7–8 make it party-ready. Recommended target: MVP well before Christmas, leaving time
for a test run with friends/family.
