"""SQLite data access. Policy, timestamps, passwords and scoring live in services."""
from __future__ import annotations

import json
import sqlite3

from .database import Database, decode_story
from .event_types import EVENT_TYPES, EventType


def as_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


class AccountRepository:
    def get_user(self, conn: sqlite3.Connection, user_id: str) -> dict | None:
        return as_dict(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())

    def get_account(self, conn: sqlite3.Connection, handle: str) -> dict | None:
        """The account row plus its password hash, looked up by handle."""
        return as_dict(conn.execute(
            "SELECT users.*, auth_accounts.password_hash FROM users JOIN auth_accounts ON auth_accounts.user_id = users.id WHERE users.handle = ?",
            (handle,),
        ).fetchone())

    def get_account_by_email(self, conn: sqlite3.Connection, email: str) -> dict | None:
        """The same row, looked up by the address instead.

        A plain equality match and not a case-insensitive one: the address is folded on the way in
        (see `RegisterIn.normalise_email`), so the fold has already happened by the time it gets
        here, and `users_email_unique` covers the lookup.
        """
        return as_dict(conn.execute(
            "SELECT users.*, auth_accounts.password_hash FROM users JOIN auth_accounts ON auth_accounts.user_id = users.id WHERE users.email = ?",
            (email,),
        ).fetchone())

    def handle_exists(self, conn: sqlite3.Connection, handle: str) -> bool:
        return conn.execute("SELECT 1 FROM users WHERE handle = ?", (handle,)).fetchone() is not None

    def get_user_by_handle(self, conn: sqlite3.Connection, handle: str) -> dict | None:
        """The account row for a handle, without the credential joined on.

        `get_account` is for signing in and carries the password hash with it. Operator tooling - the
        creator-grant commands, the deletion command - addresses an account by handle and has no use
        for the hash, so it reads the row on its own.
        """
        return as_dict(conn.execute("SELECT * FROM users WHERE handle = ?", (handle,)).fetchone())

    def insert_user(self, conn: sqlite3.Connection, user: dict) -> None:
        conn.execute(
            """INSERT INTO users(id, handle, display_name, bio, email, email_verified_at, created_at, updated_at)
               VALUES (:id, :handle, :display_name, :bio, :email, :email_verified_at, :created_at, :updated_at)""",
            # A new account has an address to confirm and nothing confirmed yet. Registering
            # without one is allowed locally, where `email` is None.
            {**user, "email": user.get("email"), "email_verified_at": user.get("email_verified_at")},
        )

    def user_for_email(self, conn: sqlite3.Connection, email: str) -> dict | None:
        return as_dict(conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone())

    def email_exists(self, conn: sqlite3.Connection, email: str) -> bool:
        return conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone() is not None

    def mark_email_verified(self, conn: sqlite3.Connection, user_id: str, timestamp: str) -> None:
        conn.execute("UPDATE users SET email_verified_at = ?, updated_at = ? WHERE id = ?", (timestamp, timestamp, user_id))

    def insert_email_token(
        self, conn: sqlite3.Connection, *, token_hash: str, user_id: str, purpose: str,
        email: str, expires_at: str, created_at: str,
    ) -> None:
        conn.execute(
            """INSERT INTO email_tokens(token_hash, user_id, purpose, email, expires_at, used_at, created_at)
               VALUES (?, ?, ?, ?, ?, NULL, ?)""",
            (token_hash, user_id, purpose, email, expires_at, created_at),
        )

    def email_token(self, conn: sqlite3.Connection, token_hash: str, purpose: str) -> dict | None:
        return as_dict(conn.execute(
            "SELECT * FROM email_tokens WHERE token_hash = ? AND purpose = ?", (token_hash, purpose)
        ).fetchone())

    def pending_email_token(self, conn: sqlite3.Connection, email: str, purpose: str, timestamp: str) -> dict | None:
        return as_dict(conn.execute(
            """SELECT * FROM email_tokens
               WHERE email = ? AND purpose = ? AND used_at IS NULL AND expires_at > ?""",
            (email, purpose, timestamp),
        ).fetchone())

    def consume_email_token(self, conn: sqlite3.Connection, token_hash: str, timestamp: str) -> None:
        conn.execute("UPDATE email_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL", (timestamp, token_hash))

    def consume_pending_tokens(self, conn: sqlite3.Connection, email: str, purpose: str, timestamp: str) -> None:
        """Retire every outstanding link for an address, so a resend leaves exactly one working."""
        conn.execute(
            "UPDATE email_tokens SET used_at = ? WHERE email = ? AND purpose = ? AND used_at IS NULL",
            (timestamp, email, purpose),
        )

    def insert_account(self, conn: sqlite3.Connection, user_id: str, password_hash: str, timestamp: str) -> None:
        conn.execute("INSERT INTO auth_accounts(user_id, password_hash, created_at) VALUES (?, ?, ?)", (user_id, password_hash, timestamp))

    def update_password(self, conn: sqlite3.Connection, user_id: str, password_hash: str) -> None:
        conn.execute("UPDATE auth_accounts SET password_hash = ? WHERE user_id = ?", (password_hash, user_id))

    def revoke_sessions(self, conn: sqlite3.Connection, user_id: str) -> None:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))

    def insert_session(self, conn: sqlite3.Connection, user_id: str, token_hash: str, expires_at: str, timestamp: str) -> None:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (timestamp,))
        conn.execute("INSERT INTO sessions(token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)", (token_hash, user_id, expires_at, timestamp))

    def user_for_session(self, conn: sqlite3.Connection, token_hash: str, timestamp: str) -> dict | None:
        return as_dict(conn.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (token_hash, timestamp),
        ).fetchone())

    def delete_session(self, conn: sqlite3.Connection, token_hash: str) -> None:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


