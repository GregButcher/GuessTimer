# GuessTimer – Architecture

A Christmas party game: players see a photo and guess **when** (year slider) and **where**
(click on a world map) it was taken. A host runs the server on their machine and drives the
game from a browser "host screen" (ideally shown on a TV/projector); players join from their
own browsers.

> Status: **draft v2** – open questions answered (see [open-questions.md](open-questions.md)).

**Deployment target:** a Windows remote server. Every player logs in via Remote Desktop with
their own Windows account and opens the player page in a browser on that same machine; the host
does the same and opens the host page. Server and all clients therefore run on one machine and
talk over `localhost`.

---

## 1. Goals and constraints

| Requirement | Decision |
|---|---|
| Python 3.10 | All server code targets 3.10. No 3.11+ features (`tomllib`, `StrEnum`, `typing.Self`, `ExceptionGroup`, `asyncio.TaskGroup`). |
| Server + client sessions | One Python process serves HTTP pages, images and WebSocket connections. |
| Runs on localhost | Default bind `127.0.0.1:8000` – sufficient for the remote-server setup. `bind_host` stays configurable (`0.0.0.0`) in case players ever join from other devices. |
| Browser GUI for players | `http://localhost:8000/` – plain HTML/CSS/JS, no build step. |
| Browser GUI for the host | `http://localhost:8000/host` – same tech, protected by a host key (see §13). |
| Config in `config.json` | Validated at start-up; the server refuses to start with a clear error if invalid. |

## 2. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Web framework | **FastAPI** + **Uvicorn** | Native async WebSockets, static file serving, Pydantic validation, runs on 3.10. |
| Validation / models | **Pydantic v2** | Config validation and typed WebSocket messages. |
| Real-time transport | **WebSockets** (JSON messages) | Server pushes state changes and timer ticks instantly to all screens. |
| Frontend | Vanilla **HTML/CSS/JavaScript** (ES modules) | No Node/npm toolchain needed; easy to tweak. |
| Map | **Leaflet 1.9.4**, loaded from the unpkg CDN with Subresource Integrity hashes | Zoom/pan, markers, lines. The server needs internet for the map tiles anyway, so the CDN adds no new requirement; the integrity hash guarantees the exact file. |
| Map background | **Online OpenStreetMap tiles** (decided). Offline GeoJSON is a possible later option. | Detailed map with city names; the server needs internet access. Tile URL configurable. |
| Tests | **pytest**, **httpx** (FastAPI `TestClient`) | Scoring, game state machine, config, WebSocket flow. |

## 3. High-level structure

```
 ┌──────────────────────── Host machine ─────────────────────────┐
 │                                                               │
 │   config.json ──► ┌───────────────────────────────┐           │
 │                   │  GuessTimer server (Python)   │           │
 │   pictures/  ───► │                               │           │
 │   (abs. path)     │  HTTP:  /, /host, /static/*   │           │
 │   + pictures.json │         /api/round-image      │           │
 │                   │  WS:    /ws/player  /ws/host  │           │
 │                   │                               │           │
 │                   │  Game (state machine, timer,  │           │
 │                   │        scoring)               │           │
 │                   └──────────────┬────────────────┘           │
 │                                  │                            │
 │                                  │ WebSocket + HTTP (localhost)│
 │        ┌──────────────┬──────────┴───┬──────────────┐        │
 │   Host browser   Player browser  Player browser  Player …   │
 │   (RDP session   (RDP session    (RDP session               │
 │    of host)       of user A)      of user B)                │
 └───────────────────────────────────────────────────────────────┘
                     Windows remote server
```

The **server is authoritative**: it owns the game state, the timer, the correct answers and
the scores. Browsers only render what the server tells them and send user input.

## 4. Project layout (planned)

