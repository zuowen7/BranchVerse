"""The event vocabulary, and the line between what a client may report and what only the server may.

Two lists rather than one, because they are not the same kind of thing:

  CLIENT_EVENT_TYPES   what a reader's browser is allowed to say happened. This is the wire
                       contract for `POST /api/v1/events`: `EventIn.event_type` is exactly this
                       Literal, so an unknown value is a 422 at the edge and never reaches SQL.
  SERVER_EVENT_TYPES   facts the server establishes itself. `branch_publish` records that a
                       publication succeeded, and publication facts feed `hot_score` - a client
                       that could report one could rank its own story.

That split is the security mechanism, not a description of it, which is why it is two names and
not a comment on one list. `test_clients_cannot_report_publication_or_cross_story_events` and
`test_a_client_cannot_report_any_server_only_event_type` are what stop the two from being merged
back together by someone tidying up.

Nothing below is restated. Both tuples come out of the two Literals via `get_args`, so a new
event type is one entry in one place and the Pydantic field, the repository guard and any query
that needs "every type" all move together.

Until migration 4 the database kept its own fourth copy as `CHECK (event_type IN (...))`. That
copy is gone, for two reasons that compound:

  * SQLite cannot alter a CHECK. Every new type meant a twelve-step table rebuild, and v0.11
    Phase 5 plus v0.12 together add roughly twenty. A milestone that forgot its rebuild failed
    in production rather than in review.
  * The failure was not a lost metric. `create_node` writes its `branch_publish` event inside
    the publish transaction, and `test_publish_event_failure_rolls_back_node_and_retry_key`
    proves a refused events insert takes the node with it. So a stale CHECK turned "someone
    added an event type" into "nobody can publish".

Enforcement moved to `InteractionsRepository.insert_event`, the only INSERT into this table.
That is strictly better than the CHECK for catching a typo: it raises in the run that made it,
named, instead of surfacing as an IntegrityError in production or - worse - being stored and
silently absent from every aggregate that reads it.
"""

from __future__ import annotations

from typing import Literal, get_args

# What a reader's browser may report. Adding a client event type means adding it here and
# nowhere else; EventIn picks this up by name.
#
# Each entry has one meaning, and the meaning does not change when the UI around it does
# (v0.11 §16.6). `node_id` always names the node the event is *about*, which for `choice_select`
# is the node chosen - the node it was chosen from is that node's `parent_id`, so no
# `from_node_id` column is needed and the narrative graph stays the only source of that fact.
#
#   play            the reader was shown a node's body
#   complete        the reader reached an ending
#   branch_open     the reader opened the continuation editor. Not the button appearing on the
#                   page, and not a mouse passing over it
#   choice_select   the reader clicked an existing choice
#   story_open      the reader entered the story. The reading funnel starts here; this is not
#                   "a story card was rendered in the library", which v0.11 does not record
#   draft_started   the reader first typed body text into the continuation editor, once per draft
#                   - not on every keystroke
#   route_backtrack the reader deliberately returned to an earlier node or re-explored a route
#
# The last three arrive with v0.11 Phase 5. They are client-observed behaviour like the four above
# them, so they belong on this side of the line and nowhere else: the database holds no copy of
# the vocabulary to migrate (see the module docstring), and `EventIn` widens by itself because it
# names this Literal rather than repeating it.
ClientEventType = Literal[
    "play",
    "complete",
    "branch_open",
    "choice_select",
    "story_open",
    "draft_started",
    "route_backtrack",
]

# What only the server may write. Each one also gets a named constant below, so call sites stop
# passing bare strings that nothing checks.
ServerEventType = Literal["branch_publish"]

# Everything the events table may hold.
EventType = ClientEventType | ServerEventType

BRANCH_PUBLISH: ServerEventType = "branch_publish"

CLIENT_EVENT_TYPES: tuple[str, ...] = get_args(ClientEventType)
SERVER_EVENT_TYPES: tuple[str, ...] = get_args(ServerEventType)
EVENT_TYPES: tuple[str, ...] = CLIENT_EVENT_TYPES + SERVER_EVENT_TYPES