class CreatorRepository:
    """Grants, and nothing about whether someone may use one - that is CreatorService's call."""

    def active_grant(self, conn: sqlite3.Connection, user_id: str) -> dict | None:
        return as_dict(conn.execute(
            "SELECT * FROM creator_grants WHERE user_id = ? AND revoked_at IS NULL",
            (user_id,),
        ).fetchone())

    def has_active_grant(self, conn: sqlite3.Connection, user_id: str) -> bool:
        return conn.execute(
            "SELECT 1 FROM creator_grants WHERE user_id = ? AND revoked_at IS NULL",
            (user_id,),
        ).fetchone() is not None

    def insert_grant(self, conn: sqlite3.Connection, grant: dict) -> None:
        conn.execute(
            """INSERT INTO creator_grants(id, user_id, granted_at, granted_by, revoked_at, note)
               VALUES (:id, :user_id, :granted_at, :granted_by, NULL, :note)""",
            grant,
        )

    def revoke_active_grant(self, conn: sqlite3.Connection, user_id: str, timestamp: str) -> int:
        cursor = conn.execute(
            "UPDATE creator_grants SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            (timestamp, user_id),
        )
        return cursor.rowcount

    def list_grants(self, conn: sqlite3.Connection, user_id: str) -> list[dict]:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM creator_grants WHERE user_id = ? ORDER BY granted_at DESC, id",
            (user_id,),
        )]


