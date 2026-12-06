import sys

import pytest
from fastapi.testclient import TestClient

from guesstimer.config import load_config
from guesstimer.pictures import load_pictures
from guesstimer.server import create_app


@pytest.fixture
def client(make_config, two_picture_dir):
    config = load_config(make_config(pictures_dir=str(two_picture_dir)))
    pictures = load_pictures(config.pictures_dir, config.year_min, config.year_max)
    with TestClient(create_app(config, "secret", pictures)) as client:
        yield client


def test_runs_on_python_310_or_newer():
    assert sys.version_info >= (3, 10)


def test_pages_are_served(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert "/static/player/player.js" in client.get("/").text
    assert "/static/host/host.js" in client.get("/host").text
    for path in (
        "shared/theme.css", "shared/common.js", "shared/ws.js", "shared/map.js",
        "shared/timeline.js", "shared/views.js", "player/player.js", "player/player.css",
        "host/host.js", "host/host.css",
    ):
        assert client.get(f"/static/{path}").status_code == 200, path


def test_favicon_is_served(client):
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert client.get("/static/shared/favicon.svg").status_code == 200
    assert 'rel="icon"' in client.get("/").text
    assert 'rel="icon"' in client.get("/host").text


def test_browsers_revalidate_pages_and_scripts(client):
    for path in ("/", "/host", "/static/player/player.js", "/static/shared/theme.css"):
        assert client.get(path).headers["cache-control"] == "no-cache", path


def test_no_picture_served_in_lobby(client):
    assert client.get("/api/round-image?round=0").status_code == 404
