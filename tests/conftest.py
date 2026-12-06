import json

import pytest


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
