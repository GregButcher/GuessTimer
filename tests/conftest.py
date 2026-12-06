import json
import shutil
from pathlib import Path

import pytest

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples" / "pictures"


@pytest.fixture
def two_picture_dir(tmp_path):
    """A picture folder with the first two sample pictures and their manifest entries."""
    folder = tmp_path / "two_pictures"
    folder.mkdir()
    manifest = json.loads((SAMPLES_DIR / "pictures.json").read_text(encoding="utf-8"))[:2]
    for item in manifest:
        shutil.copy(SAMPLES_DIR / item["file"], folder / item["file"])
    (folder / "pictures.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


@pytest.fixture
def pictures_dir(tmp_path):
    folder = tmp_path / "pictures"
    folder.mkdir()
    return folder


@pytest.fixture
def make_config(tmp_path, pictures_dir):
    """Write a config.json (valid by default) and return its path; kwargs override keys."""

    def _make(**overrides):
        data = {
            "pictures_dir": str(pictures_dir),
            "max_players": 4,
            "round_time_seconds": 30,
            "year_min": 1900,
            "year_max": 2025,
        }
        data.update(overrides)
        path = tmp_path / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    return _make
