> **Historical document.** This describes the original prototype scope and is retained for context. It is not the current architecture or implementation plan. See `docs/architecture.md`, `docs/architecture-evolution.md`, and the v0.10-v0.12 plans.

# MVP Scope

## Goal

Validate one behavior:

> Users understand and enjoy branching a story from a specific narrative node, then playing and sharing the resulting route.

Do not validate AI video, monetization, or a full social network yet.

## Must-have

### 1. Story reader
- Mobile-first layout
- Text-first content
- One demo story
- Previous / next navigation

### 2. Narrative choices
- A node can expose multiple choices
- Selecting a choice enters another route
- Current route is visible to the user

### 3. Create from here
At any supported node, show:

`+ Create a different route`

Two creation modes:
- Write it myself
- AI-assisted draft (can be mocked or disabled in the very first prototype)

### 4. Publish a route
Minimal fields:
- title
- short description
- content
- parent node
- author

### 5. Community routes
At a branch point, show existing alternatives ranked by a simple score.

Example:

```text
Other routes from this point

1. She never boarded the train      2.1k plays
2. He arrived before departure        830 plays
3. Ten years later                     416 plays
```

### 6. Branch tree
A simple graph/tree view showing ancestry and popular descendants.

## Explicitly out of scope

- AI image/video generation
- Real-time multiplayer editing
- Complex Git-compatible storage
- Route merging
- Creator revenue sharing
- Large-scale copyright/licensing systems
- Advanced recommendation models
- Voice acting
- Character-consistency pipelines
- Native mobile apps

## Suggested technical direction

Use a normal application data model first. Do not literally use Git as the story database.

For a prototype:

- Frontend: Vue 3 + TypeScript + Vite
- Styling: Tailwind CSS or simple CSS
- State: Pinia
- Backend: Supabase / lightweight API later
- Prototype storage: static JSON or localStorage

Minimal node schema:

```ts
interface StoryNode {
  id: string
  storyId: string
  parentId: string | null
  authorId: string
  title?: string
  content: string
  routeType: 'canon' | 'community' | 'personal'
  choices: Array<{
    label: string
    targetNodeId: string
  }>
  createdAt: string
}
```

## Success criteria for the first test

A small test group should be able to:

1. Open the demo without explanation.
2. Understand that choices lead to different routes.
3. Find “Create from here”.
4. Create or understand how to create an alternate route.
5. Navigate back and try another branch.
6. Explain the product in one sentence afterwards.

The strongest signal is not raw time-on-site; it is users voluntarily exploring multiple routes or wanting to create another one.
