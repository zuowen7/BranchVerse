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

Reader first, because that is the surface A was chosen for. Both apps are migrated:

1. the community reader, then the community catalog, account and composer;
2. the local product's three stylesheets, which carry all of its styling - `App.vue` has no
   `<style>` block of its own.

## Settled while building it

- **Tokens are shared, rules are not.** Both apps read the palette, the serif/sans stack and
  the rule colour from `:root` in `src/style.css`. Each keeps its own rules, and the
  community selectors stay under `.community-page`, so loading its file in the local product
  changes nothing there.
- **The margin rail carries route depth.** The study's rail held a chapter number and the
  story title. A community route has depth rather than chapters, so the rail shows the depth
  and the story name.

## Open questions this does not settle

- What the route index shows when ranking changes, since the study's aside is static.
- **The three CSS-drawn illustrations are an interpretation, not the study's drawing.** The
  train cover, the lunar cover and the reading scene were layered night gradients; they are
  now faint ink on paper - rain rules, an outlined moon, a hairline skyline. The motifs
  survive but nobody has drawn them properly, and this is the part that most deserves the
  designer's eye.
- `community.css` and the local stylesheets both hide the account chrome while reading. That
  was a judgement call made from a screenshot, not from the study.
