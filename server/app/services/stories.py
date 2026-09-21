from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from ..clock import now_iso
from ..errors import Conflict, Forbidden, InvalidOperation, NotFound
from ..event_types import BRANCH_PUBLISH
from ..repository import Repository
from ..route_rules import created_timestamp, hot_score, provenance
from ..schemas import (
    BranchPolicyIn,
    DerivationPolicyIn,
    NodeCreate,
    OriginalStoryCreate,
    StoryCreate,
    StoryDeriveIn,
    StoryPatchIn,
)

# Server-generated and immutable. Shaped like the node ids the server already issues, and kept to
# a whitelist of characters because the value reaches the API path, a frontend route and a
# localStorage key. Nothing derives it from the title: a Story may be renamed, and its id must not
# move when it is. See docs/architecture-audit-2026-09-18.md section 2.5.
STORY_ID_PREFIX = "story-"
STORY_ID_RANDOM_LENGTH = 12


class StoryService:
    def __init__(self, repository: Repository):
        self.repository = repository
        self.stories = repository.stories

    # --- access -------------------------------------------------------------------------------

    @staticmethod
    def can_read_story(story: dict, viewer_id: str | None) -> bool:
        """The one place that decides whether this viewer may see this Story.

        Three axes are folded in here and nowhere else: the lifecycle (`status`), the audience
        (`visibility`) and the platform's gate (`moderation_state`), plus who is asking. An owner
        sees their own Story in every state, because a draft they cannot read is a draft they
        cannot finish and a hidden Story they cannot read is one they cannot appeal. Everyone else
        needs `published` - archived keeps a read-only door for public/unlisted, drafts do not - and
        `active` moderation, and never sees `private`.
        """
        if viewer_id is not None and story["owner_id"] == viewer_id:
            return True
        if story["status"] == "draft" or story["moderation_state"] != "active":
            return False
        return story["visibility"] != "private"

    @staticmethod
    def node_is_visible(row: dict, viewer_id: str | None) -> bool:
        """Whether this node can be shown to this viewer at all.

        Personal writing stays private to its author, and a hidden or redacted node is shown to
        nobody: moderation preserves the row as a graph anchor, not as something to read.
        """
        if row.get("moderation_state", "active") != "active":
            return False
        return row["kind"] != "personal" or row["author_id"] == viewer_id

    def require_story(self, conn: sqlite3.Connection, story_id: str, viewer_id: str | None) -> dict:
        story = self.stories.get_story(conn, story_id)
        if story is None or not self.can_read_story(story, viewer_id):
            # One answer for "does not exist" and "may not read": a distinct 403 would let a
            # stranger enumerate drafts by whether the response changed.
            raise NotFound("story not found")
        return story

    def require_owned_story(self, conn: sqlite3.Connection, story_id: str, actor_id: str) -> dict:
        """The Story, if this account owns it.

        Ownership is the whole of Story management: a grant decides who may *start* an Original
        Story, and `owner_id` decides who may run one afterwards. That split is why revoking a
        Creator grant does not strand the Stories they already own.
        """
        story = self.require_story(conn, story_id, actor_id)
        if story["owner_id"] != actor_id:
            raise Forbidden("only the story owner may manage this story", code="STORY_NOT_OWNER")
        return story

    def require_node(self, conn: sqlite3.Connection, node_id: str, viewer_id: str | None) -> tuple[dict, list[dict]]:
        ancestry = self.stories.ancestors(conn, node_id)
        by_id = {item["id"]: item for item in ancestry}
        node = by_id.get(node_id)
        if node is None:
            raise NotFound("node not found")
        self.require_story(conn, node["story_id"], viewer_id)
        # Descendants of an unreadable personal or moderated node cannot disclose its ID or body.
        if any(item["story_id"] != node["story_id"] or not self.node_is_visible(item, viewer_id) for item in ancestry):
            raise NotFound("node not found")
        seen = {node_id}
        ordered: list[dict] = []
        cursor = node
        while cursor["parent_id"] is not None:
            parent_id = cursor["parent_id"]
            if parent_id in seen or parent_id not in by_id:
                raise InvalidOperation("invalid narrative ancestry")
            seen.add(parent_id)
            cursor = by_id[parent_id]
            ordered.append(cursor)
        ordered.reverse()
        return node, ordered

    @staticmethod
    def visible_ids(rows: list[dict], viewer_id: str | None) -> set[str]:
        children: dict[str, list[str]] = {}
        hidden: set[str] = set()
        for row in rows:
            if row["parent_id"] is not None:
                children.setdefault(row["parent_id"], []).append(row["id"])
            if not StoryService.node_is_visible(row, viewer_id):
                hidden.add(row["id"])
        pending = list(hidden)
        while pending:
            for child_id in children.get(pending.pop(), []):
                if child_id not in hidden:
                    hidden.add(child_id)
                    pending.append(child_id)
        return {row["id"] for row in rows} - hidden

    def decorate_nodes(self, conn: sqlite3.Connection, rows: list[dict], viewer_id: str | None) -> list[dict]:
        metrics = self.stories.metrics(conn, [row["id"] for row in rows], viewer_id)
        current = datetime.now(timezone.utc)
        result = []
        for row in rows:
            item = dict(row)
            counters = metrics[item["id"]]
            likes = counters["likes"] + item.pop("base_likes")
            item.update(
                ending=bool(item["ending"]), likes=likes, plays=counters["plays"], completions=counters["completions"],
                viewer_has_liked=bool(counters["viewer_has_liked"]),
                hot_score=hot_score(likes, counters["plays"], counters["completions"], item["created_at"], current),
            )
            result.append(item)
        return result

    def decorate_stories(self, conn: sqlite3.Connection, stories: list[dict], viewer_id: str | None) -> list[dict]:
        rows = self.stories.visibility_rows(conn, [story["id"] for story in stories])
        visible = self.visible_ids(rows, viewer_id)
        metrics = {story["id"]: {"node_count": 0, "community_count": 0, "plays": 0} for story in stories}
        for row in rows:
            if row["id"] in visible:
                metrics[row["story_id"]]["node_count"] += 1
                metrics[row["story_id"]]["community_count"] += int(row["kind"] == "community")
        for count in self.stories.story_play_counts(conn, list(metrics)):
            if count["node_id"] is None or count["node_id"] in visible:
                metrics[count["story_id"]]["plays"] += count["plays"]
        return [{**story, **metrics[story["id"]]} for story in stories]

    def list_stories(self, viewer_id: str | None) -> list[dict]:
        with self.repository.db.connect() as conn:
            return self.decorate_stories(conn, self.stories.list_public_stories(conn), viewer_id)

    def list_owned_stories(self, actor_id: str) -> list[dict]:
        """Everything this account owns, in every state - the Studio list, not the catalog."""
        with self.repository.db.connect() as conn:
            return self.decorate_stories(conn, self.stories.list_owned_stories(conn, actor_id), actor_id)

    def get_story(self, story_id: str, viewer_id: str | None) -> dict:
        with self.repository.db.connect() as conn:
            story = self.require_story(conn, story_id, viewer_id)
            return self.decorate_stories(conn, [story], viewer_id)[0]

    def story_lineage(self, story_id: str, viewer_id: str | None) -> dict:
        """The derivation line this Story sits in, oldest first, plus the generation below it.

        An ancestor the viewer may no longer read is still named, with `accessible: false` and no
        title: the provenance anchor has to survive its source going private or hidden, or a
        published Variant would break because of a decision made later about a different Story.
        """
        with self.repository.db.connect() as conn:
            story = self.require_story(conn, story_id, viewer_id)
            chain = self.derivation_chain(conn, story_id)
            variants = [
                variant for variant in self.stories.list_variants(conn, story_id)
                if self.can_read_story(variant, viewer_id)
            ]
            decorated = self.decorate_stories(conn, [story], viewer_id)[0]
            return {
                "story": decorated,
                "lineage": [self.lineage_entry(item, viewer_id) for item in reversed(chain)],
                "variants": [self.lineage_entry(item, viewer_id) for item in variants],
            }

    def lineage_entry(self, story: dict, viewer_id: str | None) -> dict:
        accessible = self.can_read_story(story, viewer_id)
        return {
            "id": story["id"],
            "title": story["title"] if accessible else None,
            "derivation_kind": story["derivation_kind"],
            "derivation_depth": story["derivation_depth"],
            "forked_from_story_id": story["forked_from_story_id"],
            "forked_from_node_id": story["forked_from_node_id"],
            "origin_story_id": story["origin_story_id"],
            "accessible": accessible,
        }

    def derivation_chain(self, conn: sqlite3.Connection, story_id: str) -> list[dict]:
        """This Story and every Story it was forked from, newest first.

        Walked here rather than only in SQL because a chain with a loop in it must be reported, not
        silently deduplicated by the recursive query: `derivation_depth` and `origin_story_id` are
        inherited from the source at creation, so a cycle means the exported provenance of every
        Story in it is wrong.
        """
        chain = self.stories.derivation_ancestors(conn, story_id)
        by_id = {row["id"]: row for row in chain}
        seen: list[str] = []
        cursor: str | None = story_id
        while cursor is not None:
            if cursor in seen:
                raise Conflict("this story's derivation chain contains a cycle", code="DERIVATION_CYCLE")
            if cursor not in by_id:
                raise Conflict("this story's derivation chain is broken", code="DERIVATION_SOURCE_INVALID")
            seen.append(cursor)
            cursor = by_id[cursor]["forked_from_story_id"]
        return [by_id[entry] for entry in seen]

    def generate_story_id(self, conn: sqlite3.Connection) -> str:
        """A fresh server-generated Story id.

        Retried rather than assumed unique: the loop is over the primary key, so it cannot hand back
        an id that is already taken, and the number of attempts only matters to a reader wondering
        what happens in the impossible case.
        """
        for _ in range(8):
            candidate = f"{STORY_ID_PREFIX}{uuid.uuid4().hex[:STORY_ID_RANDOM_LENGTH]}"
            if self.stories.get_story(conn, candidate) is None:
                return candidate
        raise Conflict("could not allocate a unique story id")

    def create_original_story(self, payload: OriginalStoryCreate, actor_id: str) -> dict:
        """`POST /api/v1/stories`: a new Original Story, owned by the caller, in draft."""
        with self.repository.db.transaction() as conn:
            story_id = self.insert_original_story(conn, payload, actor_id)
        return self.get_story(story_id, actor_id)

    def insert_original_story(self, conn: sqlite3.Connection, payload: OriginalStoryCreate, actor_id: str) -> str:
        story_id = self.generate_story_id(conn)
        timestamp = now_iso()
        # Publication is not a side effect of creation: the Story begins as a draft, and becomes
        # discoverable only through an explicit publish that checks it has an opening scene.
        self.stories.insert_story(conn, {
            **payload.model_dump(), "id": story_id, "owner_id": actor_id,
            "status": "draft", "branch_policy": "open", "derivation_policy": "open",
            "moderation_state": "active", "derivation_kind": "original",
            "forked_from_story_id": None, "forked_from_node_id": None,
            "origin_story_id": story_id, "derivation_depth": 0,
            "created_at": timestamp, "updated_at": timestamp,
        })
        return story_id

    def insert_story(self, conn: sqlite3.Connection, payload: StoryCreate, actor_id: str) -> None:
        """Import a Story that already exists, under the id it came with.

        The id is named by the caller because the caller is the seed or an importer, and the Story
        is understood to have been published already - which is the same thing migration 6 says
        about every Story that predates the lifecycle columns. The API path does not come through
        here; see `insert_original_story`.
        """
        if self.stories.get_story(conn, payload.id):
            raise Conflict("story id already exists")
        timestamp = now_iso()
        self.stories.insert_story(conn, {
            **payload.model_dump(), "owner_id": actor_id,
            "status": "published", "branch_policy": "open", "derivation_policy": "open",
            "moderation_state": "active", "derivation_kind": "original",
            "forked_from_story_id": None, "forked_from_node_id": None,
            "origin_story_id": payload.id, "derivation_depth": 0,
            "created_at": timestamp, "updated_at": timestamp,
        })

    def derive_variant_story(self, source_story_id: str, payload: StoryDeriveIn, actor_id: str) -> dict:
        """`POST /api/v1/stories/{source_story_id}/derive`: a new Variant Story, in draft.

        Nothing is copied except provenance. The Variant starts with no nodes at all, and its owner
        writes its Canon afterwards - which is also why a Member can own one without being a
        Creator.
        """
        with self.repository.db.transaction() as conn:
            story_id = self.insert_variant_story(conn, source_story_id, payload, actor_id)
        return self.get_story(story_id, actor_id)

    def insert_variant_story(
        self,
        conn: sqlite3.Connection,
        source_story_id: str,
        payload: StoryDeriveIn,
        actor_id: str,
    ) -> str:
        source = self.require_story(conn, source_story_id, actor_id)
        # Derivation is only open from a Story that is published, public and unmoderated. The public
        # part is not decoration: without it somebody holding an unlisted link could derive a public
        # Variant and leak the original's existence, title and plot.
        if source["status"] != "published" or source["visibility"] != "public" or source["moderation_state"] != "active":
            raise Forbidden("this story cannot be used as a variant source", code="DERIVATION_NOT_ALLOWED")
        if source["derivation_policy"] != "open":
            raise Forbidden("this story does not allow variant stories", code="DERIVATION_NOT_ALLOWED")

        node = self.stories.get_raw_node(conn, payload.source_node_id)
        if node is None or node["story_id"] != source_story_id or not self.node_is_visible(node, actor_id):
            raise NotFound("no such source node in this story", code="DERIVATION_SOURCE_INVALID")
        # Two different consents. Canon belongs to the Story owner, whose derivation_policy is the
        # only permission needed. A community contribution belongs to its author, who has to have
        # said `in_platform` when they published it - nodes that predate the field, and nodes whose
        # author left the box unticked, are `story_only` and refuse here.
        if node["kind"] == "personal" or (node["kind"] == "community" and node["derivation_permission"] != "in_platform"):
            raise Forbidden("this contribution was not opened for in-platform derivation", code="DERIVATION_NOT_ALLOWED")

        origin = source["origin_story_id"]
        if origin is None:
            raise Conflict("the source story has no origin to inherit", code="DERIVATION_SOURCE_INVALID")
        chain = self.derivation_chain(conn, source_story_id)
        story_id = self.generate_story_id(conn)
        seen = {row["id"] for row in chain}
        if story_id in seen:  # unreachable with a generated id, and the invariant is the point
            raise Conflict("deriving here would create a story cycle", code="DERIVATION_CYCLE")

        timestamp = now_iso()
        self.stories.insert_story(conn, {
            **payload.model_dump(exclude={"source_node_id"}), "id": story_id, "owner_id": actor_id,
            "status": "draft", "branch_policy": "open", "derivation_policy": "open",
            "moderation_state": "active", "derivation_kind": "variant",
            "forked_from_story_id": source_story_id, "forked_from_node_id": payload.source_node_id,
            "origin_story_id": origin, "derivation_depth": int(source["derivation_depth"]) + 1,
            "created_at": timestamp, "updated_at": timestamp,
        })
        return story_id

    def update_story_metadata(self, story_id: str, payload: StoryPatchIn, actor_id: str) -> dict:
        fields = payload.model_dump(exclude_unset=True)
        with self.repository.db.transaction() as conn:
            self.require_owned_story(conn, story_id, actor_id)
            self.stories.update_story_metadata(conn, story_id, fields, now_iso())
        return self.get_story(story_id, actor_id)

    def publish_story(self, story_id: str, actor_id: str) -> dict:
        with self.repository.db.transaction() as conn:
            story = self.require_owned_story(conn, story_id, actor_id)
            self.assert_publishable(conn, story)
            self.stories.update_story_status(conn, story_id, "published", now_iso())
        return self.get_story(story_id, actor_id)

    def assert_publishable(self, conn: sqlite3.Connection, story: dict) -> None:
        """Everything that has to be true before a Story is offered to readers.

        Deliberately no Creator-grant check: the grant decides who may *start* a Story, and once it
        exists publication is the owner's decision. Requiring it here would mean a revoked grant
        could hold an already-written Story hostage.
        """
        if story["status"] != "draft":
            raise Conflict("this story has already been published or archived", code="STORY_ALREADY_PUBLISHED")
        if story["moderation_state"] != "active":
            raise Forbidden("this story is under moderation and cannot be published", code="STORY_MODERATION_BLOCKED")
        root_id = story["root_node_id"]
        if not root_id:
            raise Conflict("a story needs an opening scene before it can be published", code="STORY_NO_ROOT")
        root = self.stories.get_raw_node(conn, root_id)
        if (
            root is None
            or root["story_id"] != story["id"]
            or root["parent_id"] is not None
            or root["kind"] != "canon"
            or root["author_id"] != story["owner_id"]
        ):
            raise Conflict("the opening scene must be official canon written by the story owner", code="STORY_ROOT_NOT_CANON")
        if story["derivation_kind"] == "variant":
            # Only that the source still exists: a Variant survives its source Story later becoming
            # private, hidden or archived, and this is where that promise is kept.
            source_story = self.stories.get_story(conn, story["forked_from_story_id"] or "")
            source_node = self.stories.get_raw_node(conn, story["forked_from_node_id"] or "")
            if source_story is None or source_node is None or source_node["story_id"] != source_story["id"]:
                raise Conflict("this variant's source story or source node no longer exists", code="DERIVATION_SOURCE_INVALID")

    def archive_story(self, story_id: str, actor_id: str) -> dict:
        """Take a Story out of discovery without deleting a single node of it."""
        with self.repository.db.transaction() as conn:
            story = self.require_owned_story(conn, story_id, actor_id)
            if story["status"] != "published":
                raise Conflict("only a published story can be archived", code="STORY_NOT_PUBLISHED")
            self.stories.update_story_status(conn, story_id, "archived", now_iso())
        return self.get_story(story_id, actor_id)

    def set_branch_policy(self, story_id: str, payload: BranchPolicyIn, actor_id: str) -> dict:
        with self.repository.db.transaction() as conn:
            self.require_owned_story(conn, story_id, actor_id)
            self.stories.update_branch_policy(conn, story_id, payload.branch_policy, now_iso())
        return self.get_story(story_id, actor_id)

    def set_derivation_policy(self, story_id: str, payload: DerivationPolicyIn, actor_id: str) -> dict:
        """Close or open future derivation. Closing it never removes a Variant that exists."""
        with self.repository.db.transaction() as conn:
            self.require_owned_story(conn, story_id, actor_id)
            self.stories.update_derivation_policy(conn, story_id, payload.derivation_policy, now_iso())
        return self.get_story(story_id, actor_id)

    def get_node(self, node_id: str, viewer_id: str | None) -> dict:
        with self.repository.db.connect() as conn:
            node, _ = self.require_node(conn, node_id, viewer_id)
            return self.decorate_nodes(conn, [node], viewer_id)[0]

    def reader(self, story_id: str, node_id: str, viewer_id: str | None) -> dict:
        """Return the complete reader scene in one transaction and batched reads."""
        with self.repository.db.transaction() as conn:
            story = self.require_story(conn, story_id, viewer_id)
            node, ancestors = self.require_node(conn, node_id, viewer_id)
            if node["story_id"] != story_id:
                raise NotFound("node not found")
            choices = [row for row in self.stories.list_node_rows(conn, story_id, node_id)
                       if self.node_is_visible(row, viewer_id)]
            branch_root = None
            if node.get("branch_root_node_id"):
                branch_root = self.stories.get_raw_node(conn, node["branch_root_node_id"])
                if branch_root is not None and not self.node_is_visible(branch_root, viewer_id):
                    branch_root = None
            all_nodes = [*ancestors, node, *choices]
            # Preserve order while avoiding duplicate current/lineage rows.
            unique = {item["id"]: item for item in all_nodes}
            decorated = {item["id"]: item for item in self.decorate_nodes(conn, list(unique.values()), viewer_id)}
            author_ids = [item["author_id"] for item in unique.values()]
            if branch_root:
                author_ids.append(branch_root["author_id"])
            authors = self.stories.public_author_summaries(conn, author_ids)
            story_out = self.decorate_stories(conn, [story], viewer_id)[0]
            return {
                "story": story_out,
                "current_node": decorated[node_id],
                "choices": [decorated[item["id"]] for item in choices],
                "lineage": [decorated[item["id"]] for item in ancestors],
                "branch_root": decorated.get(branch_root["id"]) if branch_root else None,
                "authors": authors,
            }

    def list_nodes(self, story_id: str, parent_id: str | None, ranking: str, viewer_id: str | None) -> list[dict]:
        with self.repository.db.connect() as conn:
            self.require_story(conn, story_id, viewer_id)
            if parent_id is not None:
                parent, _ = self.require_node(conn, parent_id, viewer_id)
                if parent["story_id"] != story_id:
                    raise InvalidOperation("parent node belongs to another story")
                rows = [row for row in self.stories.list_node_rows(conn, story_id, parent_id) if self.node_is_visible(row, viewer_id)]
            else:
                rows = self.stories.list_node_rows(conn, story_id, None)
                visible = self.visible_ids(rows, viewer_id)
                rows = [row for row in rows if row["id"] in visible]
            nodes = self.decorate_nodes(conn, rows, viewer_id)
        if ranking == "newest":
            return sorted(nodes, key=lambda node: (-created_timestamp(node["created_at"]), node["id"]))
        if ranking == "canon":
            return sorted(nodes, key=lambda node: (node["kind"] != "canon", -node["hot_score"], node["id"]))
        return sorted(nodes, key=lambda node: (-node["hot_score"], node["id"]))

    def lineage(self, node_id: str, viewer_id: str | None) -> dict:
        with self.repository.db.connect() as conn:
            node, ancestors = self.require_node(conn, node_id, viewer_id)
            decorated = self.decorate_nodes(conn, [*ancestors, node], viewer_id)
            return {"node": decorated[-1], "ancestors": decorated[:-1], "branch_root": decorated[-1] if node["branch_root_node_id"] else None}

    def create_node(self, story_id: str, payload: NodeCreate, actor_id: str, key: str | None = None) -> dict:
        with self.repository.db.transaction() as conn:
            node_id = self.insert_node(conn, story_id, payload, actor_id, key)
            node, _ = self.require_node(conn, node_id, actor_id)
            return self.decorate_nodes(conn, [node], actor_id)[0]

    def assert_may_write_node(self, story: dict, kind: str, actor_id: str) -> None:
        """Section 11 of the Creator plan, in one place.

        Canon is the Story owner's and nobody else's - not another Creator, not a Member. It is also
        the one write that survives a revoked grant, because ownership and not the grant is what
        allows it: "Member 可以把一个分支发展成自己的新世界" only means something if that Member can
        then keep writing it. Community writing belongs to any active member, but only inside a Story
        that is published and open for continuations, and moderation blocks both.

        Whether the account is active at all is not asked here: it is asked before the service is
        called, by the endpoint that also decides whether the account may publish anything yet.
        """
        if story["moderation_state"] != "active":
            raise Forbidden("this story is under moderation and cannot be written to", code="STORY_MODERATION_BLOCKED")
        if kind == "canon":
            if story["owner_id"] != actor_id:
                raise Forbidden("only the story owner may write official canon", code="STORY_NOT_OWNER")
            if story["status"] == "archived":
                raise Forbidden("an archived story no longer accepts new canon", code="STORY_ARCHIVED")
            return
        if story["status"] != "published":
            raise Forbidden("community routes can only be added to a published story", code="STORY_NOT_PUBLISHED")
        if story["branch_policy"] != "open":
            raise Forbidden("this story does not accept community routes", code="COMMUNITY_BRANCHING_CLOSED")

    def insert_node(self, conn: sqlite3.Connection, story_id: str, payload: NodeCreate, actor_id: str, key: str | None = None) -> str:
        story = self.require_story(conn, story_id, actor_id)
        if payload.kind == "personal":
            raise Forbidden("personal route publishing is not available")
        self.assert_may_write_node(story, payload.kind, actor_id)
        parent = None
        if payload.parent_id is not None:
            parent, _ = self.require_node(conn, payload.parent_id, actor_id)
            if parent["story_id"] != story_id:
                raise InvalidOperation("parent node belongs to another story")
        elif payload.kind != "canon":
            raise InvalidOperation("community nodes require a parent")

        payload_hash = hashlib.sha256(json.dumps({"story_id": story_id, **payload.model_dump()}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        if key is not None:
            if not key.strip() or len(key) > 128:
                raise InvalidOperation("Idempotency-Key must contain 1-128 characters")
            previous = self.stories.get_publish_request(conn, actor_id, key)
            if previous:
                if previous["payload_hash"] != payload_hash:
                    raise Conflict("Idempotency-Key was already used for different content")
                self.require_node(conn, previous["node_id"], actor_id)
                return previous["node_id"]
        if parent is None and story["root_node_id"] is not None:
            raise Conflict("story already has a root node")
        node_id = payload.id or f"node-{uuid.uuid4().hex[:12]}"
        if self.stories.get_raw_node(conn, node_id):
            raise Conflict("node id already exists")
        timestamp = now_iso()
        node = {
            **payload.model_dump(),
            "id": node_id, "story_id": story_id, "author_id": actor_id,
            # Canon is governed by the Story owner's derivation_policy, so a consent flag on the
            # node would be a second answer to a question that already has one. Community nodes
            # keep whatever their author chose, which defaults to the safe `story_only`.
            "derivation_permission": payload.derivation_permission if payload.kind == "community" else "story_only",
            **provenance(node_id, payload.kind, parent), "created_at": timestamp,
        }
        self.stories.insert_node(conn, node, timestamp)
        self.repository.interactions.insert_event(conn, story_id, node_id, actor_id, BRANCH_PUBLISH, None, timestamp)
        if key is not None:
            self.stories.insert_publish_request(conn, actor_id, key, payload_hash, node_id)
        return node_id
