# Interface direction: A — 纸页叙事

`design/interface-studies-01/` compares three directions against the same story, the same
choice set and the same ending structure. **BranchVerse follows direction A, the paper
narrative.**

## Why A

- **It serves the first product principle.** README's principle 1 is "Play first, create
  second", and ranking, community cards and authoring are all secondary to the reading
  itself. A leaves the prose as the only thing competing for attention; B (cinema) makes
  atmosphere compete with it, and C (library) makes other people's routes compete with it.
- **Long sessions in low light are the real use case.** A Galgame-style reader is read for
  minutes at a time, often on a phone. A warm paper ground with hairline rules holds up for
  that longer than a dark scene or a card grid.
- **It survives community-authored text.** Prose written by strangers can be four characters
  or four hundred. A layout that is mostly typography and rules does not break when a title
  is unusually short or long; fixed card grids do.

B and C are not thrown away as ideas. The station atmosphere and the route-discovery surface
are both worth borrowing later — but the reading surface is A's.

## What applying it means

The study prototypes are standalone HTML; the product is `App.vue` (local) and
`CommunityApp.vue` (community). The community app's current language is the opposite of A's:

| | Today | Direction A |
| --- | --- | --- |
| Ground | `#080a11` | `#f5f2e9` |
| Ink | `#f5f7ff` | `#282d28` |
| Accent | `#8c79ff` → `#5b95ff` gradient | `#a34935` seal red |
| Structure | 22px rounded cards, blur, shadows | hairline rules, no cards |
| Reader | one 720px column | margin rail + 620px column + aside |
| Actions | gradient fill | ink block or outline |

The tokens live in `design/interface-studies-01/paper.css` and are the reference for the
product's values: the warm ground, the single red accent, the serif reading face, and the
rule-not-card structure.

## Order of work

Reader first, because that is the surface A was chosen for:

1. the reading column, choices and lineage in `CommunityApp.vue`;
2. the catalog and account surfaces, restyled to the same tokens;
3. the composer, restyled last — authoring is secondary by principle.

`App.vue` (the local single-player product) keeps working throughout; it is migrated after
the community reader, not before.

## Open questions this does not settle

- Whether the local and community apps should share one stylesheet or keep separate ones.
- Whether the margin rail's chapter number and vertical label survive on the community
  reader, where a route has a depth rather than a chapter.
- What the route index shows when ranking changes, since the study's aside is static.
