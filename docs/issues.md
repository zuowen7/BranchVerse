# Initial GitHub Issues

Create these issues after the repository is online.

## Issue 1 — Define narrative node schema

**Goal:** establish the smallest data model that can represent a canonical route and community branches.

Acceptance criteria:
- Story and StoryNode types are defined
- parent-child relationships are supported
- canonical/community route type is supported
- one demo story can be represented entirely in JSON

## Issue 2 — Build mobile-first story reader

**Goal:** create the primary consumption interface.

Acceptance criteria:
- demo story renders on desktop and mobile widths
- user can move through nodes
- current story/route context is visible
- no authoring UI is required yet

## Issue 3 — Implement choices and route switching

**Goal:** make the prototype behave like a visual novel.

Acceptance criteria:
- a node can display 2+ choices
- each choice navigates to the correct target node
- user can return to a previous branch point
- current route is distinguishable from alternatives

## Issue 4 — Add “Create from here” flow

**Goal:** validate the core branching mechanic.

Acceptance criteria:
- supported nodes expose a create button
- creation form remembers the parent node
- user can enter a route title and content
- publishing creates a new child route in local prototype data

## Issue 5 — Build branch explorer

**Goal:** expose narrative ancestry and alternatives.

Acceptance criteria:
- show parent and child relationships
- distinguish canonical and community routes
- allow navigation by selecting a node
- simple tree is enough; no complex graph editor

## Issue 6 — Add basic community-route ranking

**Goal:** prevent branch points from becoming an unordered list.

Acceptance criteria:
- show a simple score or mock play count
- sort alternatives by score
- reserve space for future ranking signals

## Issue 7 — Prepare first user test

**Goal:** test the concept before expanding scope.

Acceptance criteria:
- one complete demo story exists
- at least 2 meaningful branch points exist
- at least 3 community-style routes are seeded
- test script asks whether users understand “Create from here” without explanation
