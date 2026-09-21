"""Story lifecycle: draft, published, archived, and the three states that must not be confused.

`status`, `visibility` and `moderation_state` are separate answers, and most of what is easy to get
wrong here is a place where one of them is used as a substitute for another: a draft that leaks
into the catalog because its visibility says public, an archived Story whose nodes disappear, a
hidden Story whose graph anchor is destroyed. Each test below pins one of those
(docs/creator-system-v0.11.md sections 5 and 6, and the review plan in section 29).
"""

from __future__ import annotations

import sqlite3

from test_api import register

OPENING = {"title": "官方开篇", "choice_label": "开始", "body": "故事从这里开始。", "kind": "canon"}
NEXT_CANON = {"title": "官方第二章", "choice_label": "继续", "body": "然后是第二章。", "kind": "canon"}
COMMUNITY = {"title": "社区路线", "choice_label": "留下", "body": "读者续写的内容。", "kind": "community"}


def create_draft(client, title="A new story", visibility="public"):
    response = client.post("/api/v1/stories", json={"title": title, "visibility": visibility})
    assert response.status_code == 201, response.text
    return response.json()


def add_opening(client, story_id=None, *, story=None, payload=None):
    target = story_id or story["id"]
    response = client.post(f"/api/v1/stories/{target}/nodes", json=payload or OPENING)
    assert response.status_code == 201, response.text
    return response.json()


def publish_story(client, story_id):
    response = client.post(f"/api/v1/stories/{story_id}/publish")
    assert response.status_code == 200, response.text
    return response.json()


def published_story(client, *, visibility="public", title="A published story"):
    """A Story that has been through the whole path: draft, opening scene, explicit publish."""
    story = create_draft(client, title, visibility)
    root = add_opening(client, story=story)
    published = publish_story(client, story["id"])
    return published, root


def catalog_ids(client) -> set[str]:
    return {story["id"] for story in client.get("/api/v1/stories").json()}


def set_column(db_path, table, column, value, story_id):
    with sqlite3.connect(db_path) as conn:
        conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (value, story_id))


# --- creation, draft and the catalog -----------------------------------------------------------


def test_the_seeded_stories_are_still_published_and_readable(client):
    """The migration's promise, seen from the API: the existing catalog did not empty out."""
    listed = client.get("/api/v1/stories").json()
    assert {"last-train", "lunar-echo"} <= {story["id"] for story in listed}
    assert {story["status"] for story in listed} == {"published"}
    assert {story["derivation_kind"] for story in listed} == {"original"}
    assert client.get("/api/v1/nodes/station").status_code == 200