```
GuessTimer/
├── config.json               # local config (git-ignored)
├── config.example.json       # template committed to git
├── requirements.txt
├── guesstimer/               # Python package (server)
│   ├── __main__.py           # `python -m guesstimer [--config path]`
│   ├── config.py             # load + validate config.json
│   ├── pictures.py           # load picture folder + metadata manifest
│   ├── scoring.py            # pure scoring functions
│   ├── game.py               # game state machine (no I/O, injectable clock)
│   ├── protocol.py           # Pydantic models for WS messages
│   ├── connections.py        # tracks player/host sockets, broadcasting
│   └── server.py             # FastAPI app: routes, WS endpoints, timer task
├── web/
│   ├── player/  index.html, player.js, player.css
│   ├── host/    index.html, host.js, host.css
│   └── shared/  theme.css, common.js, ws.js, map.js, timeline.js, views.js, favicon.svg
├── tests/
│   ├── test_scoring.py
│   ├── test_game.py
│   ├── test_config.py
│   └── test_server_ws.py
└── docu/
```

## 5. Configuration (`config.json`)

```json
{
  "pictures_dir": "D:/Pictures/ChristmasGame",
  "max_players": 10,
  "round_time_seconds": 60,
  "year_min": 1900,
  "year_max": 2025,

  "bind_host": "127.0.0.1",
  "port": 8000,
  "host_key": null,
  "year_decay_years": 15,
  "location_decay_km": 2000,
  "map_tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
}
```

| Key | Type | Required | Rule |
|---|---|---|---|
| `pictures_dir` | string | yes | Absolute path, must exist and contain the manifest + images. |
| `max_players` | int | yes | ≥ 1. Further join attempts are rejected with a "game full" message. |
| `round_time_seconds` | int | yes | ≥ 5. The single countdown per picture (= "max time for a given picture"). |
| `year_min` / `year_max` | int | yes | `year_min < year_max`. Slider and timeline range. Every picture year must lie within it (validated at start). |
| `bind_host` | string | no (default `127.0.0.1`) | `0.0.0.0` only if players join from other devices. |
| `port` | int | no (default `8000`) | |
| `host_key` | string / null | no (default `null`) | Key for the host screen. `null` → a random key is generated at every start and printed only in the server console (see §13). |
| `year_decay_years` | number | no (default `15`) | Steepness of the year score curve (§10). |
| `location_decay_km` | number | no (default `2000`) | Steepness of the location score curve (§10). |
| `map_tile_url` | string | no (default OSM) | Leaflet tile URL template. |

## 6. Picture data

Pictures live in `pictures_dir`. The year, location and description must come from somewhere,
so the folder also contains a manifest **`pictures.json`** (decided). `title` and
`description` are optional:

```json
[
  {
    "file": "IMG_0042.jpg",
    "year": 1969,
    "lat": 28.5729,
    "lon": -80.6490,
    "title": "Apollo 11 launch",
    "description": "Saturn V lifts off from Kennedy Space Center."
  }
]
```

* All pictures are used, in manifest order (decided).
* Validated at start-up: file exists, supported extension (`.jpg .jpeg .png` only, case-insensitive),
  `-90 ≤ lat ≤ 90`, `-180 ≤ lon ≤ 180`, `year_min ≤ year ≤ year_max`.
* Images are served through **`/api/round-image`**, which only returns the *current* round's
  image. Real filenames and paths are never exposed (a filename like `moon_1969.jpg` would
  give away the answer, and the path must not leak local storage layout).
* ⚠ **Shared machine:** because players are logged into the same Windows server, they could
  open `pictures_dir` (and `pictures.json` with all answers) in Explorer. Restrict the folder
  with NTFS permissions so that only the account running the server can read it.

## 7. Game state machine

```
            host: Start
  LOBBY ───────────────────► GUESSING ◄────────────────────────┐
                               │                               │
     all players submitted     │                               │
     OR timer reached 0        ▼                               │ host: Next picture
                           GUESSES_SHOWN                       │ (more pictures left)
                               │ host: Reveal answer           │
                               ▼                               │
                           ANSWER_REVEALED                     │
                               │ host: Show scoreboard         │
                               ▼                               │
                           ROUND_SCOREBOARD ── host: Next ─────┘
                               │
                               │ host: Final results (last picture done)
                               ▼
                           FINAL_REVEAL  ── host: Reveal next (one player at a time,
                               │                last place → first place)
                               ▼
                           FINISHED
```

