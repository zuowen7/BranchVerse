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
from ..schemas import NodeCreate, StoryCreate


class StoryService:
    def __init__(self, repository: Repository):
        self.repository = repository
        self.stories = repository.stories

    def require_story(self, conn: sqlite3.Connection, story_id: str, viewer_id: str | None) -> dict:
        story = self.stories.get_story(conn, story_id)
        if story is None or (story["visibility"] == "private" and story["owner_id"] != viewer_id):
            raise NotFound("story not found")
        return story

    def require_node(self, conn: sqlite3.Connection, node_id: str, viewer_id: str | None) -> tuple[dict, list[dict]]:
        ancestry = self.stories.ancestors(conn, node_id)
        by_id = {item["id"]: item for item in ancestry}
        node = by_id.get(node_id)
        if node is None:
            raise NotFound("node not found")
        self.require_story(conn, node["story_id"], viewer_id)
        # Descendants of an unreadable personal node cannot disclose its ID or body.
        if any(item["story_id"] != node["story_id"] or (item["kind"] == "personal" and item["author_id"] != viewer_id) for item in ancestry):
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
            if row["kind"] == "personal" and row["author_id"] != viewer_id:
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

    def get_story(self, story_id: str, viewer_id: str | None) -> dict:
        with self.repository.db.connect() as conn:
            story = self.require_story(conn, story_id, viewer_id)
            return self.decorate_stories(conn, [story], viewer_id)[0]

    def create_story(self, payload: StoryCreate, actor_id: str) -> dict:
        with self.repository.db.transaction() as conn:
            self.insert_story(conn, payload, actor_id)
        return self.get_story(payload.id, actor_id)

    def insert_story(self, conn: sqlite3.Connection, payload: StoryCreate, actor_id: str) -> None:
        if self.stories.get_story(conn, payload.id):
            raise Conflict("story id already exists")
        timestamp = now_iso()
        self.stories.insert_story(conn, {**payload.model_dump(), "owner_id": actor_id, "created_at": timestamp, "updated_at": timestamp})

    def get_node(self, node_id: str, viewer_id: str | None) -> dict:
        with self.repository.db.connect() as conn:
            node, _ = self.require_node(conn, node_id, viewer_id)
            return self.decorate_nodes(conn, [node], viewer_id)[0]

    def list_nodes(self, story_id: str, parent_id: str | None, ranking: str, viewer_id: str | None) -> list[dict]:
        with self.repository.db.connect() as conn:
            self.require_story(conn, story_id, viewer_id)
            if parent_id is not None:
                parent, _ = self.require_node(conn, parent_id, viewer_id)
                if parent["story_id"] != story_id:
                    raise InvalidOperation("parent node belongs to another story")
                rows = [row for row in self.stories.list_node_rows(conn, story_id, parent_id) if row["kind"] != "personal" or row["author_id"] == viewer_id]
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

    def insert_node(self, conn: sqlite3.Connection, story_id: str, payload: NodeCreate, actor_id: str, key: str | None = None) -> str:
        story = self.require_story(conn, story_id, actor_id)
        if payload.kind == "personal":
            raise Forbidden("personal route publishing is not available")
        if payload.kind == "canon" and story["owner_id"] != actor_id:
            raise Forbidden("only the story owner may create an official route")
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
            **payload.model_dump(), "id": node_id, "story_id": story_id, "author_id": actor_id,
            **provenance(node_id, payload.kind, parent), "created_at": timestamp,
        }
        self.stories.insert_node(conn, node, timestamp)
        self.repository.interactions.insert_event(conn, story_id, node_id, actor_id, BRANCH_PUBLISH, None, timestamp)
        if key is not None:
            self.stories.insert_publish_request(conn, actor_id, key, payload_hash, node_id)
        return node_id
