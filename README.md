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

## Run

```powershell
.venv\Scripts\python -m guesstimer --config config.json
```

The console prints:

- the **player URL** – share it with the players,
- the **host URL** including the host key – open it yourself, do not share it.

## Development

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
