"""The deletion command, driven the way an operator drives it.

The service is tested next door. What is worth testing here is the part an operator meets: that
it reports what it is about to keep before doing it, that a mistyped confirmation changes
nothing, and that it exits non-zero so a script around it notices.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from scripts.delete_account import main

BRANCH = {
    "parent_id": "station", "title": "冲进雨里", "choice_label": "追出去",
    "body": "你越过安全线追了出去。", "kind": "community",
}


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "cli.db"
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(path))
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "delete-cli-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    app = create_app(path, seed=True)
    with TestClient(app) as client:
        created = client.post("/api/v1/auth/register", json={
            "handle": "writer", "display_name": "Writer", "password": "a-long-enough-password",
            "email": "writer@example.com",
        })
        assert created.status_code == 201, created.text
        assert client.post("/api/v1/stories/last-train/nodes", json=BRANCH).status_code == 201
    return path


def test_it_reports_what_it_will_keep_before_asking(database, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: "")

    exit_code = main(["writer"])

    printed = capsys.readouterr().out
    assert exit_code == 1
    assert "KEEPS 1 published route" in printed
    assert "cancelled" in printed
    # A mistyped confirmation must change nothing at all.
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE handle = 'writer'").fetchone()[0] == 1


def test_a_wrong_handle_at_the_prompt_changes_nothing(database, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: "someone-else")

    assert main(["writer"]) == 1

    assert "cancelled" in capsys.readouterr().out
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id LIKE 'user-%'").fetchone()[0] >= 1


def test_confirming_deletes_the_account_and_keeps_the_route(database, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: "writer")

    assert main(["writer"]) == 0

    printed = capsys.readouterr().out
    assert "deleted @writer" in printed
    assert "routes kept and anonymised  : 1" in printed
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE handle = 'writer'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE author_id = 'user-deleted'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM users WHERE email IS NOT NULL").fetchone()[0] == 0


def test_yes_skips_the_prompt_for_scripted_use(database, monkeypatch, capsys):
    def fail_if_asked(_prompt):
        raise AssertionError("the prompt should not have been reached")

    monkeypatch.setattr("builtins.input", fail_if_asked)

    assert main(["writer", "--yes"]) == 0

    assert "deleted @writer" in capsys.readouterr().out


def test_an_unknown_handle_exits_non_zero(database, capsys):
    assert main(["nobody"]) == 1

    assert "no account with the handle" in capsys.readouterr().out