| State | Players see | Host screen shows | Host buttons |
|---|---|---|---|
| `LOBBY` | Name entry → "waiting for host", short scoring disclaimer (§10) | Joined players, join URL, scoring disclaimer | **Start game** (≥ 1 player) |
| `GUESSING` | Picture, map, year slider, timer, **Submit** | Picture, big countdown, who has submitted (not their guesses) | (optional) End round early |
| `GUESSES_SHOWN` | Picture + description, all players' years on a timeline, all markers on the map | Same | **Reveal answer** |
| `ANSWER_REVEALED` | + correct year on timeline, correct location on map, lines from each guess to it, points per player | Same | **Show scoreboard** only – the host always goes through the scoreboard |
| `ROUND_SCOREBOARD` | Ranking: round points + total, position changes | Same | **Next picture** / **Final results** |
| `FINAL_REVEAL` | Final scoreboard filling in one row at a time, last place first, winner last | Same | **Reveal next** (one press per player) |
| `FINISHED` | Full final scoreboard, winner highlight 🎄 | Same | (optional) **New game** |

Rules:
* The answer (year/lat/lon) is **not sent to any client before `ANSWER_REVEALED`** – prevents
  peeking via browser dev tools.
* Guesses of other players are not sent before `GUESSES_SHOWN`.
* Transitions are only triggered by the host socket or by the server's own timer.

## 8. Timer

* The game stores the round deadline (`time.monotonic()` based).
* One background asyncio task (the *ticker*, started with the app) checks the game every
  200 ms: it closes the round when time is up and broadcasts a `timer` message with
  `remaining_seconds` whenever the displayed second changes. Clients just display the latest
  value → no clock-sync problems between devices.
* When remaining time hits 0 (or every connected player has submitted) the round closes and
  the state moves to `GUESSES_SHOWN`.
* All game actions and broadcasts run under one asyncio lock, so the ticker and incoming
  messages never interleave.

## 9. Guess submission and validity

A player's guess has two parts: `year` (set once the slider was moved) and `location`
(set once the map was clicked). Both start as **unset** – the slider shows no value until touched.

| Situation | Result |
|---|---|
| Player presses **Submit** with both parts set | Valid, locked in. Submit button disabled until both are set. |
| Timer runs out, player has both parts set but did not press Submit | **Auto-submitted** – what is on screen counts as a valid guess. |
| Timer runs out, one or both parts unset | **Invalid** → whole guess scores 0 + 0, even if one part was set. |
| Player disconnected during the round | Treated like "timer ran out" with whatever was last sent. |

To make auto-submit possible, the client sends its current draft (`guess_draft`) to the server
whenever the slider or marker changes (debounced). Drafts are never broadcast.

## 10. Scoring

Implemented as pure functions in `scoring.py` (unit tested). Max **200 points per picture**.

Both parts use the same **normalised exponential decay** (decided instead of the original
linear formulas). Plain `100 · e^(-x/τ)` never reaches exactly 0, so the curve is rescaled to
hit **100 at a perfect guess and exactly 0 at the worst possible guess**, keeping the
original anchor points:

```
decay(x, x_max, τ) = ceil( 100 · (e^(-x/τ) - e^(-x_max/τ)) / (1 - e^(-x_max/τ)) )
                     # integer, rounded UP, clamped to 0..100
```

**Year score**
```
x     = |guessed_year - actual_year|
x_max = year_max - year_min                  # worst possible miss on the slider
τ     = year_decay_years                     # default 15
```
Example (range 1900–2025, τ = 15): 0 → 100, 1 → 94, 5 → 72, 10 → 52, 20 → 27, 50 → 4.

**Location score** – great-circle (haversine) distance:
```
x     = haversine(guess, actual)             # km, Earth radius R = 6371.0088 km
x_max = π · R ≈ 20 015 km                    # distance to the antipode
τ     = location_decay_km                    # default 2000
```
Example (τ = 2000 km): 0 → 100, 100 km → 96, 500 km → 78, 1 000 km → 61, 2 500 km → 29,
5 000 km → 9, antipode → 0.

* Because of the round-up rule, every guess except the exact worst case earns at least 1 point,
  and guesses very close to the answer still get the full 100 (with τ = 2000 km anything
  within ~10 km; with τ = 15 years only the exact year).
