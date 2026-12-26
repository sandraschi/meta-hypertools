"""GET /api/v1/request-log: method, path and status only, health not counted."""

from fastapi.testclient import TestClient

from meta_mcp.main import create_fastapi_app


def test_request_log_keeps_method_path_status_only():
    client = TestClient(create_fastapi_app())  # no context manager: the lifespan is not needed here
    before = client.get("/api/v1/request-log").json()["count"]
    client.get("/health")
    client.get("/api/not-a-route?token=not-for-the-log")
    log = client.get("/api/v1/request-log").json()
    assert log["count"] == before + 1
    assert log["requests"][-1] == {"method": "GET", "path": "/api/not-a-route", "status": 404}
