"""Deleting an account: the person goes, everyone else's routes keep working.

This is the claim the privacy notice makes, so it is the claim these tests hold down. The
interesting cases are all about what has to *stay*: another author's route that branches from a
deleted author's node, and the lineage a reader is in the middle of following.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.errors import NotFound
from app.main import create_app
from app.repository import Repository
from app.services.accounts import TOMBSTONE_ID, AccountDeletionService

BRANCH = {
    "parent_id": "station", "title": "冲进雨里", "choice_label": "追出去",
    "body": "你越过安全线追了出去。", "kind": "community",
}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANCHVERSE_COOKIE_SECURE", "0")
    monkeypatch.setenv("BRANCHVERSE_SESSION_SECRET", "account-deletion-test-secret")
    monkeypatch.setenv("BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS", "0")
    monkeypatch.setenv("BRANCHVERSE_REQUIRE_VERIFIED_EMAIL", "0")
    return create_app(tmp_path / "accounts.db", seed=True)


@pytest.fixture
def service(app):
    return AccountDeletionService(Repository(app.state.repository.db))


def register(client: TestClient, handle: str, email: str | None = None) -> dict:
    payload = {"handle": handle, "display_name": handle.title(), "bio": "", "password": "a-long-enough-password"}
    if email:
        payload["email"] = email
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def publish(client: TestClient, parent_id: str = "station", title: str = "冲进雨里") -> dict:
    response = client.post("/api/v1/stories/last-train/nodes", json={**BRANCH, "parent_id": parent_id, "title": title})
    assert response.status_code == 201, response.text
    return response.json()


def counts(path: Path) -> dict[str, int]:
    with sqlite3.connect(path) as conn:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("users", "auth_accounts", "sessions", "email_tokens", "reactions", "events", "nodes", "stories")
        }


def test_deleting_an_account_removes_everything_that_points_at_the_person(app, service, tmp_path):
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        node = publish(client)
        client.put(f"/api/v1/nodes/{node['id']}/reactions/like")
        client.post("/api/v1/events", json={"story_id": "last-train", "node_id": node["id"], "event_type": "play"})

        before = counts(tmp_path / "accounts.db")
        assert before["email_tokens"] == 1 and before["sessions"] == 1

        report = service.delete(account["id"])

    assert report == {
        "id": account["id"], "handle": "writer",
        "anonymised_routes": 1, "anonymised_stories": 0, "deleted_draft_stories": 0, "removed_likes": 1,
    }
    after = counts(tmp_path / "accounts.db")
    # The account and every credential that belonged to it.
    assert after["auth_accounts"] == before["auth_accounts"] - 1
    assert after["sessions"] == before["sessions"] - 1
    assert after["email_tokens"] == before["email_tokens"] - 1
    assert after["reactions"] == before["reactions"] - 1
    # The route stays, and so does the reading event: it is a count on a page, not a fact about
    # a person, and the account it named is gone.
    assert after["nodes"] == before["nodes"]
    assert after["events"] == before["events"]

    with sqlite3.connect(tmp_path / "accounts.db") as conn:
        conn.row_factory = sqlite3.Row
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id = ?", (account["id"],)).fetchone()[0] == 0
        assert conn.execute("SELECT author_id FROM nodes WHERE id = ?", (node["id"],)).fetchone()[0] == TOMBSTONE_ID
        # The address is not left behind anywhere.
        assert conn.execute("SELECT COUNT(*) FROM users WHERE email IS NOT NULL").fetchone()[0] == 0
        # The reading event survives as a count, with the account reference dropped by the
        # cascade - so a visit no longer points at a person.
        assert conn.execute("SELECT user_id FROM events WHERE node_id = ?", (node["id"],)).fetchone()[0] is None
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_deleted_account_cannot_sign_in_again(app, service):
    with TestClient(app) as client:
        register(client, "writer", email="writer@example.com")
        account = client.get("/api/v1/auth/me").json()
        assert client.get("/api/v1/auth/me").status_code == 200

        service.delete(account["id"])

        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.post("/api/v1/auth/login", json={"identifier": "writer", "password": "a-long-enough-password"}).status_code == 401


def test_another_authors_route_keeps_working_after_the_deletion(app, service):
    """The whole reason nodes are anonymised instead of removed.

    `nodes.parent_id` is ON DELETE RESTRICT and is what navigation and lineage are built on, so
    deleting a node in the middle of a story would break the routes that branch from it.
    """
    with TestClient(app) as author_one:
        register(author_one, "leo", email="leo@example.com")
        anchor = publish(author_one, title="被引用的路线")
        victim = author_one.get("/api/v1/auth/me").json()

    with TestClient(app) as author_two:
        register(author_two, "mei", email="mei@example.com")
        downstream = publish(author_two, parent_id=anchor["id"], title="别人的后续路线")

        service.delete(victim["id"])

        # The surviving author's route is still readable, and its ancestry still resolves.
        assert author_two.get(f"/api/v1/nodes/{downstream['id']}").status_code == 200
        lineage = author_two.get(f"/api/v1/nodes/{downstream['id']}/lineage")
        assert lineage.status_code == 200
        # The chain is unbroken all the way up: the deleted author's node is still the parent,
        # and the walk continues past it to the story root. `ancestors` runs root-first, so the
        # deleted author's node is the last entry before the route itself.
        assert [node["id"] for node in lineage.json()["ancestors"]] == ["station", anchor["id"]]
        # And the anchor now reads as written by the anonymised author.
        assert author_two.get(f"/api/v1/nodes/{anchor['id']}").json()["author_id"] == TOMBSTONE_ID
        # The surviving author can still branch from it.
        assert author_two.post("/api/v1/stories/last-train/nodes", json={**BRANCH, "parent_id": anchor["id"], "title": "更进一步"}).status_code == 201


def publish_story(client: TestClient, title: str = "他们的故事") -> dict:
    """A Story of their own, with an opening scene, published."""
    created = client.post("/api/v1/stories", json={"title": title})
    assert created.status_code == 201, created.text
    story = created.json()
    root = client.post(f"/api/v1/stories/{story['id']}/nodes", json={
        "title": "开篇", "choice_label": "开始", "body": "这是他们的世界。", "kind": "canon",
    })
    assert root.status_code == 201, root.text
    published = client.post(f"/api/v1/stories/{story['id']}/publish")
    assert published.status_code == 200, published.text
    return {**story, "root_node_id": root.json()["id"]}


def test_a_published_story_the_account_owned_is_not_deleted_with_it(app, service, creator_grant, tmp_path):
    """Deleting a Story would remove other people's routes along with it: nodes cascade from it."""
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        creator_grant(tmp_path / "accounts.db", "writer")
        story = publish_story(client)

        report = service.delete(account["id"])

        assert report["anonymised_stories"] == 1
        assert report["deleted_draft_stories"] == 0
        still_there = client.get(f"/api/v1/stories/{story['id']}")
        assert still_there.status_code == 200
        assert still_there.json()["owner_id"] == TOMBSTONE_ID