* τ values are configurable so the steepness can be tuned after a test game.
* **Lobby disclaimer** (shown on player and host lobby screens), with the default settings:
  *"Scoring: up to 100 points for the year and 100 for the location per picture. Points drop
  quickly the further off you are - about half the points at 10 years or 1,400 km away.
  No year or no marker when time runs out = 0 points for that picture."*
  The numbers are generated by `scoring_disclaimer()` from the configured τ values and the
  slider range: the exact miss that scores 50 points, rounded (years to 1, km to 100).

**Ranking** – sort by total score desc; ties share a position (1, 2, 2, 4) (decided).

## 11. WebSocket protocol

All messages are JSON: `{"type": "<name>", ...payload}`.

**Player → server** (`/ws/player`)

| type | payload | when |
|---|---|---|
| `join` | `name`, `token?` | First message. `token` (stored in `localStorage`) lets a player reconnect into their seat. |
| `guess_draft` | `year?`, `lat?`, `lon?` | Slider/marker changed (debounced ~300 ms). |
| `submit` | `year`, `lat`, `lon` | Submit button. |

**Host → server** (`/ws/host`)

| type | when |
|---|---|
| `auth` `host_key` | First message; the socket is closed if the key is wrong. |
| `start_game` | LOBBY |
| `end_round` | GUESSING (optional, end early) |
| `reveal_answer` | GUESSES_SHOWN |
| `show_scoreboard` | ANSWER_REVEALED |
| `next_picture` | ANSWER_REVEALED / ROUND_SCOREBOARD |
| `show_final` | after the last picture |
| `reveal_next_rank` | FINAL_REVEAL |
| `kick_player` `player_id` | LOBBY |
| `new_game` | FINISHED – back to the lobby, same players, scores reset |

Incoming messages are validated strictly (`protocol.py`): unknown types or fields, a year sent
as a string, or messages over 4 KB are answered with an `error` (`bad_message`).

**Server → clients**

| type | payload |
|---|---|
| `welcome` | `player_id`, `token`, `name`, `color` – sent to a player after a successful join/reconnect. |
| `error` | `code`, `message` – only to the sender. Codes: `bad_message`, `not_joined`, `already_joined`, `invalid_name`, `name_taken`, `game_full`, `game_running`, `invalid_action`, `invalid_guess`, `already_submitted`, `unknown_player`, `no_players`, `unauthorized`, `kicked`, `replaced`. |
| `state` | Full snapshot (sent to everyone after every change and on (re)connect), see below. |
| `timer` | `remaining_seconds` – sent whenever the displayed second changes. |

Who has submitted is part of every `state` (`players[].submitted`), so there is no separate
"player submitted" message.

`state` always contains `phase`, `settings` (`year_min`, `year_max`, `round_time_seconds`,
`map_tile_url`, `scoring_disclaimer`), `round {number, total}`, `remaining_seconds` and
`players [{id, name, color, connected, submitted}]`. Depending on the phase it adds:

| Key | Phases | Content |
|---|---|---|
| `picture` | GUESSING … ROUND_SCOREBOARD | `image_url` (`/api/round-image?round=<index>`); `title`, `description` only from GUESSES_SHOWN on |
| `guesses` | GUESSES_SHOWN … ROUND_SCOREBOARD | `[{player_id, valid, year, lat, lon}]` – coordinates/year `null` for invalid guesses |
| `answer` | ANSWER_REVEALED, ROUND_SCOREBOARD | `{year, lat, lon}` |
| `results` | ANSWER_REVEALED, ROUND_SCOREBOARD | `[{player_id, valid, year_score, location_score, total, year_diff, distance_km}]` |
| `scoreboard` | ROUND_SCOREBOARD | ranking `[{player_id, position, previous_position, round_points, total}]` |
| `final` | FINAL_REVEAL, FINISHED | `{player_count, revealed: [{player_id, position, total}]}` in reveal order (last place first) |
| `you` | player screens only | `{player_id, guess}` – own current draft/submission while GUESSING (restores a reloaded page) |

Sending a full snapshot on every transition keeps the clients simple and makes reconnects
(page refresh) work automatically.

**Close codes:** `4401` wrong host key, `4403` kicked by the host, `4409` the same player
opened the game in another window (the older window is closed, the newer one keeps the seat).

## 12. Players and connections

* **Join**: name (1–20 chars, unique, case-insensitive). Each player gets a stable colour,
  used for their marker on the map, their dot on the timeline and their scoreboard row.
