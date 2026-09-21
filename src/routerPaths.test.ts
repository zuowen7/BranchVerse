// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { router as publicRouter } from './router'
import { parseQuery, readerPath, readerTarget, storyPath, tokenFrom } from './routerPaths'

/**
 * The public URL contract.
 *
 * These are the shapes that end up in a shared link, in an already-delivered verification mail,
 * and in the browser's back/forward history. A change here is a change to addresses the site has
 * already handed out, so each one is pinned rather than left to a component test that happens to
 * mount the right route.
 *
 * The route table is read back from `src/router.ts` rather than restated, so a route deleted from
 * production fails here instead of passing against a copy that nobody ships.
 */
const router = createRouter({ history: createMemoryHistory(), routes: publicRouter.options.routes })

describe('the route table answers every public URL the product promises', () => {
  it('resolves a story and a node deep link to the reader route', () => {
    const resolved = router.resolve('/story/last-train/read/station')
    expect(resolved.matched[0].path).toBe('/story/:storyId/read/:nodeId?')
    expect(resolved.params).toMatchObject({ storyId: 'last-train', nodeId: 'station' })
  })

  it('resolves a story without a node, so a fresh reader lands on the opening', () => {
    const resolved = router.resolve('/story/last-train')
    expect(resolved.params).toMatchObject({ storyId: 'last-train' })
    expect(resolved.params.nodeId).toBeUndefined()
  })

  it('keeps the account-flow paths addressable', () => {
    expect(router.resolve('/verify-email').matched[0].path).toBe('/verify-email')
    expect(router.resolve('/reset-password').matched[0].path).toBe('/reset-password')
  })

  it('keeps the local lab reachable without becoming the default entry', () => {
    expect(router.resolve('/lab').matched[0].path).toBe('/lab')
    expect(router.resolve('/').matched[0].path).toBe('/')
  })

  it('sends an unknown path to the fallback rather than nowhere', () => {
    expect(router.resolve('/studio/last-train').matched[0].path).toBe('/:pathMatch(.*)*')
  })
})

describe('a reader position round-trips through the URL', () => {
  it('reads a path-shaped link', () => {
    expect(readerTarget({ path: '/story/last-train/read/station' }))
      .toEqual({ storyId: 'last-train', nodeId: 'station' })
  })

  it('still reads the query shape that mail already carries', () => {
    expect(readerTarget({ path: '/', query: { story: 'last-train', node: 'station' } }))
      .toEqual({ storyId: 'last-train', nodeId: 'station' })
  })

  it('reads a raw search string, which is what bootstrap receives', () => {
    expect(readerTarget({ path: '/', query: '?story=last-train&node=station' }))
      .toEqual({ storyId: 'last-train', nodeId: 'station' })
  })

  it('prefers the path once a link has been shared in the new shape', () => {
    expect(readerTarget({ path: '/story/new/read/child', query: { story: 'old', node: 'root' } }))
      .toEqual({ storyId: 'new', nodeId: 'child' })
  })

  it('reports no position on the library', () => {
    expect(readerTarget({ path: '/', query: {} })).toEqual({ storyId: null, nodeId: null })
  })

  it('encodes ids so a shareable link cannot change meaning', () => {
    expect(readerPath('last train', 'a/b')).toBe('/story/last%20train/read/a%2Fb')
    expect(readerTarget({ path: readerPath('last train', 'a/b') }))
      .toEqual({ storyId: 'last train', nodeId: 'a/b' })
    expect(storyPath('last-train')).toBe('/story/last-train')
  })
})

describe('tokens from mail are read by name, not by position', () => {
  it('finds a verification token in the current shape', () => {
    expect(tokenFrom('?verify=abc', 'verify')).toBe('abc')
  })

  it('finds a reset token under both the current and the superseded name', () => {
    expect(tokenFrom('?reset-password=abc', 'reset-password', 'reset')).toBe('abc')
    expect(tokenFrom('?reset=abc', 'reset-password', 'reset')).toBe('abc')
  })

  it('answers null rather than an empty string when the parameter is absent', () => {
    expect(tokenFrom('?story=last-train', 'verify')).toBeNull()
    expect(tokenFrom('', 'verify')).toBeNull()
  })

  it('keeps the other parameters a link carries', () => {
    expect(parseQuery('?mode=community&verify=abc')).toEqual({ mode: 'community', verify: 'abc' })
  })
})
