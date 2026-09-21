"""Slice 0 audit: the questions docs/reader-experience-v0.12.md §24 asks before Map/Lineage work.

Run against a real database, not an empty one:

    cd server && python scripts/audit_narrative_shape.py            # server/data/branchverse.db
    cd server && python scripts/audit_narrative_shape.py --db path  # any other database

The answers decide the next slice. In particular, "canon ambiguity" and "is the topology still a
rooted tree" are not assumptions this project is allowed to guess at - see AGENTS.md §4.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "branchverse.db"


def audit(connection: sqlite3.Connection) -> dict:
    stories = connection.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
    nodes = connection.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]

    # One Canon node with several Canon children is the case Immersive playback cannot resolve on
    # its own: there is no single "next" to play, so the reader has to be asked or a rule invented.
    canon_forks = connection.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT parent_id FROM nodes
            WHERE kind = 'canon' AND parent_id IS NOT NULL
            GROUP BY parent_id HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]

    # A rooted tree has one parent per node, and the schema enforces it. What it cannot express is
    # a node with two parents, so the honest check is the schema itself plus a self-parent guard
    # for a cycle that a hand-edited database could contain.
    self_parented = connection.execute(
        "SELECT COUNT(*) FROM nodes WHERE parent_id IS NOT NULL AND parent_id = id"
    ).fetchone()[0]

    orphaned = connection.execute(
        """
        SELECT COUNT(*) FROM nodes n
        WHERE n.parent_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM nodes p WHERE p.id = n.parent_id)
        """
    ).fetchone()[0]

    story_columns = {row[1] for row in connection.execute("PRAGMA table_info(stories)")}
    node_columns = {row[1] for row in connection.execute("PRAGMA table_info(nodes)")}
    max_branch_depth = (
        connection.execute("SELECT COALESCE(MAX(branch_depth), 0) FROM nodes").fetchone()[0]
        if "branch_depth" in node_columns
        else 0
    )

    largest_story = connection.execute(
        "SELECT story_id, COUNT(*) AS n FROM nodes GROUP BY story_id ORDER BY n DESC, story_id LIMIT 1"
    ).fetchone()

    return {
        "stories": stories,
        "nodes": nodes,
        "canon_forks": canon_forks,
        "self_parented_nodes": self_parented,
        "orphaned_nodes": orphaned,
        "max_branch_depth": max_branch_depth,
        "largest_story": {"id": largest_story[0], "nodes": largest_story[1]} if largest_story else None,
        "variant_schema_present": {"derivation_kind", "forked_from_story_id"} <= story_columns,
        "node_governance_present": {"moderation_state", "derivation_permission"} <= node_columns,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()

    if not args.db.exists():
        print(f"no database at {args.db} - start the server once, or pass --db")
        return 1

    connection = sqlite3.connect(args.db)
    connection.row_factory = sqlite3.Row
    try:
        print(json.dumps(audit(connection), ensure_ascii=False, indent=2))
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
