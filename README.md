# GuessTimer 🎄

A Christmas party game: guess **when** and **where** each photo was taken.
One host runs the server and controls the game from a browser; players join from their own browsers.

Design and roadmap: [docu/architecture.md](docu/architecture.md) · [docu/plan.md](docu/plan.md)

## Requirements

- Python **3.10**
- Internet access on the server machine (for the OpenStreetMap map tiles)

## Setup

```powershell
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
```

Edit `config.json` – at least set `pictures_dir` to the absolute path of your picture folder.

| Key | Meaning |
|---|---|
| `pictures_dir` | Absolute path of the folder containing the images and `pictures.json` |
| `max_players` | Maximum number of players |
| `round_time_seconds` | Countdown per picture |
| `year_min` / `year_max` | Range of the year slider |
| `bind_host` / `port` | Where the server listens (default `127.0.0.1:8000`) |
| `host_key` | Key for the host screen; `null` = random key generated at every start |
| `year_decay_years` / `location_decay_km` | Steepness of the scoring curves |
| `map_tile_url` | Leaflet tile URL template |

## Pictures

`pictures_dir` must contain the images (`.jpg`, `.jpeg` or `.png` only) and a
`pictures.json` manifest. Pictures are played in manifest order; `title` and `description`
are optional:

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

Every `year` must be within `year_min`–`year_max`. A placeholder set for testing is in
[samples/pictures](samples/pictures) (regenerate with `python samples/generate_samples.py`).

> On a shared Windows server, restrict the picture folder with NTFS permissions so other
> accounts cannot read the answers in `pictures.json`.

## Run

```powershell
.venv\Scripts\python -m guesstimer --config config.json
```

The console prints:

- the **player URL** – share it with the players,
- the **host URL** including the host key – open it yourself, do not share it.

## Playing

1. The host opens the **host URL** (it contains the key) and leaves it on the big screen.
2. Players open the **player URL**, enter a name and wait in the lobby.
3. The host presses **Start game** and then steps through each picture with the buttons at
   the bottom: *Reveal answer* → *Show scoreboard* → *Next picture* … → *Final results* →
   *Reveal next* (last place first).

A player who reloads the page or loses the connection comes back into the same seat.

### Testing with several players on one computer

Each browser tab normally shares one seat. Add `?slot=` to give a tab its own seat, e.g.
`http://localhost:8000/?slot=1`, `http://localhost:8000/?slot=2`.

## Development

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
