# Architecture

What the system is now, the dependency rules that keep it that way, and the debt still
outstanding. [`architecture-v0.6.md`](architecture-v0.6.md) records the narrative foundation
as it stood then; its contracts — provenance, ranking, publication idempotency — still hold
and are not repeated here.

## Runtime shape

One Vite bundle carries two entry modes. `main.ts` picks the component from `?mode=community`
and mounts it; both modes ship in the same bundle, so a change to either one can break the
other if it is not scoped.

```text
index.html
  └── src/main.ts                    picks the mode, imports all four stylesheets
        ├── App.vue                  local-first product   (localStorage only)
        └── CommunityApp.vue         community preview     (HTTP + localStorage for the outbox)

server/  one uvicorn process, one SQLite file, --workers 1
  routers/    transport only, HTTP status carried by the error
  services/   sessions, access policy, publication rules, transactions
  repository/ SQL only, sharing service-owned transactions
```

## Layers and the dependency rule

```text
components/  composables/         presentation and orchestration
      ↓
adapters/    storage  outbox      the outside world: HTTP, localStorage
      ↓
domain/                           pure rules; no I/O, no framework
      ↓
types.ts                          the shared shape contract
```

A module may import only from the layer below it, or from its own layer. `domain/` is
therefore allowed to reach `../types` and its own siblings, and nothing else. That rule is
enforced by `src/architecture.test.ts`, not by convention — the file that skips an I/O import
is the one that silently makes the domain untestable.

`domain/` today: `routes.ts` (provenance, lineage), `outbox.ts` (retry policy, account
scoping), `dataSource.ts` (the adapter contract). All three are pure.

## The three seams

**`StoryDataSource`** (`domain/dataSource.ts`) is the only thing the reader knows about where
a story comes from. `localStorySource` and `apiStorySource` implement it; snake_case API
fields and local counters both stop at the adapter. `publish(input, idempotencyKey)` is on the
contract because idempotency is a property of the operation, not of one transport.

**Persistence** is two independent versioned keys, deliberately not one:

| Key | Owner | Holds |
| --- | --- | --- |
| `branchverse:mvp:v4` | `storage.ts` | the local-first solo state, with v1–v3 migrations |
| `branchverse:outbox:v1` | `outboxStorage.ts` | community publications the server has not accepted |

They are separate because they fail differently. A damaged solo state should not be able to
take a pending publication down with it, or the reverse. Both write an unreadable payload to a
`:recovery:` key rather than overwriting the only copy.

**Publication** is idempotent end to end. The composer derives one key per payload; the queue
stores that key with a frozen copy of the payload; the server scopes keys to accounts and
answers 409 if a key returns with different content. Editing starts a new key and drops what
this composer queued under the old one. See
[`publication-outbox-v0.7.md`](publication-outbox-v0.7.md).

## What is enforced, and how

| Rule | Enforced by |
| --- | --- |
| `domain/` imports nothing but `../types` and itself | `src/architecture.test.ts` |
| `community.css` cannot leak into the local product | `src/architecture.test.ts` |
| Every detector registers a `RuleSpec` | n/a — server-side rule specs, see `server/app/route_rules.py` |
| The committed Python lock matches `requirements.in` | CI `lock` job |
| The image builds and serves the shell | CI `image` job |
| Narrative and ranking behaviour | `tests/fixtures/narrative-contract.json`, shared by both languages |

Everything else is convention. Convention is what the last three debt items below are made of.

## Debt register

Ordered by what it costs to keep, not by size.

**1. Orchestration is implemented twice.** `App.vue` is 659 lines holding 34 functions and
its state inline; `CommunityApp.vue` is 254 lines delegating to `useCommunity.ts` (398 lines).
Both orchestrate a catalog, a reader, a composer, a login gate and a status message — the same
concerns, organised two different ways. Only the leaves are shared (`useReader`,
`RouteChoices`, `ComposerFields`) plus the `StoryDataSource` seam. So a change to shared
behaviour has two homes, and the two drift: the outbox is community-only, the studio and story
graph are local-only, and neither asymmetry was a decision — they are where the two
implementations happened to stop.

*Plan:* extract the source-agnostic halves — draft lifecycle, publish attempt and its key
rule, pending-action/login gate, catalog loading — into composables that both apps compose.
The community-only outbox and the local-only studio then become explicit, tested capabilities
rather than accidents of layout. This is a refactor with a real regression surface; the
existing 64 tests are the safety net, and it should land on its own.

**2. Domain rules sit outside `domain/`.** `platform.ts` holds `popularityScore`,
`rankNodes` and `branchLineage`; `storyTools.ts` holds validation and import parsing. Both are
pure rules of the same kind as `domain/routes.ts`, and `domain/routes.test.ts` already imports
`../platform` — an upward reference from a layer that is supposed to have none.

*Plan:* move both under `domain/`, keep thin re-exports at the old paths for one release, and
let the new layering guard hold the line.

**3. Two storage modules repeat the same discipline.** Versioned key, normalise on load,
preserve what cannot be parsed. `storage.ts` also carries a migration chain. The pattern is
right and now duplicated; a third store would make it three.

*Plan:* extract the pattern (`loadVersioned`, `preserveUnreadable`, `saveVersioned`) once a
third store actually appears. Extracting it now would be speculative — two instances is not a
pattern, it is a coincidence.

**4. Four stylesheets load in both modes.** `main.ts` imports all of them; `community.css`
stays out of the local product only because every one of its selectors is scoped. That was
convention until this document added the guard, and the redesign had already broken it with
generic names (`.mark`, `.story-text`, `.reading-heading`).

**5. This document did not exist.** `architecture-v0.6.md` was canonical, and the system has
since gained the outbox, the paper direction, digest-pinned images, a locked dependency set
and a deployment path. Anyone reading it would have been reading a system that no longer
exists.

## Where new work goes

- A rule about stories, routes, ranking or retry policy → `domain/`, with a test that needs no
  DOM and no network.
- Something that talks to a server or to `localStorage` → `adapters/` or a `*Storage.ts`, never
  from a component.
- A behaviour both apps need → a composable both compose, not a component both copy.
- Something only one app can do → say so in this file, so the asymmetry is a decision.
- A new persisted shape → its own versioned key with an unreadable-payload escape hatch, and
  the boundary written down here.
- A new detector or rule with a threshold → register the spec and mark the threshold
  `uncalibrated`, per the engineering contract.

## Sequencing

1. Debt 1, the orchestration split — largest, and it is the reason the other asymmetries keep
   appearing.
2. Debt 2, moving the domain rules — mechanical, and it unblocks the layering guard's full
   value.
3. Debt 4, narrowing the stylesheet load if it ever costs anything measurable. Today it does
   not.
4. Debt 3 waits for a third store.
