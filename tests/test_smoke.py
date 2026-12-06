import json
import sys

import pytest
from fastapi.testclient import TestClient

from guesstimer.config import ConfigError, load_config
from guesstimer.server import create_app

MINIMAL = {
    "pictures_dir": "C:/pictures",
    "max_players": 4,
    "round_time_seconds": 30,
    "year_min": 1900,
    "year_max": 2025,
}


def write_config(tmp_path, data):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_runs_on_python_310_or_newer():
    assert sys.version_info >= (3, 10)


def test_defaults_applied(tmp_path):
    config = load_config(write_config(tmp_path, MINIMAL))
    assert config.bind_host == "127.0.0.1"
    assert config.port == 8000
    assert config.host_key is None
    assert config.year_decay_years == 15
    assert config.location_decay_km == 2000


def test_example_config_is_valid():
    load_config("config.example.json")


def test_missing_file_gives_readable_error(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.json")


def test_invalid_values_are_listed(tmp_path):
    bad = dict(MINIMAL, max_players=0, unknown_key=1)
    with pytest.raises(ConfigError) as info:
        load_config(write_config(tmp_path, bad))
    assert "max_players" in str(info.value)
    assert "unknown_key" in str(info.value)


def test_pages_are_served(tmp_path):
    client = TestClient(create_app(load_config(write_config(tmp_path, MINIMAL)), "secret"))
    assert client.get("/api/health").json()["status"] == "ok"
    assert "Player screen" in client.get("/").text
    assert "Host screen" in client.get("/host").text
    assert client.get("/static/shared/theme.css").status_code == 200
