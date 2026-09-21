from __future__ import annotations

from ..clock import now_iso
from ..errors import InvalidOperation
from ..repository import Repository
from ..schemas import EventIn
from .stories import StoryService


class InteractionService:
    def __init__(self, repository: Repository, stories: StoryService):
        self.repository = repository
        self.stories = stories

    def set_like(self, node_id: str, actor_id: str, enabled: bool) -> dict:
        with self.repository.db.transaction() as conn:
            node, _ = self.stories.require_node(conn, node_id, actor_id)
            self.repository.interactions.set_like(conn, node_id, actor_id, enabled, now_iso())
            return self.stories.decorate_nodes(conn, [node], actor_id)[0]

    def record_event(self, payload: EventIn, actor_id: str | None) -> dict:
        with self.repository.db.transaction() as conn:
            self.stories.require_story(conn, payload.story_id, actor_id)
            if payload.node_id is not None:
                node, _ = self.stories.require_node(conn, payload.node_id, actor_id)
                if node["story_id"] != payload.story_id:
                    raise InvalidOperation("node does not belong to story")
            return self.repository.interactions.insert_event(
                conn, payload.story_id, payload.node_id, actor_id, payload.event_type, payload.session_id, now_iso(),
                payload.event_id,
            )
