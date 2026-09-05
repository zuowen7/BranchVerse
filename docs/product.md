# Product Model

## 1. Product category

BranchVerse is best understood as an **UGC interactive-story / visual-novel platform**, not primarily as a writing tool.

The majority of users should consume stories by reading, watching, and choosing. A smaller group creates branches. AI can reduce the effort required to create those branches.

## 2. Core loop

```text
Discover story
    ↓
Play/read route
    ↓
Reach narrative node
    ↓
Choose existing route ─────────────┐
    ↓                              │
Create from here                   │
    ↓                              │
Write / AI-assisted draft          │
    ↓                              │
Publish branch                     │
    ↓                              │
Others play, rate, and fork ───────┘
```

## 3. User roles

### Player
- Reads or watches stories
- Makes choices
- Unlocks routes/endings
- Likes, saves, follows, or ranks branches

### Light creator
- Provides a new plot direction
- Uses AI to draft a branch
- Performs light edits before publishing

### Creator
- Writes complete routes
- Maintains characters/world rules
- Builds multiple endings
- Can allow or restrict community branching

### IP / world owner (future)
- Maintains canonical route
- Defines world constraints
- Curates official/community routes
- Controls adaptation permissions

## 4. Narrative primitives

### Story
The top-level work or world.

### Node
A meaningful piece of narrative content. A node may end with one or more choices.

### Choice
A transition from one node to another.

### Branch
A route that diverges from a previous node. In product language, users should see words such as “route”, “storyline”, or “from here”, not Git jargon.

### Canon
The official/shared route. It should remain clearly distinguishable from community and personal branches.

### Ending
A terminal or milestone node. Endings can be collected/unlocked like a visual novel.

## 5. UX language

Avoid:
- fork
- branch
- commit
- merge
- checkout

Prefer:
- Create from here
- Continue this route
- Explore other routes
- Official route
- Community route
- My version
- Alternate ending

Git remains the internal design metaphor, not the product vocabulary.

## 6. Why this can be different from ordinary fan fiction

Traditional fan fiction platforms mostly organize works as independent documents.

BranchVerse preserves **narrative ancestry**:

```text
Original route
    └── Community route A (diverged at node 18)
            └── Community route A-2 (diverged at node 24)
```

This ancestry enables:
- route-tree exploration
- attribution
- branch popularity
- “where did this version diverge?”
- comparison between routes
- structured adaptation later

## 7. Long-term personalization model

A mature system could support three layers:

1. **Canonical layer** — common story shared by everyone.
2. **Community layer** — public branches created and curated by users.
3. **Personal layer** — private branches generated or adapted to an individual user's preferences.

The key asset shifts from one immutable media file to a reusable **story world + characters + narrative constraints + route graph**.
