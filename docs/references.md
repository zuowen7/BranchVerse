# Open-source references

BranchVerse is not a fork of any project below. This document records product/architecture patterns we studied so that future contributors can separate **ideas we learned from** from **code we actually own**.

## ink / Inky

- Repositories: https://github.com/inkle/ink and https://github.com/inkle/inky
- License: MIT
- Useful patterns:
  - keep the narrative model/runtime separate from the editor UI;
  - “play as you write” — editing and testing should be one short loop;
  - surface story problems while authoring instead of waiting until export;
  - portable story data that can be rendered by different front ends.

BranchVerse v0.2 borrows these workflow ideas through its creator workbench, story checks, saved reading state, and JSON story schema. No source code was copied.

## Twine

- Repository: https://github.com/klembot/twinejs
- License: GPL-3.0
- Useful patterns:
  - a story is easier to reason about when passages are visible spatially;
  - creators should be able to jump into/play from a node;
  - the visual map is an authoring tool, not only a debugging artifact.

Because Twine is GPL-3.0, BranchVerse currently treats it as product inspiration only. No Twine source code is incorporated.

## Monologue

- Repository: https://github.com/monologue-tool/monologue
- License: MIT
- Useful patterns:
  - graph-based narrative editing;
  - in-editor testing from a selected node;
  - engine-agnostic JSON as an interchange format;
  - keep content metadata near the narrative node.

BranchVerse v0.2 adds an interactive graph, start-from-node behavior, and portable JSON with the same broad goals, implemented independently in Vue.

## Tuesday JS

- Repository: https://github.com/Kirilllive/tuesday-js
- License: Apache-2.0
- Useful patterns:
  - browser-first visual novel creation and playback;
  - no-install onboarding;
  - use standard web media capabilities instead of requiring a heavyweight game engine.

BranchVerse keeps the MVP entirely browser-based. Rich media is planned after the text/branching loop is validated.

## Go Flow

- Repository: https://github.com/goflowspace/goflow
- License: AGPL-3.0
- Useful patterns:
  - an infinite-canvas story graph;
  - a structured knowledge base for characters/locations/lore;
  - export adapters to multiple engines;
  - optional AI co-authoring rather than making AI mandatory for playback.

Go Flow is AGPL-3.0, so BranchVerse currently uses these only as roadmap references. No Go Flow source code is incorporated.

## License rule for future contributors

Before copying or adapting source code from another project, check its license and document the provenance. Feature ideas and interaction patterns can be reimplemented independently; source code should only be reused when the license is compatible and attribution/notice obligations are satisfied.
