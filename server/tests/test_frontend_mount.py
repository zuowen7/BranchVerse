from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app, resolve_static_dir

MARKER = "branchverse-frontend-shell"


def _prepare_environment(monkeypatch, static_dir) -> None:
    monkeypatch.setenv("BRANCHVERSE_STATIC_DIR", str(static_dir))
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "frontend-mount-test-secret")


def test_serving_the_frontend_does_not_shadow_the_api(monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(f"<!doctype html><html><body>{MARKER}</body></html>")
    (dist / "assets").mkdir()
    (dist / "assets" / "app.js").write_text("console.log('ok')")
    _prepare_environment(monkeypatch, dist)

    with TestClient(create_app(tmp_path / "mount.db", seed=True)) as client:
        assert MARKER in client.get("/").text
        for route in ("/story/demo/read/node", "/search", "/studio"):
            response = client.get(route)
            assert response.status_code == 200
            assert MARKER in response.text
        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/health").json()["ok"] is True
        assert isinstance(client.get("/api/v1/stories").json(), list)


def test_a_directory_without_index_html_is_not_used(monkeypatch, tmp_path):
    configured = tmp_path / "dist"
    configured.mkdir()
    _prepare_environment(monkeypatch, configured)

    # The configured directory is rejected, whatever else the machine happens to have.
    assert resolve_static_dir() != configured
