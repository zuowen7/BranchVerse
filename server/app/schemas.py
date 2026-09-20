from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.event_types import ClientEventType

RouteKind = Literal["canon", "community", "personal"]
Visibility = Literal["public", "unlisted", "private"]
RankingMode = Literal["hot", "newest", "canon"]
# The account's own state, as opposed to what it may do. `guest` is what a request with no session
# is, and no route returns it as an account - the account routes answer 401 instead.
AccountState = Literal["guest", "verification-pending", "active"]

# A handle is a login credential and a label people read as `@handle`, so it is a whitelist rather
# than a blacklist. Each entry earns its place:
#
#   Latin, digits          every account that already exists, and everything a Latin keyboard types
#   CJK ideographs         so a reader of this product can register as 槐序 rather than being forced
#                          to transliterate. This is a Chinese-language product; requiring a Latin
#                          handle was a defect, not a decision
#   `_ . -`                the three symbols the original rule allowed
#
# What is left out, and why it is left out rather than merely unlisted:
#
#   Cyrillic, Greek, Latin extended   `@lеo` with a Cyrillic е is a different account that renders
#                                     identically to `@leo`, which puts impersonation a copy and
#                                     paste away. Nothing is lost by leaving them out: they are not
#                                     what this audience types
#   Roman numerals, fullwidth Latin   `ⅼeo` and `ｌｅｏ` are two more ways to draw `leo`
#   bidi and zero-width characters    An invisible U+202E reorders what follows it, so a handle
#                                     containing one renders as text it is not
#
# The ranges are written out rather than left to `\w`, which in Python matches *every* Unicode
# letter and digit - the first version of this used it and accepted Cyrillic, Greek and fullwidth
# Latin, which is precisely the set the rule exists to refuse. The tests named those cases.
_ALLOWED_RANGES = (
    (0x0030, 0x0039),  # 0-9
    (0x0041, 0x005A),  # A-Z
    (0x0061, 0x007A),  # a-z
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0x3400, 0x4DBF),  # CJK Extension A
    (0xF900, 0xFAFF),  # CJK Compatibility Ideographs
)
_ALLOWED_SYMBOLS = "_.-"


def _is_allowed(character: str) -> bool:
    if character in _ALLOWED_SYMBOLS:
        return True
    point = ord(character)
    return any(low <= point <= high for low, high in _ALLOWED_RANGES)


def normalise_handle(value: str) -> str:
    """Trim a handle, and refuse one containing a character that could be used to mislead."""
    if not isinstance(value, str):
        return value
    handle = value.strip()
    for character in handle:
        if not _is_allowed(character):
            raise ValueError(
                f"Handle 不能包含字符 {character!r}。"
                "只接受中文、英文字母、数字，以及 _ . - "
                "（西里尔字母、希腊字母、罗马数字、全角字母等与英文字母外观相同，"
                "可以用于冒充他人，因此不接受）"
            )
    return handle


class UserUpsert(BaseModel):
    handle: str = Field(min_length=2, max_length=32)
    display_name: str = Field(min_length=1, max_length=64)
    bio: str = Field(default="", max_length=280)

    _check_handle = field_validator("handle")(normalise_handle)