* **Reconnect**: the server keeps the player record when the socket drops; rejoining with the
  same `token` restores the seat and score. Disconnected players are shown greyed-out.
* **Late join**: only allowed in `LOBBY` (decided); afterwards only reconnects with a known token.
* **Leaving the lobby**: a player who disconnects in the lobby keeps their seat (page refresh
  works), but players still disconnected when the host presses **Start** are removed from the game.
* **Round with nobody connected**: if every player is disconnected the round waits for the
  timer instead of closing immediately.
* Each Windows account has its own browser profile, so the reconnect token in `localStorage`
  is per player even though everyone uses the same machine.
* **"Everyone submitted"** waits for connected players, plus disconnected players for a
  **5-second grace period** (`RECONNECT_GRACE_SECONDS`). A page reload therefore doesn't end
  the round for everyone, while a player who really left doesn't stall it until the timer ends.
* **Several players in one browser (testing)**: the seat token is stored per `?slot=` URL
  parameter, e.g. `http://localhost:8000/?slot=2` gives a tab its own seat.

## 13. Host screen security

All players connect from the same machine as the server, so a loopback-only restriction
can't tell the host from a player. Instead the host screen is protected by a **host key**:

* If `host_key` in the config is `null` (default), the server generates a random key at start
  and prints it – together with a ready-to-click URL `http://localhost:8000/host#key=…` – in the
  server console. Only the person who started the server (in their own RDP session) sees it.
  This is preferred, because `config.json` itself may be readable by other accounts.
* A fixed `host_key` can be set in the config instead (then protect `config.json` with NTFS
  permissions).
* The host page reads the key from the URL fragment (never sent in HTTP requests or logs),
  stores it in `localStorage` and sends it as the first `auth` message on `/ws/host`.
* Wrong key → socket closed. Several authenticated host screens may be open at once
  (e.g. host laptop + TV); they all see the same state.
* `/api/round-image` needs no key – it only ever serves the picture that is currently
  being guessed.

## 14. Frontend overview

Plain ES modules, no build step. Every screen re-renders from the latest `state` snapshot.

* **Shared** (`web/shared/`):
  * `common.js` – DOM helper, safe `localStorage`, view switching, toasts, formatting, lightbox.
  * `ws.js` – auto-reconnecting socket (backoff up to 5 s); stops on close codes 4401/4403/4409.
  * `map.js` – Leaflet setup, `GuessMap` (click to place a marker), `ResultMap` (coloured
    markers with name labels, answer star, dashed guess→answer lines drawn the short way
    across the date line, fit-to-bounds once per round/phase).
  * `timeline.js` – horizontal year axis with coloured dots, stacked in lanes when close, and
    the answer line.
  * `views.js` – `ResultsView`, `ScoreboardView` (movement arrows from round 2 on),
    `FinalView` (rows filled bottom-up, hidden rows shown as 🎁 ???).
* **Player page**: picture left / map right with slider and Submit below on laptops; stacked
  on phones. The year slider starts *unset* ("Move the slider"), ± buttons for exact years,
  drafts are sent 300 ms after the last change, and a reloaded page restores the guess.
* **Host page**: big-screen layout with a large countdown and submission chips; a fixed
  control bar shows only the buttons valid in the current phase and blocks double clicks
  until the next state arrives. Host key from `#key=` (removed from the address bar) or a prompt.
* **Caching**: every HTTP response is sent with `Cache-Control: no-cache` (the round image with
  `no-store`), so browsers always pick up updated scripts after a server update.
* **Theme**: original Christmas styling (warm red/green/gold palette). Original look – no
  assets, logos or UI copied from existing commercial guessing games. More polish in phase 7.

## 15. Testing strategy

| Level | What |
|---|---|
| Unit | `scoring.py` (exact hit = 100, worst case = 0, round-up, clamping, example values from §10), config validation, manifest validation. |
| State machine | `game.py` with a fake clock: full game loop, invalid transitions rejected, timeout, all-submitted early end, reconnect, ties. |
| Integration | FastAPI `TestClient` WebSocket test: host + 2 players play a 2-picture game end-to-end. |
| Manual | Host + several player tabs (`?slot=N`) in one browser, later several RDP sessions; checklist in [plan.md](plan.md). |
