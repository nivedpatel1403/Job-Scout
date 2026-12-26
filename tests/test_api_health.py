"""Tests for the FastAPI scaffold health endpoint."""
from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app


def test_api_health() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
