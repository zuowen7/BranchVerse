# BranchVerse

> From fixed stories to personalized story worlds.

BranchVerse is a community-driven interactive storytelling platform where every story can branch.
Readers experience stories like visual novels, creators can branch from any narrative node, and AI can eventually lower the cost of turning an idea into a playable storyline.

## Core idea

Traditional stories are fixed. BranchVerse treats a story as a living narrative graph:

```text
Main Story
├── Official Route
│   ├── Choice A
│   └── Choice B
├── Community Branch: "She never boarded the train"
│   └── Branched again by another creator
└── Personal Branch: "What if I chose differently?"
```

The Git metaphor is intentionally hidden from ordinary users. They do not need to understand repositories, commits, branches, or merges. The product language is simple:

- **Continue the story**
- **Choose another route**
- **Create from here**
- **Explore community routes**

## Product thesis

The long-term direction of entertainment is likely to become more interactive, generative, and personalized.
Instead of shipping one immutable story to millions of users, creators can provide a shared world, characters, rules, and canonical storyline, while communities and individuals explore alternative branches.

BranchVerse starts with one narrow question:

> Can a user branch a story from any narrative node, publish that route, and let other users play it like a visual novel?

## Playable MVP

The current local MVP validates the narrative-branching loop:

1. Read/play a story.
2. Reach a narrative node.
3. Choose an existing route, or create a new one from that point.
4. Publish the new branch locally.
5. Continue playing immediately.
6. Inspect the whole story on a visual graph.
7. Edit/delete local branches, validate structure, and export/import portable JSON.
8. Resume the last reading route after reopening the page.

Not in the current MVP: backend accounts, real community sync, recommendation systems, AI generation, video generation, monetization, or multiplayer editing.

See [docs/mvp.md](docs/mvp.md) for scope, [docs/product.md](docs/product.md) for the product model, and [docs/references.md](docs/references.md) for open-source projects studied during design.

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

The demo requires no API key and no backend. Created routes, likes, and reading progress are stored in the current browser.

## v0.2 creator workflow

The second MVP pass focuses on authoring quality rather than adding AI:

- **Visual story graph** with clickable narrative nodes and parent/child connectors.
- **Play from any node** by selecting it on the graph or in story checks.
- **Play-as-you-write loop**: create a branch and enter it immediately.
- **Creator workbench** with structural validation for missing parents, unreachable nodes, open ends, and long passages.
- **Portable story JSON** (`branchverse.story`, schema v1) for export/import and future backend/engine adapters.
- **Branch management**: edit or recursively delete user-created branches.
- **Reading resume** persisted in local storage.

These ideas were implemented independently after studying tools such as ink/Inky, Twine, Monologue, Tuesday JS, and Go Flow. Their licenses and the specific patterns studied are documented in [docs/references.md](docs/references.md).

## Product principles

1. **Play first, create second.** Most users should be able to enjoy the product without writing anything.
2. **Hide Git, keep branching semantics.** Version-control concepts are an implementation model, not user-facing jargon.
3. **Branch from any meaningful node.** The branch point is the central primitive.
4. **Keep a canonical route.** Shared canon preserves social discussion and IP identity.
5. **Make authoring testable.** Writing, checking, and playing should happen in one short loop.
6. **Keep story data portable.** A story should not be trapped in one renderer or future backend.
7. **AI assists creation, not consumption by default.** Users should feel like they are playing a story, not operating a prompt console.

## Conceptual data model

```text
Story
  ├── metadata
  ├── canonical route
  └── narrative nodes
        ├── id / parent_id
        ├── title / choice label / body
        ├── author / route kind
        ├── ending flag
        └── branch metadata
```

For the MVP, this is implemented as a tree. A DAG can be introduced later if merge/reuse semantics become useful.

## Repository status

**Status: playable local MVP (v0.2)**

The repository contains a mobile-first Vue 3 prototype with a demo story, canonical/community routes, local branch authoring, likes, reading history, a visual story graph, a creator workbench, validation, and JSON import/export.

## Roadmap

- [x] Define the minimal narrative-node schema
- [x] Build a mobile-first story reader
- [x] Implement route choices
- [x] Implement “Create from here”
- [x] Publish and load local community branches
- [x] Render a visual branch graph
- [x] Add local likes / route ordering
- [x] Save and resume reading progress
- [x] Add story validation and authoring workbench
- [x] Add portable JSON import/export
- [ ] Run a small closed user test
- [ ] Replace localStorage with backend persistence after validation
- [ ] Add user/story identity and server-side branch provenance
- [ ] Add character/location knowledge base
- [ ] Add optional AI-assisted branch drafting

Longer-term ideas live in [FUTURE.md](FUTURE.md).
