"""Story rules shared by live publishing and data migrations."""
from __future__ import annotations

import math
from datetime import datetime, timezone


def provenance(node_id: str, kind: str, parent: dict | None) -> dict:
    if kind == "canon":
        return {"branched_from_node_id": None, "branch_root_node_id": None, "branch_depth": 0}
    if parent is None:
        raise ValueError("community/personal nodes require a parent")
    return {
        "branched_from_node_id": parent["id"],
        "branch_root_node_id": node_id,
        "branch_depth": int(parent["branch_depth"]) + 1,
    }


def hot_score(likes: int, plays: int, completions: int, created_at: str, now: datetime | None = None) -> float:
    current = now or datetime.now(timezone.utc)
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        age = max(0.0, (current - created).total_seconds() / 3600)
    except ValueError:
        age = 0.0
    freshness = 12 / math.sqrt(age + 4)
    return round(likes * 4 + plays * 1.2 + completions * 3 + completions / max(1, plays) * 20 + freshness, 3)


def created_timestamp(created_at: str) -> float:
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return created.timestamp()
    except (ValueError, OverflowError, OSError):
        return 0.0


def normalize_graph(nodes: list[dict], stories: list[dict]) -> list[dict]:
    """Validate parent links before deriving metadata without changing content or IDs."""
    by_id = {node["id"]: dict(node) for node in nodes}
    by_story = {story["id"]: story for story in stories}
    roots: dict[str, list[str]] = {story_id: [] for story_id in by_story}
    for node in by_id.values():
        if node["story_id"] not in by_story:
            raise ValueError(f"node {node['id']} has no story")
        parent_id = node["parent_id"]
        if parent_id is None:
            roots[node["story_id"]].append(node["id"])
        else:
            parent = by_id.get(parent_id)
            if not parent or parent["story_id"] != node["story_id"]:
                raise ValueError(f"node {node['id']} has an invalid parent")
    for story_id, story in by_story.items():
        expected = [story["root_node_id"]] if story["root_node_id"] else []
        if roots[story_id] != expected:
            raise ValueError(f"story {story_id} has an invalid root")

    resolved: set[str] = set()
    for start in by_id:
        chain: list[str] = []
        visiting: set[str] = set()
        cursor: str | None = start
        while cursor is not None and cursor not in resolved:
            if cursor in visiting:
                raise ValueError(f"cycle at node {cursor}")
            visiting.add(cursor)
            chain.append(cursor)
            cursor = by_id[cursor]["parent_id"]
        for node_id in reversed(chain):
            node = by_id[node_id]
            parent = by_id.get(node["parent_id"])
            node.update(provenance(node_id, node["kind"], parent))
            resolved.add(node_id)
    return list(by_id.values())
