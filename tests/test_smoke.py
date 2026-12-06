import sys

from fastapi.testclient import TestClient

from guesstimer.config import load_config
from guesstimer.server import create_app


def test_runs_on_python_310_or_newer():
    assert sys.version_info >= (3, 10)


def test_pages_are_served(make_config):
    client = TestClient(create_app(load_config(make_config()), "secret", []))
    assert client.get("/api/health").json()["status"] == "ok"
    assert "Player screen" in client.get("/").text
    assert "Host screen" in client.get("/host").text
    assert client.get("/static/shared/theme.css").status_code == 200


def test_favicon_is_served(make_config):
    client = TestClient(create_app(load_config(make_config()), "secret", []))
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert client.get("/static/shared/favicon.svg").status_code == 200
    assert 'rel="icon"' in client.get("/").text
    assert 'rel="icon"' in client.get("/host").text
