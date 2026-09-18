# Product Model

## 1. Product category

BranchVerse is best understood as an **UGC interactive-story / visual-novel platform**, not primarily as a writing tool.

The majority of users should consume stories by reading, watching, and choosing. Registered members can extend existing routes and, when a world permits it, turn a route into an independent Variant Story. Creator status is only required to create an Original Story from scratch. AI can later reduce the effort required to create either continuations or variants.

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
Others play, rate, and continue ───┘
    ↓
Promote a route into a Variant Story
    ↓
New Canon + new community branches
```

## 3. User roles

### Player
- Reads or watches stories
- Makes choices
- Unlocks routes/endings
- Likes, saves, follows, or ranks branches

### Member / route creator
- Reads and explores routes
- Publishes community continuations
- Continues from other users' community routes
- Can derive an independent Variant Story from an allowed source node

### Story owner
- Owns either an Original Story or a Variant Story
- Maintains that Story's Canon
- Controls community-branching and story-derivation permissions
- Does not need Creator status when ownership came from deriving a Variant Story

### Creator
- Has all normal member abilities
- Can create an Original Story from scratch
- Becomes the owner of that Original Story

### IP / world owner (future)
- May own multiple related stories under a future Universe layer
- Defines shared world constraints, characters, timeline, and adaptation permissions

## 4. Narrative primitives

### Story
The top-level playable work/world in the current product. A Story is either:
- **Original** — created from scratch by a Creator.
- **Variant** — derived by a registered member from a source Story/node.

A Variant Story is independent after creation, with its own Canon and community routes, while permanently preserving where it came from.

### Node
A meaningful piece of narrative content. A node may end with one or more choices.

### Choice
A transition from one node to another.

### Branch
A route that diverges from a previous node **inside the same Story**. In product language, users should see words such as “route”, “storyline”, or “from here”, not Git jargon.

### Variant Story
An independent Story derived from a specific node in another Story. It preserves Story-level provenance but develops its own Canon from that point onward.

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
- Start another world from here
- Derived from this story

Git remains the internal design metaphor, not the product vocabulary.

## 6. Why this can be different from ordinary fan fiction

Traditional fan fiction platforms mostly organize works as independent documents.

BranchVerse preserves ancestry at **two levels**:

```text
Story derivation graph

Original Story S0
├── Variant Story S1 (derived from S0 / node 18)
│   └── Variant Story S2 (derived from S1 / node 7)
└── Variant Story S3

Node narrative graph inside each Story

Canon node
└── Community route A
    └── Community route A-2
```

This enables:
- route-tree exploration inside one Story
- attribution for community continuations
- Story-to-Story lineage
- “where did this version diverge?”
- independent Variant worlds without losing origin
- later ranking, adaptation, and model training over both route and world-level choices

## 7. Long-term personalization model

A mature system could support three layers:

1. **Canonical layer** — common story shared by everyone.
2. **Community layer** — public branches created and curated by users.
3. **Personal layer** — private branches generated or adapted to an individual user's preferences.

The key asset shifts from one immutable media file to a reusable **story world + characters + narrative constraints + route graph**.


## 8. Story creation permissions

The current permission model is intentionally asymmetric:

```text
Guest
→ read

Active member
→ read
→ publish community routes
→ continue other community routes
→ derive Variant Story when derivation is allowed

Creator
→ all member abilities
→ create Original Story from scratch
```

Creator status is therefore not required to own a Story. A member who derives a Variant Story becomes that Story's owner and maintains its Canon.

Each Story owns two separate remix policies:

- `branch_policy`: whether others may keep writing inside this Story.
- `derivation_policy`: whether the Story owner allows new independent Variant Stories.
- source-content eligibility: a community-authored node must also carry the author's explicit in-platform derivation permission before it can be used as a Variant source. Canon nodes are covered by the Story owner's policy.

The product UI should never call this “forking”, even if internal code uses that metaphor.

Remix permission is prospective: closing derivation stops new Variants but does not invalidate Variants that already exist. In-platform remix permission also does not imply external commercial rights or AI-training rights.