def test_a_new_story_is_a_draft_only_its_owner_can_see(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    draft = create_draft(client)

    assert draft["status"] == "draft"
    assert draft["derivation_kind"] == "original"
    assert draft["origin_story_id"] == draft["id"]
    assert draft["derivation_depth"] == 0
    assert draft["forked_from_story_id"] is None

    visitor = clients()
    register(visitor, "visitor")
    assert client.get(f"/api/v1/stories/{draft['id']}").status_code == 200
    assert visitor.get(f"/api/v1/stories/{draft['id']}").status_code == 404
    assert draft["id"] not in catalog_ids(client)
    assert draft["id"] not in catalog_ids(visitor)


def test_the_studio_list_shows_the_owner_every_state_and_nobody_else_anything(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    draft = create_draft(client, "A draft")
    published, root = published_story(client, title="A published story")
    archived = create_draft(client, "An archived story")
    add_opening(client, story=archived)
    publish_story(client, archived["id"])
    assert client.post(f"/api/v1/stories/{archived['id']}/archive").status_code == 200

    mine = {story["id"]: story for story in client.get("/api/v1/studio/stories").json()}
    assert set(mine) == {draft["id"], published["id"], archived["id"]}
    assert {story["status"] for story in mine.values()} == {"draft", "published", "archived"}

    visitor = clients()
    register(visitor, "visitor")
    assert visitor.get("/api/v1/studio/stories").json() == []
    anonymous = clients()
    assert anonymous.get("/api/v1/studio/stories").status_code == 401


def test_publishing_needs_an_opening_scene_and_happens_once(client, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story = create_draft(client)

    refused = client.post(f"/api/v1/stories/{story['id']}/publish")
    assert refused.status_code == 409
    assert refused.json()["code"] == "STORY_NO_ROOT"

    add_opening(client, story=story)
    published = client.post(f"/api/v1/stories/{story['id']}/publish")
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert story["id"] in catalog_ids(client)

    again = client.post(f"/api/v1/stories/{story['id']}/publish")
    assert again.status_code == 409
    assert again.json()["code"] == "STORY_ALREADY_PUBLISHED"


def test_the_opening_scene_must_be_official_canon_written_by_the_owner(client, creator_grant, db_path):
    """`STORY_ROOT_NOT_CANON`, reached the only way it can be: a root whose author is not the owner.

    Through the API this cannot happen - the first node of a Story is written by its owner as canon -
    so it is arranged in the database, which is also how a hand-edited or imported database looks.
    """
    register(client, "owner")
    creator_grant(db_path, "owner")
    story = create_draft(client)
    root = add_opening(client, story=story)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE nodes SET author_id = 'user-somebody-else' WHERE id = ?", (root["id"],))

    refused = client.post(f"/api/v1/stories/{story['id']}/publish")

    assert refused.status_code == 409
    assert refused.json()["code"] == "STORY_ROOT_NOT_CANON"


# --- lifecycle transitions the owner controls --------------------------------------------------


def test_metadata_can_be_edited_and_the_lifecycle_fields_cannot(client, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story = create_draft(client)

    updated = client.patch(f"/api/v1/stories/{story['id']}", json={
        "title": "Renamed", "subtitle": "Sub", "description": "Desc", "tags": ["tag"], "visibility": "unlisted",
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Renamed"
    assert updated.json()["tags"] == ["tag"]
    assert updated.json()["visibility"] == "unlisted"
    assert updated.json()["status"] == "draft"

    # Nothing that is not metadata is in the body's vocabulary, and the refusal is not silent.
    for forbidden in [
        {"status": "published"},
        {"moderation_state": "active"},
        {"derivation_kind": "variant"},
        {"origin_story_id": "story-other"},
        {"forked_from_story_id": "story-other"},
        {"derivation_depth": 7},
        {"id": "story-squatted"},
    ]:
        refused = client.patch(f"/api/v1/stories/{story['id']}", json=forbidden)
        assert refused.status_code == 422, (forbidden, refused.text)

    empty = client.patch(f"/api/v1/stories/{story['id']}", json={})
    assert empty.status_code == 422


def test_only_the_owner_may_manage_a_story(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)
    visitor = clients()
    register(visitor, "visitor")

    refusals = [
        visitor.patch(f"/api/v1/stories/{story['id']}", json={"title": "Hijacked"}),
        visitor.post(f"/api/v1/stories/{story['id']}/publish"),
        visitor.post(f"/api/v1/stories/{story['id']}/archive"),
        visitor.patch(f"/api/v1/stories/{story['id']}/branch-policy", json={"branch_policy": "closed"}),
        visitor.patch(f"/api/v1/stories/{story['id']}/derivation-policy", json={"derivation_policy": "closed"}),
    ]
    for refusal in refusals:
        assert refusal.status_code == 403, refusal.text
        assert refusal.json()["code"] == "STORY_NOT_OWNER"

    # A visitor can read a published public Story; being able to read it is not being able to run it.
    assert visitor.get(f"/api/v1/stories/{story['id']}").status_code == 200
    assert root["id"] not in {"", None}


def test_archiving_removes_a_story_from_discovery_without_deleting_its_nodes(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)
    visitor = clients()
    register(visitor, "visitor")
    assert story["id"] in catalog_ids(visitor)

    archived = client.post(f"/api/v1/stories/{story['id']}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    assert story["id"] not in catalog_ids(visitor)

    # "Not in discovery" is not "gone": the read-only door stays open and the graph is intact.
    assert visitor.get(f"/api/v1/stories/{story['id']}").status_code == 200
    assert visitor.get(f"/api/v1/nodes/{root['id']}").status_code == 200
    assert [node["id"] for node in visitor.get(f"/api/v1/stories/{story['id']}/nodes").json()] == [root["id"]]
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE story_id = ?", (story["id"],)).fetchone()[0] == 1

    # An archived Story takes no new canon and no new community routes.
    canon = client.post(f"/api/v1/stories/{story['id']}/nodes", json={**NEXT_CANON, "parent_id": root["id"]})
    assert canon.status_code == 403
    assert canon.json()["code"] == "STORY_ARCHIVED"
    community = visitor.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]})
    assert community.status_code == 403
    assert community.json()["code"] == "STORY_NOT_PUBLISHED"

    assert client.post(f"/api/v1/stories/{story['id']}/archive").status_code == 409


def test_a_private_story_keeps_its_own_reader_and_nobody_else(client, clients, creator_grant, db_path):
    """`visibility` is the audience axis, and it survives publication."""
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client, visibility="private")

    anonymous = clients()
    visitor = clients()
    register(visitor, "visitor")
    assert client.get(f"/api/v1/stories/{story['id']}").status_code == 200
    for browser in (visitor, anonymous):
        assert browser.get(f"/api/v1/stories/{story['id']}").status_code == 404
        assert browser.get(f"/api/v1/nodes/{root['id']}").status_code == 404
    assert story["id"] not in catalog_ids(anonymous)


# --- moderation ---------------------------------------------------------------------------------


def test_a_hidden_story_keeps_its_anchor_and_leaves_discovery_for_everyone_else(
    client, clients, creator_grant, db_path,
):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)
    set_column(db_path, "stories", "moderation_state", "hidden", story["id"])

    visitor = clients()
    register(visitor, "visitor")
    assert story["id"] not in catalog_ids(visitor)
    assert visitor.get(f"/api/v1/stories/{story['id']}").status_code == 404
    assert visitor.get(f"/api/v1/nodes/{root['id']}").status_code == 404

    # The owner still sees what is theirs, and cannot write into a Story under moderation.
    assert client.get(f"/api/v1/stories/{story['id']}").status_code == 200
    refused = client.post(f"/api/v1/stories/{story['id']}/nodes", json={**NEXT_CANON, "parent_id": root["id"]})
    assert refused.status_code == 403
    assert refused.json()["code"] == "STORY_MODERATION_BLOCKED"

    # The anchor survives: moderation hides content, it does not delete the graph.
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE id = ?", (root["id"],)).fetchone()[0] == 1
        assert conn.execute("SELECT status FROM stories WHERE id = ?", (story["id"],)).fetchone()[0] == "published"


def test_a_redacted_node_is_not_readable_and_takes_its_descendants_with_it(
    client, clients, creator_grant, db_path,
):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)
    child = add_opening(client, story=story, payload={**NEXT_CANON, "parent_id": root["id"]})
    set_column(db_path, "nodes", "moderation_state", "redacted", root["id"])

    visitor = clients()
    assert visitor.get(f"/api/v1/nodes/{root['id']}").status_code == 404
    assert visitor.get(f"/api/v1/nodes/{child['id']}").status_code == 404
    listed = visitor.get(f"/api/v1/stories/{story['id']}/nodes").json()
    assert {node["id"] for node in listed} == set()
    # Reading the Story itself is unaffected: the Story is active, one node inside it is not.
    assert visitor.get(f"/api/v1/stories/{story['id']}").status_code == 200
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE story_id = ?", (story["id"],)).fetchone()[0] == 2


# --- the create_node matrix (docs/creator-system-v0.11.md section 11) --------------------------


def test_community_writing_needs_a_published_story_with_open_branching(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story = create_draft(client)
    root = add_opening(client, story=story)
    member = clients()
    register(member, "member")

    # Draft: the owner is told why, and a stranger cannot even see the Story.
    owner_attempt = client.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]})
    assert owner_attempt.status_code == 403
    assert owner_attempt.json()["code"] == "STORY_NOT_PUBLISHED"
    stranger_attempt = member.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]})
    assert stranger_attempt.status_code == 404

    publish_story(client, story["id"])
    first = member.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]})
    assert first.status_code == 201, first.text
    assert first.json()["kind"] == "community"
    assert first.json()["derivation_permission"] == "story_only"

    closed = client.patch(f"/api/v1/stories/{story['id']}/branch-policy", json={"branch_policy": "closed"})
    assert closed.status_code == 200
    refused = member.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]})
    assert refused.status_code == 403
    assert refused.json()["code"] == "COMMUNITY_BRANCHING_CLOSED"
    # Closing the door does not remove the routes that already came through it.
    assert member.get(f"/api/v1/nodes/{first.json()['id']}").status_code == 200

    reopened = client.patch(f"/api/v1/stories/{story['id']}/branch-policy", json={"branch_policy": "open"})
    assert reopened.status_code == 200
    assert member.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"]}).status_code == 201


