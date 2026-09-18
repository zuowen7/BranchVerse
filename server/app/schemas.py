from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

RouteKind = Literal["canon", "community", "personal"]
Visibility = Literal["public", "unlisted", "private"]
EventType = Literal["play", "complete", "branch_open"]
RankingMode = Literal["hot", "newest", "canon"]


class UserUpsert(BaseModel):
    handle: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    display_name: str = Field(min_length=1, max_length=64)
    bio: str = Field(default="", max_length=280)

class UserOut(UserUpsert):
    id: str
    created_at: str
    updated_at: str


class BotCheckIn(BaseModel):
    """Whatever the configured widget produced.

    One nested object rather than provider fields spread across the registration payload: the
    router never learns which provider is in play, and adding a third one does not enlarge the
    register contract.
    """

    # Turnstile
    token: str | None = Field(default=None, max_length=4096)
    # GeeTest v4
    lot_number: str | None = Field(default=None, max_length=256)
    captcha_output: str | None = Field(default=None, max_length=4096)
    pass_token: str | None = Field(default=None, max_length=4096)
    gen_time: str | None = Field(default=None, max_length=64)


class RegisterIn(UserUpsert):
    password: str = Field(min_length=8, max_length=128)
    # Absent for local development and CI, where the provider is "off" and nothing is asked.
    bot_check: BotCheckIn | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def trim_display_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class LoginIn(BaseModel):
    handle: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class StoryCreate(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str = Field(min_length=1, max_length=120)
    subtitle: str = Field(default="", max_length=180)
    description: str = Field(default="", max_length=1200)
    tags: list[str] = Field(default_factory=list, max_length=12)
    visibility: Visibility = "public"


class StoryOut(BaseModel):
    id: str
    owner_id: str
    title: str
    subtitle: str
    description: str
    tags: list[str]
    root_node_id: str | None
    visibility: Visibility
    created_at: str
    updated_at: str
    node_count: int = 0
    community_count: int = 0
    plays: int = 0


class NodeCreate(BaseModel):
    id: str | None = Field(default=None, max_length=100)
    parent_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=120)
    choice_label: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=12000)
    kind: RouteKind = "community"
    ending: bool = False


class NodeOut(BaseModel):
    id: str
    story_id: str
    parent_id: str | None
    title: str
    choice_label: str
    body: str
    author_id: str
    kind: RouteKind
    ending: bool
    branched_from_node_id: str | None
    branch_root_node_id: str | None
    branch_depth: int
    created_at: str
    likes: int = 0
    plays: int = 0
    completions: int = 0
    hot_score: float = 0.0
    viewer_has_liked: bool = False


class EventIn(BaseModel):
    story_id: str = Field(min_length=1, max_length=64)
    node_id: str | None = Field(default=None, max_length=100)
    event_type: EventType
    session_id: str | None = Field(default=None, max_length=120)


class LineageOut(BaseModel):
    node: NodeOut
    ancestors: list[NodeOut]
    branch_root: NodeOut | None
