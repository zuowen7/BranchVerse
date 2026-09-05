# BranchVerse

> From fixed stories to personalized story worlds.

BranchVerse is a community-driven interactive storytelling platform where every story can branch.
Readers experience stories like visual novels, creators can fork any narrative node, and AI can lower the cost of turning an idea into a playable storyline.

## Core idea

Traditional stories are fixed. BranchVerse treats a story as a living narrative graph:

```text
Main Story
├── Official Route
│   ├── Choice A
│   └── Choice B
├── Community Branch: "She never boarded the train"
│   └── Forked again by another creator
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

## MVP

The first version only validates the narrative-branching loop:

1. Read/play a story.
2. Reach a narrative node.
3. Choose an existing route, or create a new one from that point.
4. Publish the new branch.
5. Let other users discover and continue it.
6. Visualize the branch tree.

Not in MVP: AI video generation, full recommendation systems, monetization, real-time multiplayer writing, complex merge semantics, or large-scale creator tooling.

See [docs/mvp.md](docs/mvp.md) for scope and [docs/product.md](docs/product.md) for the product model.

## Product principles

1. **Play first, create second.** Most users should be able to enjoy the product without writing anything.
2. **Hide Git, keep Git semantics.** Version control is an implementation and mental model, not user-facing jargon.
3. **Fork from any meaningful node.** The branch point is the central primitive.
4. **Keep a canonical route.** Shared canon preserves social discussion and IP identity.
5. **Let community routes compete on quality.** Branches need ranking, curation, and discovery.
6. **AI assists creation, not consumption by default.** Users should feel like they are playing a story, not operating a prompt console.

## Conceptual data model

```text
Story
  ├── World / characters / metadata
  ├── Canonical route
  └── Narrative nodes
        ├── parent_node_id
        ├── author_id
        ├── content
        ├── choices[]
        ├── children[]
        └── branch metadata
```

For the MVP, this can be implemented as a tree. A DAG can be introduced later if merge/reuse semantics become useful.

## Repository status

**Status: concept / pre-MVP**

The immediate goal is to build the smallest playable prototype and test whether users naturally understand and enjoy branching from a story node.

## Roadmap

- [ ] Define the minimal narrative-node schema
- [ ] Build a mobile-first story reader
- [ ] Implement route choices
- [ ] Implement “Create from here”
- [ ] Publish and load community branches
- [ ] Render a branch-tree view
- [ ] Add basic branch ranking
- [ ] Run a small closed user test

Longer-term ideas live in [FUTURE.md](FUTURE.md).