class UserOut(UserUpsert):
    id: str
    # None for accounts that predate email registration, and for local development where the
    # address is optional. The frontend branches on `email_verified` rather than on a timestamp
    # it would have to parse, and never has to know what "confirmed" is stored as.
    email: str | None = None
    email_verified: bool = False
    # Which state the account is in, and what that state permits. Both are the server's answer and
    # not a client's inference - see app/services/capabilities.py for why that distinction is the
    # point rather than a convenience. Required, so a route that forgot to fill them fails here
    # instead of shipping a response the frontend has to guess about.
    account_state: AccountState
    capabilities: dict[str, bool]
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
    """Registration, where the display name may be left out.

    A handle already *is* the name: it signs you in and it is what people read as `@handle`.
    Asking for a second name that almost always repeats the first is one field too many, so
    omitting it means "use the handle".

    Supplying it *blank* is still refused, which is a different thing and was already a deliberate
    rule here: substituting the handle for a name somebody typed and then emptied would let them
    believe a name had been stored. Omitted and emptied are different intentions, so they get
    different answers.
    """

    display_name: str | None = Field(default=None, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    # Optional here, required by the route when the deployment asks for a confirmed address.
    # Validating that in the schema would mean the request model had to know the deployment.
    email: str | None = Field(default=None, max_length=254)
    # Absent for local development and CI, where the provider is "off" and nothing is asked.
    bot_check: BotCheckIn | None = None
    # A field no person can see or fill. See the route for why it is named what it is named.
    company_website: str | None = Field(default=None, max_length=200)

    @field_validator("display_name", mode="before")
    @classmethod
    def trim_display_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def default_display_name_to_handle(self):
        """Omitted means "use the handle". Emptied does not.

        A model validator rather than a field validator because Pydantic does not run field
        validators for a field left at its default - so the omitted case, which is the whole point,
        would never reach one. `model_fields_set` is what distinguishes omitted from emptied.
        """
        if "display_name" not in self.model_fields_set:
            self.display_name = self.handle
        elif not self.display_name:
            # Present but empty. Substituting the handle here would let someone believe the name
            # they typed had been stored.
            raise ValueError("显示名称不能为空；不想单独起名就留空这一栏，会直接使用 Handle")
        return self

    @field_validator("email", mode="before")
    @classmethod
    def normalise_email(cls, value):
        """Trim, and fold case so one address cannot become two accounts.

        Case folding the whole address is not strictly correct - the local part is technically
        case sensitive - but every provider that matters treats it as insensitive, and accepting
        `Ann@example.com` and `ann@example.com` as different accounts is the worse failure: the
        uniqueness the schema enforces would not be the uniqueness a person perceives.
        """
        return value.strip().lower() or None if isinstance(value, str) else value


class VerifyTokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=256)


class RequestVerifyTokenIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class LoginIn(BaseModel):
    """Signing in, with whichever credential the reader remembers.

    An account has two names: the handle, which signs people in and renders as `@handle`, and the
    address, which is where a password reset would go. Asking for one of them specifically is a
    question a returning reader has to answer before they can answer the one that matters, and
    they will guess wrong. So the field takes either, and the server works out which it was given.

    `handle` is still accepted, and only for the rest of the changeover: the frontend and this API
    ship in one process, so the only client still sending it is a tab that loaded before the
    deploy. Remove it once that is no longer possible - see docs/account-flow-v0.10.md.
    """

    identifier: str = Field(min_length=2, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="before")
    @classmethod
    def accept_the_previous_field_name(cls, values):
        if isinstance(values, dict) and "identifier" not in values and "handle" in values:
            return {**values, "identifier": values["handle"]}
        return values

    @field_validator("identifier", mode="before")
    @classmethod
    def normalise_identifier(cls, value):
        """Trim it, fold an address the way registration folds it, and hold a handle to the same
        shape registration does.

        Which rule applies is decided by the "@" and by nothing else: an address is the only
        identifier that may contain one, because a handle may not. That is a statement about
        *shape*, and it is not how the lookup decides where to look - see AuthService.login.
        """
        if not isinstance(value, str):
            return value
        identifier = value.strip()
        if "@" in identifier:
            # Registration stores the address folded, so signing in has to fold it too or the
            # account a reader just created would be unreachable from the keyboard they typed it
            # on. 254 is the length an address may have; a handle's shorter bound would lock out
            # anyone whose address is longer than it.
            return identifier.lower()
        handle = normalise_handle(identifier)
        # The same bounds the register schema enforces on a handle. A shape login accepts but
        # registration refuses would be two different ideas of what an account name is.
        if not 2 <= len(handle) <= 32:
            raise ValueError("用户名长度必须是 2 到 32 个字符")
        return handle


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
    """`id` and `parent_id` share one shape, and it is checked.

    Neither had a character-set rule while `StoryCreate.id` did, which is the kind of gap that
    only shows up later: these values end up in the API path, in a frontend route and in a
    localStorage key, so a slash, a space or a `..` in one is a problem in several places at once.
    The pattern accepts what exists today - the seeded slugs (`station`, `ask-stay`) and the ids
    the server generates (`node-` plus twelve hex characters) - and rejects anything that would
    have to be escaped somewhere.
    """

    id: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    parent_id: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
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
    # ClientEventType, not EventType: the full vocabulary includes facts only the server may
    # establish, and `branch_publish` feeds hot_score. Widening this field would let a caller
    # report its own publication.
    event_type: ClientEventType
    session_id: str | None = Field(default=None, max_length=120)


class LineageOut(BaseModel):
    node: NodeOut
    ancestors: list[NodeOut]
    branch_root: NodeOut | None
