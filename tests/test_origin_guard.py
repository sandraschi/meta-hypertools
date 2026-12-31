"""A foreign web page must not start programs through the REST API."""

import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from meta_mcp.main import create_fastapi_app

FOREIGN = {"Origin": "https://evil.example", "Content-Type": "text/plain"}


class FakePopen:
    started: list = []
    pid = 4242

    def __init__(self, cmd, **_kwargs):
        FakePopen.started.append(cmd)


@pytest.fixture
def repos(tmp_path, monkeypatch):
    root = tmp_path / "repos"
    root.mkdir()
    monkeypatch.setenv("FLEET_REPOS_ROOT", str(root))
    monkeypatch.setattr(FakePopen, "started", [])
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    return root


@pytest.fixture
def client():
    return TestClient(create_fastapi_app())  # no context manager: the lifespan is not needed here


def _start(client, path, headers=None):
    return client.post("/api/v1/servers/start", params={"server_path": str(path)}, headers=headers)


@pytest.mark.parametrize("origin", ["https://evil.example", "http://evil.example:10718", "null"])
def test_foreign_page_cannot_start_a_server(client, repos, origin):
    script = repos / "server.py"
    script.write_text("")
    response = _start(client, script, {**FOREIGN, "Origin": origin})
    assert response.status_code == 403
    assert FakePopen.started == []


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Origin": "http://goliath:10719"},
        {"Origin": "http://localhost:10719"},
        {"Origin": "http://tauri.localhost"},
    ],
)
def test_dashboard_and_local_clients_can_start_a_server(client, repos, headers):
    script = repos / "server.py"
    script.write_text("")
    response = _start(client, script, headers)
    assert response.status_code == 200
    assert FakePopen.started == [[sys.executable, str(script)]]


@pytest.mark.parametrize("path", ["../outside.py", "//evil.example/share/x.py"])
def test_only_servers_inside_the_repos_root_start(client, repos, path):
    (repos.parent / "outside.py").write_text("")
    target = path if path.startswith("//") else f"{repos}/{path}"
    assert _start(client, target).status_code == 500
    assert FakePopen.started == []


def test_foreign_page_can_still_read_health(client):
    assert client.get("/health", headers=FOREIGN).status_code == 200
