from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app

DOCUMENTATION_PATHS = ("/docs", "/redoc", "/openapi.json")


def _app(tmp_path, monkeypatch, *, docs_enabled: bool):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "docs-exposure-test-secret")
    if docs_enabled:
        monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "1")
    else:
        monkeypatch.setenv("BRANCHVERSE_DOCS_ENABLED", "0")
    return create_app(tmp_path / "docs-exposure.db", seed=True)


def test_documentation_is_served_by_default(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, monkeypatch, docs_enabled=True)) as client:
        for path in DOCUMENTATION_PATHS:
            assert client.get(path).status_code == 200


def test_every_documentation_route_disappears_when_disabled(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, monkeypatch, docs_enabled=False)) as client:
        for path in DOCUMENTATION_PATHS:
            assert client.get(path).status_code == 404


def test_disabling_documentation_leaves_the_api_intact(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, monkeypatch, docs_enabled=False)) as client:
        assert client.get("/health").json()["ok"] is True
        assert isinstance(client.get("/api/v1/stories").json(), list)
        assert client.post("/api/v1/auth/login", json={"identifier": "nobody", "password": "wrong-password"}).status_code == 401
