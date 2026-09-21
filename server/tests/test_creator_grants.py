"""Creator grants: who may start an Original Story, and how that answer is issued and taken back.

The grant is deliberately not a role column, and every test here is about one of the reasons:
that issuing it is idempotent, that revoking it keeps the history and stops the next request rather
than the next session, and that it is the only thing that decides `can_create_original_story`
(docs/creator-system-v0.11.md sections 3, 4 and 21).

The commands are driven the way an operator drives them, and the capability is read back over HTTP
against the same database, because "the CLI wrote a row" and "the account may now create a Story"
are two different claims.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import Database
from app.main import create_app
from app.repository import Repository
from app.scripts.grant_creator import main as grant_creator
from app.scripts.revoke_creator import main as revoke_creator
from app.services.accounts import AccountDeletionService
from app.services.creator import CreatorService

PASSWORD = "a-long-enough-password"


@pytest.fixture
def database(tmp_path, monkeypatch):
    """One migrated database with one registered account, addressed by the CLIs' own setting."""
    path = tmp_path / "creators.db"
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(path))
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "creator-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    with TestClient(create_app(path, seed=True)) as client:
        created = client.post("/api/v1/auth/register", json={
            "handle": "writer", "display_name": "Writer", "password": PASSWORD, "email": "writer@example.com",
        })
        assert created.status_code == 201, created.text
    return path


def active_grants(path: Path, handle: str) -> list[dict]:
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [
            dict(row)
            for row in conn.execute(
                """SELECT creator_grants.* FROM creator_grants
                   JOIN users ON users.id = creator_grants.user_id
                   WHERE users.handle = ? ORDER BY granted_at, id""",
                (handle,),
            )
        ]


def capabilities(path: Path, monkeypatch) -> dict:
    """What the account is told, read back from the API rather than from the database."""
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(path))
    with TestClient(create_app(path, seed=False)) as client:
        assert client.post("/api/v1/auth/login", json={"identifier": "writer", "password": PASSWORD}).status_code == 200
        return client.get("/api/v1/auth/me").json()["capabilities"]


def test_granting_twice_keeps_one_open_grant(database, capsys):
    assert grant_creator(["--handle", "writer", "--note", "invite"]) == 0
    first = active_grants(database, "writer")
    assert len(first) == 1
    assert first[0]["note"] == "invite"
    assert capsys.readouterr().out.count("granted") >= 1

    assert grant_creator(["--handle", "writer", "--note", "again"]) == 0
    assert "already a creator" in capsys.readouterr().out
    # One row, and it is still the first one: a second grant would be a second answer to a question
    # the database already holds the answer to, which the partial unique index refuses anyway.
    assert [grant["id"] for grant in active_grants(database, "writer")] == [first[0]["id"]]


def test_revoking_closes_the_grant_and_keeps_the_row(database, capsys):
    grant_creator(["--handle", "writer", "--note", "invite"])
    assert revoke_creator(["--handle", "writer"]) == 0
    assert "revoked" in capsys.readouterr().out

    grants = active_grants(database, "writer")
    assert len(grants) == 1
    assert grants[0]["revoked_at"] is not None
    assert grants[0]["note"] == "invite"


def test_revoking_when_nothing_is_open_changes_nothing(database, capsys):
    assert revoke_creator(["--handle", "writer"]) == 0
    assert "no open creator grant" in capsys.readouterr().out
    assert active_grants(database, "writer") == []


def test_a_revoked_creator_can_be_granted_again_as_a_new_row(database, capsys):
    grant_creator(["--handle", "writer"])
    assert revoke_creator(["--handle", "writer"]) == 0
    capsys.readouterr()
    assert grant_creator(["--handle", "writer", "--note", "second invite"]) == 0

    grants = active_grants(database, "writer")
    assert len(grants) == 2
    assert [grant["revoked_at"] is not None for grant in grants] == [True, False]
    assert "second invite" in {grant["note"] for grant in grants}


def test_the_grant_can_be_attributed_to_the_operator_who_issued_it(database):
    with TestClient(create_app(database, seed=False)) as client:
        assert client.post("/api/v1/auth/register", json={
            "handle": "operator", "display_name": "Operator", "password": PASSWORD,
        }).status_code == 201

    assert grant_creator(["--handle", "writer", "--by", "operator", "--note", "invite"]) == 0

    with sqlite3.connect(database) as conn:
        granted_by = conn.execute(
            "SELECT granted_by FROM creator_grants WHERE revoked_at IS NULL",
        ).fetchone()[0]
        operator_id = conn.execute("SELECT id FROM users WHERE handle = 'operator'").fetchone()[0]
    assert granted_by == operator_id


def test_an_unknown_handle_is_refused_without_writing_anything(database, capsys):
    assert grant_creator(["--handle", "nobody"]) == 1
    assert "no account with the handle" in capsys.readouterr().out
    assert revoke_creator(["--handle", "nobody"]) == 1
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM creator_grants").fetchone()[0] == 0