class StoryRepository:
    def get_story(self, conn: sqlite3.Connection, story_id: str) -> dict | None:
        row = conn.execute("SELECT * FROM stories WHERE id = ?", (story_id,)).fetchone()
        return decode_story(row) if row else None

    def list_public_stories(self, conn: sqlite3.Connection) -> list[dict]:
        """What a stranger may discover.

        `status` and `moderation_state` are part of the filter and not only `visibility`: a draft
        Story is not public just because its visibility column says public, and a hidden or redacted
        one keeps its graph identity without being offered to anyone. See
        docs/creator-system-v0.11.md section 5.
        """
        return [decode_story(row) for row in conn.execute(
            """SELECT * FROM stories
               WHERE visibility = 'public' AND status = 'published' AND moderation_state = 'active'
               ORDER BY updated_at DESC, id"""
        )]

    def list_owned_stories(self, conn: sqlite3.Connection, owner_id: str) -> list[dict]:
        """Every Story this account owns, whatever state it is in. This is the Studio list."""
        return [decode_story(row) for row in conn.execute(
            "SELECT * FROM stories WHERE owner_id = ? ORDER BY updated_at DESC, id",
            (owner_id,),
        )]

    def has_stories(self, conn: sqlite3.Connection) -> bool:
        return conn.execute("SELECT 1 FROM stories LIMIT 1").fetchone() is not None

    def insert_story(self, conn: sqlite3.Connection, story: dict) -> None:
        """Write one complete Story row.

        One method rather than `insert_original_story` / `insert_variant_story`: the two differ only
        in values the service computes from the request, and a second INSERT here would be a second
        place for a new lifecycle column to be forgotten.
        """
        values = {**story, "tags_json": json.dumps(story["tags"], ensure_ascii=False)}
        conn.execute(
            """INSERT INTO stories(id, owner_id, title, subtitle, description, tags_json, visibility,
                   status, branch_policy, derivation_policy, moderation_state, derivation_kind,
                   forked_from_story_id, forked_from_node_id, origin_story_id, derivation_depth,
                   created_at, updated_at)
               VALUES (:id, :owner_id, :title, :subtitle, :description, :tags_json, :visibility,
                   :status, :branch_policy, :derivation_policy, :moderation_state, :derivation_kind,
                   :forked_from_story_id, :forked_from_node_id, :origin_story_id, :derivation_depth,
                   :created_at, :updated_at)""",
            values,
        )

    def update_story_metadata(self, conn: sqlite3.Connection, story_id: str, fields: dict, timestamp: str) -> None:
        """Patch the editable metadata, and only that.

        The column names come from `StoryPatchIn`, which declares no lifecycle or derivation field,
        so this cannot be handed one by accident. An empty `fields` is refused before it gets here.
        `tags` is the one field whose column has a different name, because tags are stored as JSON
        like they are on insert - the mapping belongs with the columns, not with the caller.
        """
        values = dict(fields)
        if "tags" in values:
            values["tags_json"] = json.dumps(values.pop("tags"), ensure_ascii=False)
        assignments = ", ".join(f"{column} = :{column}" for column in values)
        conn.execute(
            f"UPDATE stories SET {assignments}, updated_at = :updated_at WHERE id = :story_id",
            {**values, "updated_at": timestamp, "story_id": story_id},
        )

    def update_story_status(self, conn: sqlite3.Connection, story_id: str, status: str, timestamp: str) -> None:
        conn.execute(
            "UPDATE stories SET status = ?, updated_at = ? WHERE id = ?",
            (status, timestamp, story_id),
        )

    def update_branch_policy(self, conn: sqlite3.Connection, story_id: str, policy: str, timestamp: str) -> None:
        conn.execute(
            "UPDATE stories SET branch_policy = ?, updated_at = ? WHERE id = ?",
            (policy, timestamp, story_id),
        )

    def update_derivation_policy(self, conn: sqlite3.Connection, story_id: str, policy: str, timestamp: str) -> None:
        conn.execute(
            "UPDATE stories SET derivation_policy = ?, updated_at = ? WHERE id = ?",
            (policy, timestamp, story_id),
        )

    def derivation_ancestors(self, conn: sqlite3.Connection, story_id: str) -> list[dict]:
        """This Story and every Story it was forked from, newest first.

        `UNION` rather than `UNION ALL` for the same reason node ancestry uses it: a corrupt legacy
        cycle terminates instead of hanging, and CreatorService walks the result itself, where the
        repeat is what tells it the chain is broken.
        """
        rows = conn.execute(
            """WITH RECURSIVE chain AS (
                   SELECT * FROM stories WHERE id = ?
                   UNION
                   SELECT stories.* FROM stories JOIN chain ON stories.id = chain.forked_from_story_id
               ) SELECT * FROM chain""",
            (story_id,),
        ).fetchall()
        return [decode_story(row) for row in rows]

    def list_variants(self, conn: sqlite3.Connection, story_id: str) -> list[dict]:
        return [decode_story(row) for row in conn.execute(
            "SELECT * FROM stories WHERE forked_from_story_id = ? ORDER BY created_at, id",
            (story_id,),
        )]

    def get_raw_node(self, conn: sqlite3.Connection, node_id: str) -> dict | None:
        return as_dict(conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone())

    def ancestors(self, conn: sqlite3.Connection, node_id: str) -> list[dict]:
        # UNION (not UNION ALL) also terminates safely for a corrupt legacy cycle.
        rows = conn.execute(
            """WITH RECURSIVE ancestry AS (
                   SELECT * FROM nodes WHERE id = ?
                   UNION
                   SELECT nodes.* FROM nodes JOIN ancestry ON nodes.id = ancestry.parent_id
               ) SELECT * FROM ancestry""",
            (node_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_node_rows(self, conn: sqlite3.Connection, story_id: str, parent_id: str | None) -> list[dict]:
        if parent_id is None:
            rows = conn.execute("SELECT * FROM nodes WHERE story_id = ? ORDER BY id", (story_id,))
        else:
            rows = conn.execute("SELECT * FROM nodes WHERE story_id = ? AND parent_id = ? ORDER BY id", (story_id, parent_id))
        return [dict(row) for row in rows]

    def public_author_summaries(self, conn: sqlite3.Connection, author_ids: list[str]) -> list[dict]:
        if not author_ids:
            return []
        return [dict(row) for row in conn.execute(
            "SELECT id, handle, display_name, bio FROM users WHERE id IN (SELECT value FROM json_each(?)) ORDER BY handle, id",
            (json.dumps(sorted(set(author_ids))),),
        )]

    def visibility_rows(self, conn: sqlite3.Connection, story_ids: list[str]) -> list[dict]:
        if not story_ids:
            return []
        # JSON parameters avoid SQLite's variable limit for larger story maps/catalogs.
        # `moderation_state` is selected because a hidden or redacted node is not visible to a
        # reader, and the counter that decides that must not have to fetch the row again.
        return [dict(row) for row in conn.execute(
            "SELECT id, story_id, parent_id, author_id, kind, moderation_state FROM nodes WHERE story_id IN (SELECT value FROM json_each(?))",
            (json.dumps(story_ids),),
        )]

    def story_play_counts(self, conn: sqlite3.Connection, story_ids: list[str]) -> list[dict]:
        return [dict(row) for row in conn.execute(
            """SELECT story_id, node_id, COUNT(*) AS plays FROM events
               WHERE event_type = 'play' AND story_id IN (SELECT value FROM json_each(?))
               GROUP BY story_id, node_id""",
            (json.dumps(story_ids),),
        )]

    def metrics(self, conn: sqlite3.Connection, node_ids: list[str], viewer_id: str | None) -> dict[str, dict]:
        if not node_ids:
            return {}
        rows = conn.execute(
            """WITH selected AS (SELECT value AS id FROM json_each(?)),
               likes AS (
                   SELECT node_id, COUNT(*) AS likes, MAX(CASE WHEN user_id = ? THEN 1 ELSE 0 END) AS viewer_has_liked
                   FROM reactions WHERE kind = 'like' AND node_id IN (SELECT id FROM selected) GROUP BY node_id
               ), counts AS (
                   SELECT node_id,
                          SUM(CASE WHEN event_type = 'play' THEN 1 ELSE 0 END) AS plays,
                          SUM(CASE WHEN event_type = 'complete' THEN 1 ELSE 0 END) AS completions
                   FROM events WHERE node_id IN (SELECT id FROM selected) GROUP BY node_id
               )
               SELECT selected.id, COALESCE(likes.likes, 0) AS likes,
                      COALESCE(likes.viewer_has_liked, 0) AS viewer_has_liked,
                      COALESCE(counts.plays, 0) AS plays, COALESCE(counts.completions, 0) AS completions
               FROM selected LEFT JOIN likes ON likes.node_id = selected.id LEFT JOIN counts ON counts.node_id = selected.id""",
            (json.dumps(node_ids), viewer_id),
        )
        return {row["id"]: dict(row) for row in rows}

    def insert_node(self, conn: sqlite3.Connection, node: dict, timestamp: str) -> None:
        conn.execute(
            """INSERT INTO nodes(id, story_id, parent_id, title, choice_label, body, author_id, kind, ending,
                   branched_from_node_id, branch_root_node_id, branch_depth, derivation_permission, created_at)
               VALUES (:id, :story_id, :parent_id, :title, :choice_label, :body, :author_id, :kind, :ending,
                   :branched_from_node_id, :branch_root_node_id, :branch_depth, :derivation_permission, :created_at)""",
            node,
        )
        if node["parent_id"] is None:
            conn.execute("UPDATE stories SET root_node_id = ?, updated_at = ? WHERE id = ?", (node["id"], timestamp, node["story_id"]))
        else:
            conn.execute("UPDATE stories SET updated_at = ? WHERE id = ?", (timestamp, node["story_id"]))

    def get_publish_request(self, conn: sqlite3.Connection, actor_id: str, key: str) -> dict | None:
        return as_dict(conn.execute("SELECT * FROM publish_requests WHERE actor_id = ? AND key = ?", (actor_id, key)).fetchone())

    def insert_publish_request(self, conn: sqlite3.Connection, actor_id: str, key: str, payload_hash: str, node_id: str) -> None:
        conn.execute("INSERT INTO publish_requests(actor_id, key, payload_hash, node_id) VALUES (?, ?, ?, ?)", (actor_id, key, payload_hash, node_id))


class InteractionRepository:
    def set_like(self, conn: sqlite3.Connection, node_id: str, actor_id: str, enabled: bool, timestamp: str) -> None:
        if enabled:
            conn.execute("INSERT OR IGNORE INTO reactions(user_id, node_id, kind, created_at) VALUES (?, ?, 'like', ?)", (actor_id, node_id, timestamp))
        else:
            conn.execute("DELETE FROM reactions WHERE user_id = ? AND node_id = ? AND kind = 'like'", (actor_id, node_id))

    def insert_event(
        self,
        conn: sqlite3.Connection,
        story_id: str,
        node_id: str | None,
        actor_id: str | None,
        event_type: EventType,
        session_id: str | None,
        timestamp: str,
        event_id: str | None = None,
    ) -> dict:
        # The database no longer checks this: migration 4 dropped `CHECK (event_type IN (...))`,
        # which SQLite cannot extend without a table rebuild. This is the only INSERT into
        # events, so it is where the vocabulary is enforced - a typo raises in the run that made
        # it instead of being stored and then silently absent from every aggregate that reads it.
        if event_type not in EVENT_TYPES:
            raise ValueError(f"unknown event_type {event_type!r}; declare it in app/event_types.py")
        # OR IGNORE, not a lookup first: `events_event_id_unique` is a partial unique index, so
        # the database refuses the replay and this stays one statement instead of a check-then-act
        # race between two workers handling the same retry. A NULL event_id never collides - the
        # index does not cover those rows - so an event without a client key is still stored every
        # time it arrives.
        cursor = conn.execute(
            "INSERT OR IGNORE INTO events(user_id, story_id, node_id, event_type, session_id, event_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (actor_id, story_id, node_id, event_type, session_id, event_id, timestamp),
        )
        if cursor.rowcount:
            return {"id": cursor.lastrowid, "created_at": timestamp, "deduplicated": False}
        # Nothing was written: the client sent an event_id that is already stored. Report the row
        # that won rather than a second, invented one - lastrowid here would be whatever the
        # connection inserted last, which is a different event entirely.
        stored = conn.execute("SELECT id, created_at FROM events WHERE event_id = ?", (event_id,)).fetchone()
        return {
            "id": stored["id"] if stored else None,
            "created_at": stored["created_at"] if stored else timestamp,
            "deduplicated": True,
        }


class Repository:
    """One database with small repositories, sharing a service-owned transaction."""

    def __init__(self, db: Database):
        self.db = db
        self.accounts = AccountRepository()
        self.creators = CreatorRepository()
        self.stories = StoryRepository()
        self.interactions = InteractionRepository()
