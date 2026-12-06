"""Generate placeholder sample pictures for development (no external dependencies).

Usage:  python samples/generate_samples.py

Writes coloured gradient PNGs plus a ``pictures.json`` manifest into ``samples/pictures``.
The manifest uses real events so year/location guesses are meaningful while testing;
replace the folder with real photos for an actual game.
"""

import json
import struct
import zlib
from pathlib import Path

WIDTH, HEIGHT = 800, 500
OUT_DIR = Path(__file__).resolve().parent / "pictures"

SAMPLES = [
    {"file": "sample_1.png", "rgb": (200, 40, 50), "year": 1989, "lat": 52.5163, "lon": 13.3777,
     "title": "Fall of the Berlin Wall",
     "description": "Placeholder image. Crowds celebrate at the Brandenburg Gate, Berlin."},
    {"file": "sample_2.png", "rgb": (30, 90, 170), "year": 1969, "lat": 28.5729, "lon": -80.6490,
     "title": "Apollo 11 launch",
     "description": "Placeholder image. Saturn V lifts off from Kennedy Space Center, Florida."},
    {"file": "sample_3.png", "rgb": (230, 170, 40), "year": 1973, "lat": -33.8568, "lon": 151.2153,
     "title": "Sydney Opera House opens",
     "description": "Placeholder image. Opening ceremony of the Sydney Opera House."},
    {"file": "sample_4.png", "rgb": (40, 140, 80), "year": 1937, "lat": 37.8199, "lon": -122.4783,
     "title": "Golden Gate Bridge opens",
     "description": "Placeholder image. Pedestrian day on the new Golden Gate Bridge, San Francisco."},
]


def png_bytes(rgb):
    """Diagonal gradient from the given colour to white, with a snowflake-ish dot grid."""
    rows = []
    for y in range(HEIGHT):
        row = bytearray([0])  # filter type: none
        for x in range(WIDTH):
            t = (x / WIDTH + y / HEIGHT) / 2
            if x % 40 == 20 and y % 40 == 20:
                row += b"\xff\xff\xff"
            else:
                row += bytes(int(c + (255 - c) * t * 0.6) for c in rgb)
        rows.append(bytes(row))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    OUT_DIR.mkdir(exist_ok=True)
    manifest = []
    for sample in SAMPLES:
        (OUT_DIR / sample["file"]).write_bytes(png_bytes(sample["rgb"]))
        manifest.append({k: v for k, v in sample.items() if k != "rgb"})
    (OUT_DIR / "pictures.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(SAMPLES)} sample pictures to {OUT_DIR}")


if __name__ == "__main__":
    main()
