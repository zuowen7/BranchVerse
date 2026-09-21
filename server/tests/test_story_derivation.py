"""Variant Stories: derivation, its permissions, and the provenance it inherits.

Two rules decide everything here, and they are separate on purpose. `derivation_policy` is the Story
owner saying "this world may be taken somewhere else". `derivation_permission` is a community
author saying the same thing about their own contribution - and it defaults to `story_only`, because
a migration must not license old contributions retroactively
(docs/creator-system-v0.11.md sections 7 and 10.2, review plan section 29).
"""

from __future__ import annotations

import sqlite3

from test_api import register

OPENING = {"title": "官方开篇", "choice_label": "开始", "body": "故事从这里开始。", "kind": "canon"}
SECOND = {"title": "官方第二章", "choice_label": "继续", "body": "然后是第二章。", "kind": "canon"}
COMMUNITY = {"title": "社区路线", "choice_label": "留下", "body": "读者续写的内容。", "kind": "community"}


def create_draft(client, title="A new story", visibility="public"):
    response = client.post("/api/v1/stories", json={"title": title, "visibility": visibility})
    assert response.status_code == 201, response.text
    return response.json()


def add_node(client, story_id, payload):
    response = client.post(f"/api/v1/stories/{story_id}/nodes", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def publish_story(client, story_id):
    response = client.post(f"/api/v1/stories/{story_id}/publish")
    assert response.status_code == 200, response.text
    return response.json()


def source_story(client, *, visibility="public", derivation_policy="open") -> tuple[dict, dict]:
    """A published Story with a canon root, owned by whoever `client` is signed in as."""
    story = create_draft(client, "雨夜列车", visibility)
    root = add_node(client, story["id"], OPENING)
    add_node(client, story["id"], {**SECOND, "parent_id": root["id"]})
    if derivation_policy != "open":
        client.patch(f"/api/v1/stories/{story['id']}/derivation-policy", json={"derivation_policy": derivation_policy})
    return publish_story(client, story["id"]), root


def derive(member, story_id, node_id, **overrides):
    return member.post(f"/api/v1/stories/{story_id}/derive", json={
        "source_node_id": node_id, "title": "没有驶来的列车", **overrides,
    })


def test_a_member_without_a_creator_grant_can_derive_a_variant(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)

    member = clients()
    account = register(member, "member")
    created = derive(member, story["id"], root["id"], subtitle="另一个世界", tags=["变体"])

    assert created.status_code == 201, created.text
    variant = created.json()
    assert variant["owner_id"] == account["id"]
    assert variant["status"] == "draft"
    assert variant["derivation_kind"] == "variant"
    assert variant["forked_from_story_id"] == story["id"]
    assert variant["forked_from_node_id"] == root["id"]
    assert variant["origin_story_id"] == story["origin_story_id"] == story["id"]
    assert variant["derivation_depth"] == 1
    assert variant["title"] == "没有驶来的列车"
    assert variant["tags"] == ["变体"]

    # Nothing is copied: the Variant begins empty and its Canon is written by its own owner.
    assert variant["node_count"] == 0
    assert member.get(f"/api/v1/stories/{variant['id']}/nodes").json() == []
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM nodes WHERE story_id = ?", (variant["id"],)).fetchone()[0] == 0

    # A draft Variant is its owner's: not in the catalog, and nobody else can read it.
    assert variant["id"] not in {item["id"] for item in member.get("/api/v1/stories").json()}
    assert client.get(f"/api/v1/stories/{variant['id']}").status_code == 404
    assert variant["id"] in {item["id"] for item in member.get("/api/v1/studio/stories").json()}

    # And its owner can write its canon and publish it, still without a creator grant.
    opening = add_node(member, variant["id"], OPENING)
    published = publish_story(member, variant["id"])
    assert published["status"] == "published"
    assert opening["kind"] == "canon"
    assert variant["id"] in {item["id"] for item in member.get("/api/v1/stories").json()}


def test_the_lineage_walks_from_a_variant_back_to_the_original(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)

    first = clients()
    register(first, "first-variant-author")
    variant_one = derive(first, story["id"], root["id"], title="第一代变体").json()
    variant_one_root = add_node(first, variant_one["id"], OPENING)
    publish_story(first, variant_one["id"])

    second = clients()
    register(second, "second-variant-author")
    variant_two = derive(second, variant_one["id"], variant_one_root["id"], title="第二代变体").json()
    assert variant_two["derivation_depth"] == 2
    assert variant_two["origin_story_id"] == story["id"]
    assert variant_two["forked_from_story_id"] == variant_one["id"]

    lineage = second.get(f"/api/v1/stories/{variant_two['id']}/lineage").json()
    assert [entry["id"] for entry in lineage["lineage"]] == [story["id"], variant_one["id"], variant_two["id"]]
    assert [entry["derivation_depth"] for entry in lineage["lineage"]] == [0, 1, 2]
    assert [entry["derivation_kind"] for entry in lineage["lineage"]] == ["original", "variant", "variant"]
    assert all(entry["accessible"] for entry in lineage["lineage"])
    assert lineage["story"]["id"] == variant_two["id"]

    # The generation below a Story is what a lineage view draws downward.
    below = second.get(f"/api/v1/stories/{story['id']}/lineage").json()["variants"]
    assert [entry["id"] for entry in below] == [variant_one["id"]]
    # A draft Variant is still the author's own business, even inside a lineage somebody can read.
    assert second.get(f"/api/v1/stories/{variant_one['id']}/lineage").json()["variants"][0]["id"] == variant_two["id"]
    assert client.get(f"/api/v1/stories/{variant_two['id']}/lineage").status_code == 404


def test_a_closed_derivation_policy_refuses_new_variants_without_breaking_old_ones(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    member = clients()
    register(member, "member")
    existing = derive(member, story["id"], root["id"]).json()
    add_node(member, existing["id"], OPENING)
    publish_story(member, existing["id"])

    closed = client.patch(f"/api/v1/stories/{story['id']}/derivation-policy", json={"derivation_policy": "closed"})
    assert closed.status_code == 200
    assert closed.json()["derivation_policy"] == "closed"

    refused = derive(member, story["id"], root["id"], title="太晚了")
    assert refused.status_code == 403
    assert refused.json()["code"] == "DERIVATION_NOT_ALLOWED"

    # Closing the policy stops future derivation and nothing else: the Variant already created is
    # still readable and still records where it came from.
    assert member.get(f"/api/v1/stories/{existing['id']}").status_code == 200
    lineage = member.get(f"/api/v1/stories/{existing['id']}/lineage").json()
    assert lineage["lineage"][0]["id"] == story["id"]


def test_derivation_is_only_open_from_a_published_public_story(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    member = clients()
    register(member, "member")

    draft = create_draft(client, "未发布")
    draft_root = add_node(client, draft["id"], OPENING)
    unlisted, unlisted_root = source_story(client, visibility="unlisted")
    private, private_root = source_story(client, visibility="private")

    # A draft is not even visible to the member, so the answer is the same as for a Story that does
    # not exist.
    assert derive(member, draft["id"], draft_root["id"]).status_code == 404
    # An unlisted Story is readable through its link, and still refuses: a public Variant derived
    # from it would leak the original's existence, title and plot.
    assert member.get(f"/api/v1/stories/{unlisted['id']}").status_code == 200
    refused = derive(member, unlisted["id"], unlisted_root["id"])
    assert refused.status_code == 403
    assert refused.json()["code"] == "DERIVATION_NOT_ALLOWED"
    # A private Story is not readable at all.
    assert derive(member, private["id"], private_root["id"]).status_code == 404


def test_a_hidden_source_story_accepts_no_new_variants(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    member = clients()
    register(member, "member")
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE stories SET moderation_state = 'hidden' WHERE id = ?", (story["id"],))

    assert derive(member, story["id"], root["id"]).status_code == 404


def test_the_source_node_must_belong_to_the_source_story(client, clients, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    other, other_root = source_story(client)
    member = clients()
    register(member, "member")

    wrong_story = derive(member, story["id"], other_root["id"])
    assert wrong_story.status_code == 404
    assert wrong_story.json()["code"] == "DERIVATION_SOURCE_INVALID"

    missing = derive(member, story["id"], "node-does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["code"] == "DERIVATION_SOURCE_INVALID"
    assert root["id"] != other_root["id"]


def test_a_community_node_needs_its_author_to_have_opened_it_for_derivation(client, clients, creator_grant, db_path):
    """The default is the safe answer, and the flag is what changes it."""
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    author = clients()
    register(author, "contributor")
    member = clients()
    register(member, "member")

    unopened = add_node(author, story["id"], {**COMMUNITY, "parent_id": root["id"]})
    assert unopened["derivation_permission"] == "story_only"
    refused = derive(member, story["id"], unopened["id"])
    assert refused.status_code == 403
    assert refused.json()["code"] == "DERIVATION_NOT_ALLOWED"

    opened = add_node(author, story["id"], {
        **COMMUNITY, "parent_id": root["id"], "title": "授权过的路线", "derivation_permission": "in_platform",
    })
    assert opened["derivation_permission"] == "in_platform"
    allowed = derive(member, story["id"], opened["id"])
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["forked_from_node_id"] == opened["id"]

    # A canon node carries no consent flag of its own: the Story owner's policy is what governs it.
    canon = add_node(client, story["id"], {**SECOND, "parent_id": root["id"]})
    assert canon["derivation_permission"] == "story_only"
    assert derive(member, story["id"], canon["id"]).status_code == 201


def test_a_derivation_cycle_is_reported_rather_than_walked_forever(client, clients, creator_grant, db_path):
    """Two Stories forked from each other is corrupt data, and the answer is a refusal.

    The API cannot produce it - a Variant may only come from a published Story, and the source has
    to exist first - so it is arranged in the database, which is what a hand-edited or imported
    database looks like.
    """
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    other, other_root = source_story(client)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE stories SET forked_from_story_id = ?, forked_from_node_id = ?, derivation_kind = 'variant' WHERE id = ?",
            (other["id"], other_root["id"], story["id"]),
        )
        conn.execute(
            "UPDATE stories SET forked_from_story_id = ?, forked_from_node_id = ?, derivation_kind = 'variant' WHERE id = ?",
            (story["id"], root["id"], other["id"]),
        )

    member = clients()
    register(member, "member")
    refused = derive(member, story["id"], root["id"])
    assert refused.status_code == 409
    assert refused.json()["code"] == "DERIVATION_CYCLE"


def test_a_variant_survives_its_source_going_private(client, clients, creator_grant, db_path):
    """A Variant is not a hostage of a decision the source owner makes later.

    What survives is the provenance anchor and the Variant's own content; what does not survive is
    the source's title, which stops being readable and is reported as `accessible: false` instead.
    """
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    member = clients()
    register(member, "member")
    variant = derive(member, story["id"], root["id"]).json()
    add_node(member, variant["id"], OPENING)
    publish_story(member, variant["id"])

    assert client.patch(f"/api/v1/stories/{story['id']}", json={"visibility": "private"}).status_code == 200

    assert member.get(f"/api/v1/stories/{variant['id']}").status_code == 200
    lineage = member.get(f"/api/v1/stories/{variant['id']}/lineage").json()
    assert [entry["accessible"] for entry in lineage["lineage"]] == [False, True]
    assert lineage["lineage"][0]["title"] is None
    assert lineage["lineage"][0]["id"] == story["id"]
    # And nothing new can be taken from a source that is no longer public.
    assert derive(member, story["id"], root["id"]).status_code == 404


def test_deriving_spends_the_same_budget_as_the_other_write_paths(clients, db_path, creator_grant, monkeypatch):
    """The owner's own writes are arranged first, against a fresh app with the budget already spent.

    Two applications over one database, because the budget is read when the application starts: the
    first arranges the source Story with the default allowance, and the second is the one that runs
    out after a single derive.
    """
    owner = clients()
    register(owner, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(owner)

    monkeypatch.setenv("BRANCHVERSE_PUBLISH_RATE_LIMIT_ATTEMPTS", "1")
    monkeypatch.setenv("BRANCHVERSE_PUBLISH_RATE_LIMIT_WINDOW_SECONDS", "300")
    member = clients()
    register(member, "member")

    first = derive(member, story["id"], root["id"], title="第一次")
    assert first.status_code == 201, first.text
    second = derive(member, story["id"], root["id"], title="第二次")

    assert second.status_code == 429
    assert int(second.headers["retry-after"]) >= 1


def test_deriving_requires_an_account(client, creator_grant, db_path):
    register(client, "owner")
    creator_grant(db_path, "owner")
    story, root = source_story(client)
    client.post("/api/v1/auth/logout")

    refused = derive(client, story["id"], root["id"])

    assert refused.status_code == 401