def test_canon_belongs_to_the_owner_and_survives_losing_the_creator_grant(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)
    other_creator = clients()
    register(other_creator, "other-creator")
    creator_grant(db_path, "other-creator")

    refusal = other_creator.post(f"/api/v1/stories/{story['id']}/nodes", json={**NEXT_CANON, "parent_id": root["id"]})
    assert refusal.status_code == 403
    assert refusal.json()["code"] == "STORY_NOT_OWNER"

    # The owner writes canon in a draft and in a published Story; the grant is not consulted again.
    draft = create_draft(client, "Another draft")
    assert client.post(f"/api/v1/stories/{draft['id']}/nodes", json=OPENING).status_code == 201
    assert client.post(f"/api/v1/stories/{story['id']}/nodes", json={**NEXT_CANON, "parent_id": root["id"]}).status_code == 201


def test_an_owner_without_a_creator_grant_still_runs_the_story_they_own(client, creator_grant, db_path):
    """Ownership, not the grant, is what the Canon and lifecycle endpoints answer to."""
    from app.database import Database
    from app.repository import Repository
    from app.services.creator import CreatorService

    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)

    service = CreatorService(Repository(Database(db_path)))
    service.revoke(service.require_account("owner")["id"])

    assert client.post(f"/api/v1/stories/{story['id']}/nodes", json={**NEXT_CANON, "parent_id": root["id"]}).status_code == 201
    assert client.patch(f"/api/v1/stories/{story['id']}", json={"title": "Renamed"}).status_code == 200
    assert client.post(f"/api/v1/stories/{story['id']}/archive").status_code == 200
    assert client.post("/api/v1/stories", json={"title": "A new one"}).status_code == 403


def test_personal_writing_is_still_not_published_by_the_server(client, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = published_story(client)

    refused = client.post(f"/api/v1/stories/{story['id']}/nodes", json={**COMMUNITY, "parent_id": root["id"], "kind": "personal"})
    assert refused.status_code == 403
