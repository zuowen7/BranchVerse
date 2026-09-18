# AGENTS.md

This file is the execution contract for coding agents working in BranchVerse.

## 1. Read before changing architecture

Normative/current documents:

1. `docs/architecture.md` — architecture that exists today.
2. `docs/architecture-evolution.md` — extension and maintainability boundaries.
3. `docs/architecture-audit-2026-09-18.md` — known corrections to the v0.10-v0.12 plans.
4. `docs/account-flow-v0.10.md` — next account-flow contract.
5. `docs/text-platform-v0.11.md` — text platform productization.
6. `docs/creator-system-v0.11.md` — Creator / Variant Story model.
7. `docs/reader-experience-v0.12.md` — immersive reader, search, map and lineage.

Older versioned docs such as `mvp.md`, `platform-v0.3.md`, `backend-v0.4.md` and
`architecture-v0.6.md` are historical context. They do not override the current documents or
implemented tests.

If documents disagree with implemented code, do not silently guess. Preserve the current
behaviour unless the active task explicitly implements the newer contract, and add/update tests
for that migration.

## 2. Current product reality

BranchVerse is no longer a static/localStorage-only prototype.

The repository currently has:

- Vue 3 + TypeScript + Vite;
- a local-first legacy product;
- a server-backed community product;
- FastAPI + SQLite;
- server-owned auth/session/email verification;
- Story/Node persistence;
- server-authoritative node provenance;
- ranking/signals/events;
- durable publication outbox;
- migrations/backups;
- Docker/Railway deployment;
- CI for frontend, backend and production image.

Do not replace working backend behaviour with localStorage or mock JSON.

The local-first product remains useful as a lab/regression reference, but new server-backed
features do **not** require feature parity with the legacy app unless the task explicitly says so.

## 3. Product invariants

Preserve these unless the task explicitly changes the domain model:

1. Reading comes before authoring.
2. Shared Canon remains meaningful.
3. Active members may publish community continuations.
4. Node provenance is server-authoritative and append-only metadata.
5. A Variant Story preserves Story-level derivation provenance.
6. Creator status grants creation of a new **Original Story**; it is not a generic super-role.
7. Story ownership controls management of that Story.
8. Community continuation and Story derivation are separate policies.
9. AI is optional creator leverage, not required playback UX.
10. Video/multimodal work waits until the text/community loop is validated.

## 4. Be precise about the graph

The persisted v0.x narrative topology is currently a **rooted tree**:

- one `parent_id` per Node;
- one Story per Node;
- no merge/rejoin edge entity.

Product copy may call it a graph, but do not implement assumptions that require a general DAG.

Do not add a first-class Transition/Edge model until a task genuinely needs merge, conditions,
effects, inventory/state, timed choices or multi-parent scenes.

Story derivation is a separate graph:

`Original Story -> Variant Story -> Variant Story`.

Do not add a Universe table until one shared world actually needs multiple independent peer
Stories.

## 5. Backend boundaries

Keep the modular monolith:

`Router -> Service/Policy -> Repository -> SQLite`.

- Routers handle HTTP, validation, dependencies and status codes.
- Services own business policy and transaction boundaries.
- Repositories own SQL.
- Frontend never decides authoritative permissions.
- Search/Graph modules must reuse the same visibility/moderation policy rather than copy it.

Authorization is deny-by-default. Check the actor **and the requested resource** on every
protected operation.

Do not introduce microservices, Redis, Kafka, Kubernetes, GraphQL or Postgres because they look
more scalable. Add infrastructure only when a measured requirement demands it.

## 6. Frontend boundaries

Do not let one Vue component become the product.

The planned direction is:

- Library/Discovery;
- Narrative Player;
- Explorer (Map/Lineage);
- Search;
- Studio.

As new capabilities arrive, prefer small application ports/composables over extending
`StoryDataSource` into a god interface.

The Narrative Player should consume a lightweight scene/view model so future image/audio/video
renderers can be added without rewriting navigation. Do not create the future multimodal
database now.

## 7. Persistence and migrations

Every schema change must preserve:

- backup-before-migration;
- transactional migration;
- `PRAGMA foreign_key_check`;
- fresh database == upgraded database schema expectations where the test suite requires them;
- existing IDs/content/provenance unless a migration explicitly changes semantics.

SQLite `ALTER TABLE` is limited. Do not write migration pseudocode that cannot run under the
repository's current foreign-key and transaction settings.

Published graph identity is durable. Normal editing must not delete an intermediate node that
other content depends on. Future moderation/redaction should preserve anchors.

## 8. Privacy, deletion and moderation

Any new stored data must update the factual privacy documentation when implemented.

Account deletion currently anonymises published graph content instead of breaking descendants.
When draft Story lifecycle is implemented, unpublished drafts need an explicit deletion rule;
do not automatically apply the old published-content behaviour to private drafts.

Public author DTOs must never expose email, verification state, session data or internal account
fields.

Search/Map/Lineage are bulk-read surfaces and require the same visibility checks as Reader.

## 9. Analytics

Distinguish:

- client-observed behaviour;
- server-authoritative facts.

Clients must not be able to claim successful publication or other server facts.

Telemetry failure must never block reading or publishing.

Production analytics/events are **not automatically training data**. Any future training export
needs its own rights/consent and dataset pipeline.

## 10. Development workflow

Before changing code:

1. inspect the existing implementation and tests;
2. identify the smallest affected domain boundary;
3. write/adjust tests for the intended contract;
4. implement the smallest coherent slice;
5. run the relevant focused tests;
6. run the full frontend/backend checks when the slice crosses boundaries.

Prefer reversible, incremental changes over broad rewrites.

## 11. Definition of done

A feature is not done because the happy-path UI works.

Check, where relevant:

- authorization;
- visibility/privacy;
- migration/upgraded DB;
- account deletion;
- provenance;
- idempotency;
- direct URL reload;
- browser back/forward;
- mobile;
- accessibility;
- telemetry failure;
- rate limiting;
- no N+1 query regression;
- no sensitive logging;
- legacy compatibility only where explicitly required.

## 12. Scope gate

Before adding a dependency, table, service or abstraction, ask:

> Does the current user-visible slice require this now?

If the answer is only “future extensibility”, keep a clean seam/documented migration path and do
not implement the future system yet.
