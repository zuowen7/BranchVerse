# Architecture

What the system is now, the dependency rules that keep it that way, and the debt still
outstanding. [`architecture-v0.6.md`](architecture-v0.6.md) records the narrative foundation
as it stood then; its contracts — provenance, ranking, publication idempotency — still hold
and are not repeated here.

## Runtime shape

One Vite bundle serves the product through Vue Router. `main.ts` mounts a `RouterView`; the
public routes (`/`, `/story/:storyId`, `/story/:storyId/read/:nodeId`, `/verify-email`,
`/reset-password`) resolve to the server-backed app, and the local-first product is kept at
`/lab` as a closed regression surface. The old `?mode=community` links still resolve, because
they are what already-delivered verification and reset mail carries.

The route table lives in `src/router.ts` and the URL shape in `src/routerPaths.ts`; both are
pinned by `src/routerPaths.test.ts` rather than by a component that happens to mount.

```text
index.html
  └── src/main.ts                    RouterView, imports all four stylesheets
        ├── router.ts                public URLs; lazy components
        │     ├── CommunityApp.vue   server-backed product   (HTTP + localStorage for outbox/draft)
        │     └── App.vue            local-first product     (localStorage only), /lab
        └── routerPaths.ts           path/query -> reader position

server/  one uvicorn process, one SQLite file, --workers 1
  routers/    transport only, HTTP status carried by the error
  services/   sessions, access policy, publication rules, transactions
  repository/ SQL only, sharing service-owned transactions
  main.py     mounts FrontendStaticFiles: assets are files, unknown routes fall back to index.html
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

`domain/` today: `routes.ts` (provenance, lineage, branch metrics), `ranking.ts` (popularity
and grouping), `storyTools.ts` (validation and portable import/export), `outbox.ts` (retry
policy, account scoping), `dataSource.ts` (the adapter contract). All five are pure.

`useComposer.ts` is the other shared seam: the draft, whether it is complete, and the payload
it produces. What publishing *means* stays with each app, because the two have nothing in
common there — one writes to localStorage synchronously, the other posts behind a login gate
with an idempotency key.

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
| `community.css` cannot leak into the local product | `src/architecture.test.ts`, and structurally: it is only reachable through the lazily imported community chunk |
| Every detector registers a `RuleSpec` | n/a — server-side rule specs, see `server/app/route_rules.py` |
| The committed Python lock matches `requirements.in` | CI `lock` job |
| The image builds and serves the shell | CI `image` job |
| Narrative and ranking behaviour | `tests/fixtures/narrative-contract.json`, shared by both languages |

Everything else is convention. Convention is what the last three debt items below are made of.

## Debt register

All four items are settled. The register keeps the reasoning, because two of them were
resolved by *not* doing what was originally planned.

**1. Orchestration implemented twice — real, but narrower than first written.** The original
claim was that both apps orchestrate a catalog, reader, composer, login gate and message two
different ways. Counting `App.vue`'s 34 functions showed that is not what is there: twelve are
view helpers, seven belong to the studio, graph and import/export, six are reading navigation
already shared through `useReader`, and only the composer genuinely exists twice. The local
publish is a synchronous localStorage write that can edit a node in place; the community one is
asynchronous, gated, idempotent and queueable.

*Done:* extracted `useComposer` — draft, completeness rule and payload — and wired both apps to
it. The completeness rule in particular is now stated once instead of twice, which is the part
that could have drifted apart. The larger "make both apps thin" refactor was **not** done and
should not be done yet: `App.vue` is 660 lines behind a single mounting test, so extraction
there would be a rewrite without a net. Characterization tests first.

**2. Domain rules outside `domain/`. Done.** `platform.ts` split along the seam that already
existed: ranking and grouping became `domain/ranking.ts`, lineage and branch metrics joined
`domain/routes.ts`. `storyTools.ts` moved whole. No re-export shims were kept — nothing outside
this repository imports them.

**3. Two storage modules repeating one discipline. Done, minimally.** Only the safety half was
shared: `storageGuard.ts` owns "an unreadable payload is never overwritten by the next save"
and the try/catch discipline. The *load* shapes were left alone on purpose — `storage.ts` walks
a legacy key chain and runs migrations, the outbox reads one key. Merging those would have been
an abstraction built from one example each, which is worse than the duplication it removes.
This is the item the register originally said to defer; the reversal is deliberate and scoped.

**4. Four stylesheets loaded in both modes. Done, structurally.** `community.css` moved into
`CommunityApp.vue`, and `main.ts` now imports that component on demand while the local product
stays statically imported and paints immediately. The build proves it: `dist` emits a separate
`CommunityApp-*.css` carrying `.community-page`, and the main stylesheet no longer contains it.
The scoping guard is now a second line of defence rather than the only one.

**5. This document did not exist. Done.**

**Method note.** Two of these were caught by things other than reading the code. The vacuity
guard in `architecture.test.ts` failed when `domain/` gained modules, forcing the new shape to
be acknowledged. And extracting the storage helpers broke `saveState`'s throwing contract — the
migration path depends on a failed write being visible so it can tell the user the upgrade was
not saved — which the existing eight adapter tests caught immediately. Both are the reason the
guards and the tests exist.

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

The register is empty. What it leaves behind is a rule for the next large change:

**`App.vue` is the largest thing without a net.** It is 660 lines of template and logic behind a
single mounting test, while the community app's equivalent logic sits in `useCommunity.ts` with
20 tests of its own. Before the local app is restructured — and it does not need to be today —
write characterization tests over its current behaviour. Extracting composables from untested
UI moves the risk rather than reducing it.

Nothing else is waiting.