def test_the_capability_follows_the_grant_and_the_endpoint_agrees(database, monkeypatch):
    """The two answers the frontend gets: what it may do, and what happens when it tries anyway."""
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(database))
    with TestClient(create_app(database, seed=False)) as client:
        assert client.post("/api/v1/auth/login", json={"identifier": "writer", "password": PASSWORD}).status_code == 200
        before = client.get("/api/v1/auth/me").json()
        refused = client.post("/api/v1/stories", json={"title": "A new story"})

        grant_creator(["--handle", "writer", "--note", "invite"])

        after = client.get("/api/v1/auth/me").json()
        me = client.get("/api/v1/creator/me").json()
        allowed = client.post("/api/v1/stories", json={"title": "A new story"})

    assert before["capabilities"]["can_create_original_story"] is False
    assert refused.status_code == 403
    assert refused.json()["code"] == "CREATOR_REQUIRED"
    assert after["capabilities"]["can_create_original_story"] is True
    assert me["is_creator"] is True
    # The account has an address it has not confirmed, and this deployment does not ask for one, so
    # the state and the capability part company here on purpose: the capability describes what this
    # deployment will accept, not what the account is.
    assert me["account_state"] == "verification-pending"
    assert me["capabilities"] == after["capabilities"]
    # The grant DTO is not an account DTO: the address and anything session-shaped stay out of it.
    assert set(me) == {"user_id", "handle", "is_creator", "account_state", "capabilities", "grant"}
    assert set(me["grant"]) == {"id", "granted_at", "granted_by", "note"}
    assert "email" not in me and "email_verified" not in me
    assert allowed.status_code == 201


def test_revoking_shows_up_in_the_capability_of_a_signed_in_account(database, monkeypatch):
    """A grant can be taken away between two requests, so the answer is read, not remembered."""
    grant_creator(["--handle", "writer"])
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(database))
    with TestClient(create_app(database, seed=False)) as client:
        client.post("/api/v1/auth/login", json={"identifier": "writer", "password": PASSWORD})
        assert client.get("/api/v1/creator/me").json()["is_creator"] is True

        revoke_creator(["--handle", "writer"])

        me = client.get("/api/v1/creator/me").json()
        refused = client.post("/api/v1/stories", json={"title": "A new story"})

    assert me["is_creator"] is False
    assert me["capabilities"]["can_create_original_story"] is False
    assert refused.json()["code"] == "CREATOR_REQUIRED"


def test_a_revoked_creator_keeps_the_stories_it_already_owns(database, monkeypatch):
    """The grant decides who may start an Original Story, and ownership decides who runs one.

    Revoking the grant must not strand a Story: that is the mistake the Creator/Variant audit calls
    out by name (docs/architecture-audit-2026-09-18.md section 1.2).
    """
    grant_creator(["--handle", "writer"])
    monkeypatch.setenv("BRANCHVERSE_DB_PATH", str(database))
    with TestClient(create_app(database, seed=False)) as client:
        client.post("/api/v1/auth/login", json={"identifier": "writer", "password": PASSWORD})
        story = client.post("/api/v1/stories", json={"title": "A story"}).json()
        root = client.post(f"/api/v1/stories/{story['id']}/nodes", json={
            "title": "开篇", "choice_label": "开始", "body": "第一段。", "kind": "canon",
        })
        assert root.status_code == 201, root.text
        assert client.post(f"/api/v1/stories/{story['id']}/publish").status_code == 200

        revoke_creator(["--handle", "writer"])

        assert client.get(f"/api/v1/stories/{story['id']}").status_code == 200
        assert client.post(f"/api/v1/stories/{story['id']}/nodes", json={
            "parent_id": root.json()["id"], "title": "继续", "choice_label": "继续", "body": "第二段。", "kind": "canon",
        }).status_code == 201
        assert client.patch(
            f"/api/v1/stories/{story['id']}", json={"title": "Renamed"},
        ).status_code == 200
        assert client.post("/api/v1/stories", json={"title": "Another story"}).status_code == 403


def test_deleting_an_account_takes_its_grants_with_it(database):
    grant_creator(["--handle", "writer"])
    service = AccountDeletionService(Repository(Database(database)))
    account = CreatorService(Repository(Database(database))).require_account("writer")

    service.delete(account["id"])

    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM creator_grants").fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_two_databases_that_can_exist_agree_on_this_table(tmp_path):
    """A fresh install reads SCHEMA; an upgrade runs migration 6. They must not disagree.

    The parity test next door compares every table it finds; this one names the creator parts, so a
    migration that forgot the partial index - the thing that makes "one open grant" true - fails
    here rather than in an invitation script months later.
    """
    from test_email_migration import create_pre_email, schema_shape

    fresh = tmp_path / "fresh.db"
    Database(fresh).initialize()

    upgraded = tmp_path / "upgraded.db"
    create_pre_email(upgraded).initialize()

    assert schema_shape(upgraded) == schema_shape(fresh)
    for path in (fresh, upgraded):
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(creator_grants)")}
            assert columns == {"id", "user_id", "granted_at", "granted_by", "revoked_at", "note"}
            index = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'one_active_creator_grant_per_user'",
            ).fetchone()
            assert index is not None, path
            assert "WHERE revoked_at IS NULL" in " ".join(index["sql"].split())
            # And the constraint is not merely declared: a second open grant is refused while a
            # revoked one does not block the next.
            conn.execute("INSERT INTO users(id,handle,display_name,created_at,updated_at) VALUES ('u','u','U','t','t')")
            conn.execute("INSERT INTO creator_grants(id,user_id,granted_at,note) VALUES ('g1','u','t','')")
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO creator_grants(id,user_id,granted_at,note) VALUES ('g2','u','t','')")
            conn.execute("UPDATE creator_grants SET revoked_at = 't' WHERE id = 'g1'")
            conn.execute("INSERT INTO creator_grants(id,user_id,granted_at,note) VALUES ('g3','u','t','')")
