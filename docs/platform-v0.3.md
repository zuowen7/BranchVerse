> **Historical document.** This records the v0.3 design before the current server-backed architecture. Do not use it as the implementation contract for new work.

# BranchVerse platform layer — v0.3

v0.1 proved that a story can be played and branched locally.

v0.2 improved the authoring loop by adding a visual graph, validation, import/export, and play-from-node.

v0.3 adds the minimum **platform semantics** needed before a backend exists.

## 1. Multi-story

A story is now a `StoryBundle`:

```ts
interface StoryBundle {
  meta: StoryMeta
  nodes: StoryNode[]
}
```

Local custom nodes carry `storyId`, and reading progress is stored independently in `progressByStory`.

This is deliberately small. It avoids prematurely designing a full database while removing the previous single-story assumption from the UI.

## 2. Creator identity

Community nodes can carry a stable `authorId` in addition to the display string used for rendering.

The local prototype exposes one editable creator profile:

```ts
interface CreatorProfile {
  id: string
  handle: string
  displayName: string
  bio: string
  joinedAt: string
}
```

When an existing local profile changes its display name, authored local branches update their display string while preserving the same `authorId`.

## 3. Branch provenance

A community branch can now record:

```ts
interface BranchProvenance {
  branchedFromNodeId: string
  branchedFromAuthorId?: string
  branchedFromBranchRootId?: string
  branchRootId: string
  depth: number
}
```

This is different from `parentId`.

- `parentId` is a **narrative graph edge**.
- `provenance` is a **remix/authorship edge**.

They happen to align in the current MVP because “create from here” creates one narrative child. Keeping the concepts explicit now prevents us from losing authorship history later when merges, imported routes, edits, or content reuse appear.

## 4. Ranking signals

The browser records lightweight local interaction signals:

```ts
interface NodeSignals {
  plays: number
  completions: number
}
```

The `hot` ranking prototype combines likes, plays, completion rate, and freshness. There are also `new` and `canon` modes.

This is not intended to be a production recommendation algorithm. It validates that community routes need a discovery/ranking surface and gives the future backend a clear event vocabulary.

## 5. Migration

Storage is now `branchverse:mvp:v3`.

The loader can migrate v1/v2 state:

- old custom nodes default to `last-train`;
- old single-story progress moves into `progressByStory.last-train`;
- missing profile/signals/ranking fields receive safe defaults.

## 6. Why backend comes next

The local prototype can simulate the platform model, but it cannot validate the real network effects:

- one user branching another user's route;
- global popularity;
- creator attribution;
- concurrent edits;
- content permissions;
- moderation;
- creator pages;
- public discovery.

Therefore the next milestone should be a small backend rather than more front-end spectacle.

A minimal backend only needs:

```text
users
stories
nodes
branches/provenance
reactions
play events
```

Video generation should wait until users actually demonstrate that they want to browse, choose, remix, and share branches.
