import communityCss from './community.css?raw'
import { describe, expect, it } from 'vitest'

/**
 * Structural guards for the rules in docs/architecture.md.
 *
 * These are the rules that hold today only because everyone remembered them. A layering
 * violation does not fail a type check and a stylesheet leak does not fail a build, so both
 * arrive silently and are found months later. Each guard carries a second test that fails if
 * the thing it checks has quietly become empty - a guard over nothing passes for the wrong
 * reason.
 *
 * Sources are read through Vite's raw imports rather than node:fs: this is a browser project
 * with no node types, and a test that needs @types/node to compile would be the first thing
 * to break.
 */

const domainSources = Object.fromEntries(
  Object.entries(
    import.meta.glob('./domain/*.ts', { query: '?raw', import: 'default', eager: true }),
  ).map(([path, source]) => [path, source as string]),
)

const importSpecifiers = (source: string) =>
  [...source.matchAll(/from\s+'([^']+)'/g)].map((match) => match[1])

describe('architecture: the domain layer stays pure', () => {
  const shipped = Object.entries(domainSources)
    .filter(([path]) => !path.endsWith('.test.ts'))
    .map(([path, source]) => ({ name: path.replace('./domain/', ''), specifiers: importSpecifiers(source) }))

  it('imports nothing but the shared contract and its own siblings', () => {
    // Tests are excluded on purpose: they may reach anywhere. `routes.test.ts` importing
    // `../platform` is the symptom of debt 2 in docs/architecture.md, not a breach of the
    // rule the shipped code has to keep.
    const offenders = shipped.flatMap(({ name, specifiers }) =>
      specifiers
        .filter((specifier) => specifier !== '../types' && !specifier.startsWith('./'))
        .map((specifier) => `${name} -> ${specifier}`),
    )
    expect(offenders).toEqual([])
  })

  it('is checking the modules it claims to check', () => {
    expect(shipped.map((module) => module.name).sort()).toEqual([
      'dataSource.ts',
      'outbox.ts',
      'ranking.ts',
      'routes.ts',
      'storyTools.ts',
    ])
  })
})

describe('architecture: community.css cannot reach the local product', () => {
  /** Comments first: they contain commas and would be split into fake selectors. */
  const withoutComments = communityCss.replace(/\/\*[\s\S]*?\*\//g, '')

  function selectorGroups() {
    return [...withoutComments.matchAll(/(?:^|\})\s*([^{}@]+?)\s*\{/g)]
      .map((match) => match[1].trim())
      .filter(Boolean)
  }

  it('scopes every selector under .community-page', () => {
    const unscoped = selectorGroups()
      .flatMap((group) => group.split(','))
      .map((selector) => selector.trim())
      .filter((selector) => selector && !selector.includes('.community-page'))
    expect(unscoped).toEqual([])
  })

  it('is reading a stylesheet that actually has selectors', () => {
    expect(selectorGroups().length).toBeGreaterThan(50)
  })
})
