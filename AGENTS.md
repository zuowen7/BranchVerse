# Agent Instructions

## Product intent
Build the smallest playable prototype of BranchVerse: a mobile-first interactive story platform where users can explore routes and create a new route from a narrative node.

## Guardrails
- Do not add AI video generation in MVP.
- Do not use literal Git repositories/commits as the story persistence layer.
- Prefer simple, understandable data structures.
- Keep the reader experience primary; authoring is secondary.
- Avoid premature backend complexity.

## MVP stack
Prefer Vue 3 + TypeScript + Vite. Use static JSON/localStorage first unless a backend is required by the current issue.

## Product vocabulary
User-facing UI should avoid Git jargon. Use “route”, “storyline”, “create from here”, “official route”, and “community route”.
