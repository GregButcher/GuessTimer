import json

import pytest

from guesstimer.config import ConfigError, load_config


def test_defaults_applied(make_config, pictures_dir):
    config = load_config(make_config())
    assert config.pictures_dir == pictures_dir
    assert config.bind_host == "127.0.0.1"
    assert config.port == 8000
    assert config.host_key is None
    assert config.year_decay_years == 15
    assert config.location_decay_km == 2000


def test_example_config_is_valid_apart_from_its_path(tmp_path, pictures_dir):
    data = json.loads(open("config.example.json", encoding="utf-8").read())
    data["pictures_dir"] = str(pictures_dir)
    path = tmp_path / "example.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    load_config(path)


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.json")


def test_broken_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_config(path)


def test_relative_pictures_dir_rejected(make_config):
    with pytest.raises(ConfigError, match="absolute path"):
        load_config(make_config(pictures_dir="pictures"))


def test_missing_pictures_dir_rejected(make_config, tmp_path):
    with pytest.raises(ConfigError, match="folder does not exist"):
        load_config(make_config(pictures_dir=str(tmp_path / "missing")))


@pytest.mark.parametrize("year_min, year_max", [(2000, 2000), (2025, 1900)])
def test_year_range_must_be_ordered(make_config, year_min, year_max):
    with pytest.raises(ConfigError, match="year_min .* must be smaller than year_max"):
        load_config(make_config(year_min=year_min, year_max=year_max))


def test_all_problems_listed_together(make_config):
    with pytest.raises(ConfigError) as info:
        load_config(make_config(max_players=0, round_time_seconds=1, unknown_key=1))
    message = str(info.value)
    for key in ("max_players", "round_time_seconds", "unknown_key"):
        assert key in message


def test_missing_required_key(make_config, tmp_path):
    path = make_config()
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["year_max"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ConfigError, match="year_max"):
        load_config(path)
