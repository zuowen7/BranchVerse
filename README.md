# BranchVerse

> From fixed stories to personalized story worlds.

BranchVerse is a local-first prototype for community-driven interactive storytelling. Readers play stories like visual novels, creators can branch from any narrative node, and every community branch can preserve where it came from.

The long-term product idea is not “another visual-novel editor”. It is a **story platform**:

```text
shared canon
   │
   ├── community route A
   │      ├── route A1
   │      └── route A2
   │
   └── community route B
          └── personal continuation
```

Most users should only need to **watch / read / choose**. A smaller creator group extends the graph.

## Current status

**Playable local MVP v0.3**

The repository now includes:

- multi-story catalog with independent reading progress;
- Galgame-style story playback;
- canonical and community routes;
- “create from here” from any narrative node;
- stable local creator identity (`authorId`);
- branch provenance (`branchedFromNodeId`, branch root, depth);
- route ranking modes: hot / newest / canon-first;
- local likes, plays and completion signals;
- visual story graph;
- creator workbench and structural validation;
- edit / recursive delete for local branches;
- portable `branchverse.story` JSON import/export;
- localStorage migration from v1/v2 to v3;
- GitHub Actions build validation.

Two demo worlds are included:

1. **最后一班列车** — urban relationship / multiple endings.
2. **月面回声** — sci-fi mystery / community routes.

## Why provenance matters

A normal branching-story engine only needs to know:

```text
parent node -> child node
```

A community platform also needs to know:

```text
who authored this branch?
which node did it branch from?
was the source already another community branch?
what is the branch depth/root?
```

That data is required later for creator attribution, remix lineage, recommendation, moderation, revenue sharing, and “who forked whose route” UI.

## Ranking prototype

The local “hot” score currently combines:

- likes;
- play count;
- completion rate;
- freshness.

It is intentionally simple and transparent. It exists to validate the product surface before a real recommendation backend is introduced.

## Run locally

Requirements: Node.js 20+ and npm.

```bash
npm install
npm run dev
```

Production build:

```bash
npm run build
npm run preview
```

No API key or backend is required. Current user identity, routes, likes, signals and reading progress are stored in the browser.

## Repository structure

```text
src/
  data/
    demoStory.ts       # original demo
    catalog.ts         # multi-story seed catalog
  App.vue              # reader / graph / studio / catalog
  platform.ts          # ranking, lineage and multi-story helpers
  storage.ts           # local state + migration + branch creation
  storyTools.ts        # validation + portable story format
  types.ts             # platform data model
  style.css
  studio.css
  platform.css
docs/
  references.md        # open-source tools studied + license notes
  platform-v0.3.md     # current platform-layer design
```

## Product principles

1. **Play first, create second.** Writing is not an entry requirement.
2. **Shared canon remains important.** Personalization should not erase common cultural context.
3. **Branch from any meaningful node.**
4. **Preserve provenance.** Community remix needs attribution.
5. **Authoring must be testable.** Edit → validate → play should be one short loop.
6. **Story data stays portable.**
7. **AI is optional creator leverage, not mandatory playback UX.**
8. **Video comes after the text/community loop works.**

## Open-source references

We studied interaction and architecture patterns in tools including ink/Inky, Twine, Monologue, Tuesday JS, and Go Flow. BranchVerse is not a fork of those projects, and source code was not copied. License and provenance notes are in [docs/references.md](docs/references.md).

## Next

The next meaningful milestone is **backend community sync**, not AI video:

- account authentication;
- server-side stories/nodes/branches;
- immutable provenance records;
- real likes/plays/completions;
- discovery feeds and ranking;
- creator pages;
- moderation and content permissions.

After that, optional AI-assisted branch drafting, character/world knowledge bases, image/audio generation, and eventually interactive video become much more valuable.
