"""The whole flow, against a real database and the real application.

Every other test reaches for one piece. This one runs the path a deployment runs - `create_app`
over a file on disk, with settings loaded from the environment and the mailer chosen by them -
and follows a reader from registration to a published route.

It is also the shape of test that finds what unit tests cannot. The baseline bug lived exactly
here: it only appears when the current application meets a database it did not create.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app.database import MIGRATIONS
from app.main import create_app

TIMESTAMP = "2026-09-07T00:00:00+00:00"
LEGACY_PASSWORD = "an-existing-password"
KEY = "the-key-the-composer-generated-before-the-interruption"
# Derived rather than spelled out. These tests are about the flow, and a hardcoded history makes
# them fail every time an unrelated migration is registered - which teaches a reader to update
# the expectation without looking at it.
FRESH_VERSIONS = [version for version, _ in MIGRATIONS]
# A database that arrives carrying the v1 tables never needs the baseline, so it never records it.
UPGRADED_VERSIONS = [version for version, _ in MIGRATIONS if version != 1]
BRANCH = {
    "parent_id": "station", "title": "冲进雨里", "choice_label": "追出去",
    "body": "你越过安全线追了出去。", "kind": "community",
}


class LinkCapture(logging.Handler):
    """Reads the links the console mailer prints, the way a reader reads their inbox."""

    def __init__(self) -> None:
        super().__init__()
        self.tokens: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        found = re.search(r"verify=([A-Za-z0-9_-]+)", record.getMessage())
        if found:
            self.tokens.append(found.group(1))


@pytest.fixture
def links():
    capture = LinkCapture()
    logger = logging.getLogger("app.mailer")
    logger.addHandler(capture)
    level = logger.level
    logger.setLevel(logging.INFO)
    try:
        yield capture
    finally:
        logger.removeHandler(capture)
        logger.setLevel(level)


@pytest.fixture
def deployed(tmp_path, monkeypatch, links):
    """A gated deployment with no mail credential, so the console mailer prints the links."""
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "end-to-end-flow-secret")
    monkeypatch.setenv("BRANCHVERSE_SEED_DEMO", "1")
    monkeypatch.setenv("BRANCHVERSE_BOT_CHECK", "off")
    monkeypatch.setenv("BRANCHVERSE_PUBLIC_URL", "https://stories.example.com")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "1")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.delenv("BRANCHVERSE_RESEND_API_KEY", raising=False)
    monkeypatch.delenv("BRANCHVERSE_MAIL_FROM", raising=False)
    return tmp_path / "branchverse.db"


def test_a_reader_registers_confirms_and_publishes(deployed, links):
    with TestClient(create_app(deployed, seed=True)) as client:
        with sqlite3.connect(deployed) as conn:
            assert [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")] == FRESH_VERSIONS

        created = client.post("/api/v1/auth/register", json={
            "handle": "reader", "display_name": "读者", "password": "a-long-enough-password",
            "email": "  Reader@Example.COM ",
        })
        assert created.status_code == 201, created.text
        assert created.json()["email"] == "reader@example.com"
        assert created.json()["email_verified"] is False
        # The account is real and signed in, and the server says plainly that it may not publish
        # yet - which is the answer the frontend renders instead of working it out for itself.
        assert created.json()["account_state"] == "verification-pending"
        assert created.json()["capabilities"]["can_publish_route"] is False
        assert created.json()["capabilities"]["can_like"] is True
        assert len(links.tokens) == 1

        # Reading never waits for confirmation, and publishing does.
        assert client.get("/api/v1/stories").status_code == 200
        assert client.get("/api/v1/nodes/ask-stay").status_code == 200
        with sqlite3.connect(deployed) as conn:
            nodes_before = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
        blocked = client.post("/api/v1/stories/last-train/nodes", json=BRANCH, headers={"Idempotency-Key": KEY})
        assert blocked.status_code == 403
        assert blocked.json()["code"] == "EMAIL_NOT_VERIFIED"
        with sqlite3.connect(deployed) as conn:
            # A refusal is about permission and nothing else: no node, and no key spent, because
            # the reader is about to send this exact request again.
            assert conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0] == nodes_before
            assert conn.execute("SELECT COUNT(*) FROM publish_requests").fetchone()[0] == 0

        # A resend answers a stranger and a reader identically, and issues a fresh link.
        assert client.post("/api/v1/auth/request-verify-token", json={"email": "nobody@example.com"}).status_code == 202
        assert client.post("/api/v1/auth/request-verify-token", json={"email": "reader@example.com"}).status_code == 202
        assert len(links.tokens) == 2
        stale, token = links.tokens

        # The link is followed from a mail client, which knows nothing about this session.
        with TestClient(create_app(deployed, seed=True)) as stranger:
            spent = stranger.post("/api/v1/auth/verify", json={"token": token})
            assert spent.status_code == 200, spent.text
            assert spent.json()["handle"] == "reader"
            # Confirming an address is not signing in as its owner.
            assert stranger.get("/api/v1/auth/me").status_code == 401

        assert client.post("/api/v1/auth/verify", json={"token": token}).json()["code"] == "VERIFY_ALREADY_VERIFIED"
        assert client.post("/api/v1/auth/verify", json={"token": stale}).status_code == 400

        assert client.get("/api/v1/auth/me").json()["email_verified"] is True
        assert client.get("/api/v1/auth/me").json()["account_state"] == "active"
        assert client.get("/api/v1/auth/me").json()["capabilities"]["can_publish_route"] is True
        # And the very request that was refused above now goes through, under the same key: the
        # composer keeps one key per payload, so the retry after confirming is that same attempt.
        assert client.post("/api/v1/stories/last-train/nodes", json=BRANCH, headers={"Idempotency-Key": KEY}).status_code == 201

        with sqlite3.connect(deployed) as conn:
            rows = conn.execute("SELECT token_hash, used_at FROM email_tokens ORDER BY created_at").fetchall()
            assert len(rows) == 2
            # Only hashes are stored, and both links are closed.
            assert all(token not in {row[0] for row in rows} for token in links.tokens)
            assert all(row[1] is not None for row in rows)


def test_an_interrupted_publish_is_completed_after_confirming_in_another_client(deployed, links):
    """The acceptance path of docs/account-flow-v0.10.md section 22, at deployment level.

    Two application instances over one database, because that is what "the link was opened in the
    mail client" actually is: a different client, with no session of its own, meeting the same
    data. What the reader's tab carries across the interruption is the draft and the key, so the
    key is what this test carries.
    """
    with TestClient(create_app(deployed, seed=True)) as reader:
        registered = reader.post("/api/v1/auth/register", json={
            "handle": "reader", "display_name": "读者", "password": "a-long-enough-password",
            "email": "reader@example.com",
        })
        assert registered.status_code == 201, registered.text
        refused = reader.post("/api/v1/stories/last-train/nodes", json=BRANCH, headers={"Idempotency-Key": KEY})
        assert refused.status_code == 403

        # The link is followed somewhere else entirely: another process, no session, same file.
        with TestClient(create_app(deployed, seed=True)) as mail_client:
            confirmed = mail_client.post("/api/v1/auth/verify", json={"token": links.tokens[-1]})
            assert mail_client.get("/api/v1/auth/me").status_code == 401
        assert confirmed.status_code == 200, confirmed.text

        # The reader's tab asks again - which is what the cross-tab signal and the focus refresh
        # exist for - and sends the request it was holding, under the key it already had.
        assert reader.get("/api/v1/auth/me").json()["capabilities"]["can_publish_route"] is True
        published = reader.post("/api/v1/stories/last-train/nodes", json=BRANCH, headers={"Idempotency-Key": KEY})
        again = reader.post("/api/v1/stories/last-train/nodes", json=BRANCH, headers={"Idempotency-Key": KEY})

    assert published.status_code == 201, published.text
    assert again.json()["id"] == published.json()["id"]

    with sqlite3.connect(deployed) as conn:
        # One route and one key, however many times the tab retried.
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE title = ?", (BRANCH["title"],)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM publish_requests").fetchone()[0] == 1


def test_a_v05_database_becomes_a_working_installation(deployed, links):
    """The upgrade a live deployment actually runs, on a file this application did not create."""
    schema = (Path(__file__).parent / "fixtures" / "v05.sql").read_text(encoding="utf-8")
    with sqlite3.connect(deployed) as conn:
        conn.executescript(schema)
        conn.execute("INSERT INTO users(id,handle,display_name,bio,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                     ("legacy-owner", "legacy-owner", "Legacy Owner", "Existing biography", TIMESTAMP, TIMESTAMP))
        # A real hash, because the point is that this account can still sign in and publish.
        conn.execute("INSERT INTO auth_accounts VALUES (?,?,?)",
                     ("legacy-owner", PasswordHasher().hash(LEGACY_PASSWORD), TIMESTAMP))
        conn.execute("INSERT INTO stories(id,owner_id,title,subtitle,description,tags_json,root_node_id,visibility,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("legacy-story", "legacy-owner", "Existing story", "Subtitle", "Description", '["legacy"]', "legacy-root", "public", TIMESTAMP, TIMESTAMP))
        conn.execute("INSERT INTO nodes(id,story_id,parent_id,title,choice_label,body,author_id,kind,ending,base_likes,branched_from_node_id,branch_root_node_id,branch_depth,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("legacy-root", "legacy-story", None, "Opening", "Start", "Original content must survive.", "legacy-owner", "canon", 0, 3, None, None, 0, TIMESTAMP))

    with TestClient(create_app(deployed, seed=False)) as client:
        with sqlite3.connect(deployed) as conn:
            # The baseline is skipped, so the history starts at 2 rather than claiming it ran.
            assert [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")] == UPGRADED_VERSIONS
            assert conn.execute("SELECT email, email_verified_at, bio FROM users WHERE id='legacy-owner'").fetchone() == (None, None, "Existing biography")
            assert conn.execute("SELECT body, base_likes, branch_root_node_id FROM nodes WHERE id='legacy-root'").fetchone() == ("Original content must survive.", 3, None)
        assert len(list(deployed.parent.glob("branchverse.db.backup-*.sqlite3"))) == 1

        assert client.get("/api/v1/stories/legacy-story").status_code == 200
        signed_in = client.post("/api/v1/auth/login", json={"identifier": "legacy-owner", "password": LEGACY_PASSWORD})
        assert signed_in.status_code == 200, signed_in.text
        assert signed_in.json()["email"] is None and signed_in.json()["email_verified"] is False
        # No address means nothing to confirm, so this account is not stranded by the gate: it is
        # active rather than pending, and the capability agrees with the endpoint.
        assert signed_in.json()["account_state"] == "active"
        assert signed_in.json()["capabilities"]["can_publish_route"] is True
        # The one capability that comes from a grant rather than from the account, and there is no
        # grant table yet: false for everybody until the Creator slice lands.
        assert signed_in.json()["capabilities"]["can_create_original_story"] is False
        # No address means nothing to confirm, so this account is not stranded by the gate.
        under_legacy = {**BRANCH, "parent_id": "legacy-root", "title": "继续"}
        assert client.post("/api/v1/stories/legacy-story/nodes", json=under_legacy).status_code == 201
        # And no resend is offered for it, because there is nowhere to send one.
        assert links.tokens == []
