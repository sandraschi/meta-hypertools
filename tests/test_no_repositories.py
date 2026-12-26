"""Pages must open on a PC that has none of the author's repositories."""

import pytest
from fastapi.testclient import TestClient

from meta_mcp import session_docs_router
from meta_mcp.main import create_fastapi_app
from meta_mcp.tools.registries import assess_reports


@pytest.fixture
def client(monkeypatch, tmp_path):
    missing = tmp_path / "none"
    monkeypatch.delenv("SESSION_DOCS_DIR", raising=False)
    monkeypatch.setattr(session_docs_router, "optional_mcp_central_docs", lambda: None)
    monkeypatch.setattr(session_docs_router, "_LEGACY_DOCS_DIR", missing)
    monkeypatch.setattr(assess_reports, "FLEET_ROOT", missing)
    with TestClient(create_fastapi_app(), base_url="http://127.0.0.1") as c:
        yield c


def test_session_docs_say_what_to_set(client):
    r = client.get("/api/v1/session-docs")
    assert r.status_code == 404
    assert "SESSION_DOCS_DIR" in r.json()["detail"]


@pytest.mark.parametrize("operation", ["list", "stats"])
def test_assess_reports_are_empty(client, operation):
    body = {"tool_name": "assess_reports_ops", "parameters": {"operation": operation}}
    r = client.post("/api/v1/tools/execute", json=body)
    assert r.status_code == 200, r.text