def test_an_unpublished_draft_is_deleted_rather_than_kept(app, service, creator_grant, tmp_path):
    """The rule the published-content behaviour was never right for.

    A Story created but never published was a private draft: nobody else could read it, nobody could
    branch from it, and keeping it forever under an anonymised name would be preserving a document
    its author deleted. So the whole draft goes, nodes included.
    """
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        creator_grant(tmp_path / "accounts.db", "writer")
        draft = client.post("/api/v1/stories", json={"title": "未发布的故事"}).json()
        root = client.post(f"/api/v1/stories/{draft['id']}/nodes", json={
            "title": "草稿开篇", "choice_label": "开始", "body": "还没有人读过这一段。", "kind": "canon",
        })
        assert root.status_code == 201, root.text

        report = service.delete(account["id"])

    assert report["anonymised_stories"] == 0
    assert report["deleted_draft_stories"] == 1
    with sqlite3.connect(tmp_path / "accounts.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM stories WHERE id = ?", (draft["id"],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE id = ?", (root.json()["id"],)).fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_a_draft_another_authors_story_already_depends_on_is_kept(app, service, creator_grant, tmp_path):
    """Deleting a draft is only right while nothing outside it refers to it.

    The API cannot produce this state today - a Variant may only be derived from a published Story -
    but the deletion rule must not rest on that staying true, because the row it would destroy is
    somebody else's provenance anchor.
    """
    database = tmp_path / "accounts.db"
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        creator_grant(database, "writer")
        draft = client.post("/api/v1/stories", json={"title": "被引用的草稿"}).json()

    with TestClient(app) as other:
        register(other, "other", email="other@example.com")
        creator_grant(database, "other")
        referencing = other.post("/api/v1/stories", json={"title": "来自另一个作者的变体"}).json()

    with sqlite3.connect(database) as conn:
        conn.execute(
            "UPDATE stories SET forked_from_story_id = ?, origin_story_id = ? WHERE id = ?",
            (draft["id"], draft["id"], referencing["id"]),
        )

    report = service.delete(account["id"])

    assert report["deleted_draft_stories"] == 0
    assert report["anonymised_stories"] == 1
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT owner_id FROM stories WHERE id = ?", (draft["id"],)).fetchone()[0] == TOMBSTONE_ID
        assert conn.execute("SELECT forked_from_story_id FROM stories WHERE id = ?", (referencing["id"],)).fetchone()[0] == draft["id"]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_anonymised_author_cannot_be_signed_in_as_or_registered(app, service):
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        publish(client)
        service.delete(account["id"])

        # No credentials exist for it, so there is nothing to guess.
        assert client.post("/api/v1/auth/login", json={"identifier": "deleted", "password": "a-long-enough-password"}).status_code == 401
        # And the handle cannot be taken by someone else either.
        taken = client.post("/api/v1/auth/register", json={
            "handle": "deleted", "display_name": "Not them", "password": "a-long-enough-password",
        })
        assert taken.status_code == 409


def test_deleting_the_same_account_twice_is_refused_rather_than_silent(app, service):
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        service.delete(account["id"])

        with pytest.raises(NotFound) as refusal:
            service.delete(account["id"])

    assert refusal.value.status_code == 404
    assert refusal.value.code == "ACCOUNT_NOT_FOUND"


def test_the_anonymised_author_is_not_itself_deletable(app, service):
    """The tombstone is a destination for content, not an account. Deleting it would take every
    deleted author's routes with it."""
    with TestClient(app) as client:
        account = register(client, "writer", email="writer@example.com")
        node = publish(client)
        service.delete(account["id"])

        with pytest.raises(NotFound):
            service.delete(TOMBSTONE_ID)

        # The route it now stands behind is still there.
        still_readable = client.get(f"/api/v1/nodes/{node['id']}")
        assert still_readable.status_code == 200
        assert still_readable.json()["author_id"] == TOMBSTONE_ID


def test_an_account_that_never_published_is_removed_cleanly(app, service):
    with TestClient(app) as client:
        account = register(client, "quiet", email="quiet@example.com")

        report = service.delete(account["id"])

    assert report["anonymised_routes"] == 0
    assert report["anonymised_stories"] == 0


def test_the_tombstone_is_created_once_however_many_accounts_are_deleted(app, service, tmp_path):
    with TestClient(app) as client:
        first = register(client, "one", email="one@example.com")
        publish(client, title="第一条")
    with TestClient(app) as other:
        second = register(other, "two", email="two@example.com")

    service.delete(first["id"])
    service.delete(second["id"])

    with sqlite3.connect(tmp_path / "accounts.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id = ?", (TOMBSTONE_ID,)).fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_a_deployment_that_deletes_nobody_carries_no_extra_author(app):
    with TestClient(app) as client:
        assert client.get("/api/v1/stories").status_code == 200
    with sqlite3.connect(app.state.repository.db.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id = ?", (TOMBSTONE_ID,)).fetchone()[0] == 0
