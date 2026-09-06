from __future__ import annotations

import json
import hashlib
import hmac
import math
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerifyMismatchError

from .database import Database, decode_story
from .schemas import EventIn, NodeCreate, RegisterIn, StoryCreate, UserUpsert

PASSWORD_HASHER = PasswordHasher()
SESSION_DAYS = 30


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def age_hours(created_at: str) -> float:
    try:
        dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    except ValueError:
        return 0.0


class Repository:
    def __init__(self, db: Database):
        self.db = db

    def upsert_user(self, user_id: str, payload: UserUpsert) -> dict:
        timestamp = now_iso()
        with self.db.connect() as conn:
            existing = conn.execute("SELECT created_at FROM users WHERE id = ?", (user_id,)).fetchone()
            created_at = existing["created_at"] if existing else timestamp
            conn.execute(
                """
                INSERT INTO users(id, handle, display_name, bio, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    handle = excluded.handle,
                    display_name = excluded.display_name,
                    bio = excluded.bio,
                    updated_at = excluded.updated_at
                """,
                (user_id, payload.handle, payload.display_name, payload.bio, created_at, timestamp),
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())

    def register_user(self, payload: RegisterIn) -> dict:
        user_id = f"user-{uuid.uuid4().hex}"
        timestamp = now_iso()
        password_hash = PASSWORD_HASHER.hash(payload.password)
        with self.db.connect() as conn:
            try:
                conn.execute(
                    "INSERT INTO users(id, handle, display_name, bio, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, payload.handle, payload.display_name, payload.bio, timestamp, timestamp),
                )
                conn.execute(
                    "INSERT INTO auth_accounts(user_id, password_hash, created_at) VALUES (?, ?, ?)",
                    (user_id, password_hash, timestamp),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError("handle already exists") from exc
            return dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())

    def authenticate(self, handle: str, password: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT users.*, auth_accounts.password_hash FROM users JOIN auth_accounts ON auth_accounts.user_id = users.id WHERE users.handle = ?",
                (handle,),
            ).fetchone()
            if not row:
                return None
            try:
                valid = PASSWORD_HASHER.verify(row["password_hash"], password)
            except (InvalidHash, VerifyMismatchError):
                return None
            if not valid:
                return None
            if PASSWORD_HASHER.check_needs_rehash(row["password_hash"]):
                conn.execute("UPDATE auth_accounts SET password_hash = ? WHERE user_id = ?", (PASSWORD_HASHER.hash(password), row["id"]))
                conn.commit()
            return {key: row[key] for key in ("id", "handle", "display_name", "bio", "created_at", "updated_at")}

    @staticmethod
    def _token_hash(token: str, secret: str) -> str:
        return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()

    def create_session(self, user_id: str, secret: str) -> str:
        token = secrets.token_urlsafe(32)
        timestamp = now_iso()
        expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (timestamp,))
            conn.execute(
                "INSERT INTO sessions(token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (self._token_hash(token, secret), user_id, expires_at, timestamp),
            )
            conn.commit()
        return token

    def user_for_session(self, token: str | None, secret: str) -> dict | None:
        if not token:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
                (self._token_hash(token, secret), now_iso()),
            ).fetchone()
            return dict(row) if row else None

    def revoke_session(self, token: str | None, secret: str) -> None:
        if not token:
            return
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (self._token_hash(token, secret),))
            conn.commit()

    def create_story(self, payload: StoryCreate) -> dict:
        timestamp = now_iso()
        with self.db.connect() as conn:
            if not conn.execute("SELECT 1 FROM users WHERE id = ?", (payload.owner_id,)).fetchone():
                raise ValueError("owner user does not exist")
            try:
                conn.execute(
                    """
                    INSERT INTO stories(id, owner_id, title, subtitle, description, tags_json, visibility, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        payload.id,
                        payload.owner_id,
                        payload.title,
                        payload.subtitle,
                        payload.description,
                        json.dumps(payload.tags, ensure_ascii=False),
                        payload.visibility,
                        timestamp,
                        timestamp,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError("story id already exists") from exc
        result = self.get_story(payload.id)
        assert result is not None
        return result

    def get_story(self, story_id: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
            if not row:
                return None
            item = decode_story(row)
            metrics = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM nodes WHERE story_id = ?) AS node_count,
                    (SELECT COUNT(*) FROM nodes WHERE story_id = ? AND kind = 'community') AS community_count,
                    (SELECT COUNT(*) FROM events WHERE story_id = ? AND event_type = 'play') AS plays
                """,
                (story_id, story_id, story_id),
            ).fetchone()
            item.update(dict(metrics))
            return item

    def list_stories(self) -> list[dict]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id FROM stories WHERE visibility != 'private' ORDER BY updated_at DESC"
            ).fetchall()
        return [story for row in rows if (story := self.get_story(row["id"]))]

    def create_node(self, story_id: str, payload: NodeCreate, author_id: str, allow_non_community: bool = False) -> dict:
        node_id = payload.id or f"node-{uuid.uuid4().hex[:12]}"
        timestamp = now_iso()
        with self.db.connect() as conn:
            if payload.kind != "community" and not allow_non_community:
                raise ValueError("only community routes may be published")
            story = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
            if not story:
                raise LookupError("story not found")
            if not conn.execute("SELECT 1 FROM users WHERE id = ?", (author_id,)).fetchone():
                raise ValueError("author user does not exist")

            parent = None
            if payload.parent_id:
                parent = conn.execute("SELECT * FROM nodes WHERE id = ?", (payload.parent_id,)).fetchone()
                if not parent:
                    raise ValueError("parent node does not exist")
                if parent["story_id"] != story_id:
                    raise ValueError("parent node belongs to another story")
            elif story["root_node_id"]:
                raise ValueError("story already has a root node")

            if payload.kind == "canon":
                branched_from = None
                branch_root = None
                branch_depth = 0
            elif parent is None:
                raise ValueError("community/personal nodes require a parent")
            else:
                branched_from = parent["id"]
                if parent["kind"] == "canon" or not parent["branch_root_node_id"]:
                    branch_root = node_id
                    branch_depth = 1
                else:
                    branch_root = parent["branch_root_node_id"]
                    branch_depth = int(parent["branch_depth"]) + 1

            try:
                conn.execute(
                    """
                    INSERT INTO nodes(
                        id, story_id, parent_id, title, choice_label, body, author_id, kind, ending,
                        branched_from_node_id, branch_root_node_id, branch_depth, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        node_id,
                        story_id,
                        payload.parent_id,
                        payload.title,
                        payload.choice_label,
                        payload.body,
                        author_id,
                        payload.kind,
                        int(payload.ending),
                        branched_from,
                        branch_root,
                        branch_depth,
                        timestamp,
                    ),
                )
                if parent is None:
                    conn.execute(
                        "UPDATE stories SET root_node_id = ?, updated_at = ? WHERE id = ?",
                        (node_id, timestamp, story_id),
                    )
                else:
                    conn.execute("UPDATE stories SET updated_at = ? WHERE id = ?", (timestamp, story_id))
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError("node id already exists") from exc
        result = self.get_node(node_id, author_id)
        assert result is not None
        return result

    def _node_metrics(self, conn: sqlite3.Connection, node_id: str) -> tuple[int, int, int]:
        likes = conn.execute(
            "SELECT COUNT(*) AS count FROM reactions WHERE node_id = ? AND kind = 'like'",
            (node_id,),
        ).fetchone()["count"]
        rows = conn.execute(
            "SELECT event_type, COUNT(*) AS count FROM events WHERE node_id = ? GROUP BY event_type",
            (node_id,),
        ).fetchall()
        counters = {row["event_type"]: row["count"] for row in rows}
        return likes, counters.get("play", 0), counters.get("complete", 0)

    def _decorate_node(self, conn: sqlite3.Connection, row: sqlite3.Row, viewer_id: str | None = None) -> dict:
        item = dict(row)
        item["ending"] = bool(item["ending"])
        likes, plays, completions = self._node_metrics(conn, item["id"])
        likes += int(item.pop("base_likes"))
        freshness = 12 / math.sqrt(age_hours(item["created_at"]) + 4)
        completion_rate = completions / max(1, plays)
        item.update(
            likes=likes,
            plays=plays,
            completions=completions,
            hot_score=round(likes * 4 + plays * 1.2 + completions * 3 + completion_rate * 20 + freshness, 3),
            viewer_has_liked=bool(
                viewer_id and conn.execute(
                    "SELECT 1 FROM reactions WHERE node_id = ? AND user_id = ? AND kind = 'like'",
                    (item["id"], viewer_id),
                ).fetchone()
            ),
        )
        return item

    def get_node(self, node_id: str, viewer_id: str | None = None) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
            return self._decorate_node(conn, row, viewer_id) if row else None

    def list_nodes(self, story_id: str, parent_id: str | None, ranking: str, viewer_id: str | None = None) -> list[dict]:
        with self.db.connect() as conn:
            if parent_id is None:
                rows = conn.execute("SELECT * FROM nodes WHERE story_id = ?", (story_id,)).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM nodes WHERE story_id = ? AND parent_id = ?",
                    (story_id, parent_id),
                ).fetchall()
            items = [self._decorate_node(conn, row, viewer_id) for row in rows]
        if ranking == "newest":
            return sorted(items, key=lambda item: item["created_at"], reverse=True)
        if ranking == "canon":
            return sorted(items, key=lambda item: (item["kind"] != "canon", -item["hot_score"]))
        return sorted(items, key=lambda item: item["hot_score"], reverse=True)

    def lineage(self, node_id: str, viewer_id: str | None = None) -> dict | None:
        node = self.get_node(node_id, viewer_id)
        if not node:
            return None
        ancestors: list[dict] = []
        seen = {node_id}
        cursor = node
        while cursor.get("parent_id"):
            parent_id = cursor["parent_id"]
            if parent_id in seen:
                break
            seen.add(parent_id)
            parent = self.get_node(parent_id, viewer_id)
            if not parent:
                break
            ancestors.append(parent)
            cursor = parent
        ancestors.reverse()
        branch_root = self.get_node(node["branch_root_node_id"], viewer_id) if node.get("branch_root_node_id") else None
        return {"node": node, "ancestors": ancestors, "branch_root": branch_root}

    def set_like(self, node_id: str, user_id: str, enabled: bool) -> dict:
        timestamp = now_iso()
        with self.db.connect() as conn:
            if not conn.execute("SELECT 1 FROM nodes WHERE id = ?", (node_id,)).fetchone():
                raise LookupError("node not found")
            if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
                raise ValueError("user does not exist")
            if enabled:
                conn.execute(
                    "INSERT OR IGNORE INTO reactions(user_id, node_id, kind, created_at) VALUES (?, ?, 'like', ?)",
                    (user_id, node_id, timestamp),
                )
            else:
                conn.execute(
                    "DELETE FROM reactions WHERE user_id = ? AND node_id = ? AND kind = 'like'",
                    (user_id, node_id),
                )
            conn.commit()
        result = self.get_node(node_id, user_id)
        assert result is not None
        return result

    def record_event(self, payload: EventIn, user_id: str | None = None) -> dict:
        timestamp = now_iso()
        with self.db.connect() as conn:
            if not conn.execute("SELECT 1 FROM stories WHERE id = ?", (payload.story_id,)).fetchone():
                raise LookupError("story not found")
            if payload.node_id:
                node = conn.execute("SELECT story_id FROM nodes WHERE id = ?", (payload.node_id,)).fetchone()
                if not node or node["story_id"] != payload.story_id:
                    raise ValueError("node does not belong to story")
            cursor = conn.execute(
                """
                INSERT INTO events(user_id, story_id, node_id, event_type, session_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    payload.story_id,
                    payload.node_id,
                    payload.event_type,
                    payload.session_id,
                    timestamp,
                ),
            )
            conn.commit()
            return {"id": cursor.lastrowid, "created_at": timestamp}
