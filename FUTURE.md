# Future Ideas

This file is intentionally a **parking lot**, not an implementation plan.

Current near-term plans live in `docs/account-flow-v0.10.md`, `docs/text-platform-v0.11.md`,
`docs/creator-system-v0.11.md` and `docs/reader-experience-v0.12.md`. Architecture extension
rules live in `docs/architecture-evolution.md`.

Do not pull an item from this file into a milestone merely because the architecture can support it.

## AI creation

- Natural-language plot idea → branch draft
- Rewrite / expand / compress draft
- Character consistency checker
- World-lore constraint checker
- Long-term narrative memory
- Personalized narrative preference model
- AI director / automatic route selection

AI remains a provider behind a GenerationPort. AI output becomes ordinary domain drafts and
passes the same validation/publish rules as human-authored content.

## Visual novel / interactive film layer

- Character sprites
- Backgrounds
- Music and sound effects
- Dialogue UI
- Route unlock system
- Hidden endings
- Achievements
- Timed choices
- Scene state / inventory
- Cinematic transitions

The trigger for a first-class Transition/Edge model is a real need for merge, state, effects,
multi-parent scenes or edge-specific behaviour — not the existence of this list.

## AI media generation

- Storyboard generation
- Character-consistent images
- Voice synthesis
- Dynamic comic generation
- Short-form video / interactive drama generation
- Automatic adaptation of high-performing branches

When persistent media arrives, add a MediaService/object-storage boundary. Do not store large
binary assets in SQLite.

## Community

Already implemented at a basic level: likes, branch ranking, author identity and Node provenance.

Still parked:

- saves / follows
- richer creator/author pages
- comments
- curated collections
- seasonal story events
- notifications
- collaborative Story ownership

## Version semantics

- Node revision history
- Route/path comparison
- Rebase a branch onto updated Canon
- Merge compatible routes
- Revision-pinned Variant source
- richer provenance visualization

Published graph identity must remain stable even when revision support arrives.

## Creator / IP tools

Near-term Creator/Variant semantics are planned in `docs/creator-system-v0.11.md`.

Longer-term:

- World bible
- Character constraints
- review-required remix policy
- external/commercial licensing controls
- revenue sharing
- official promotion of community routes
- team workspaces / story memberships

## Universe layer

Do **not** add Universe merely because Variant Stories exist.

Introduce it only when one shared world actually needs multiple independent peer Stories that
share characters, timeline, rules or assets.

## Personalization

- Private route generation
- Preferred pacing
- Preferred character archetypes
- Content intensity controls
- Personalized endings
- recommendation/ranking personalization

## Infrastructure migration paths

Not scheduled features:

- PostgreSQL when SQLite becomes an actual multi-writer/multi-instance constraint
- external search when SQLite search relevance/scale is insufficient
- queue/workers when long-running generation/media jobs exist
- object storage when persistent media exists
- realtime/WebSocket when collaboration/realtime rooms are validated

## Training own narrative models

Production UGC and analytics are not automatically training data.

A future training pipeline requires its own:

- rights/consent filter
- moderation/PII filter
- dataset version
- provenance manifest
- reproducible export

## Important product constraint

Do not let personalization destroy shared culture. Preserve a canonical route so users still have
a common story to discuss.

And do not let future extensibility destroy the current product: validate the text/community loop
before promoting parking-lot ideas into implementation.
