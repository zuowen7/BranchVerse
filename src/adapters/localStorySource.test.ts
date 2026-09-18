// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import contract from '../../tests/fixtures/narrative-contract.json'
import { seedStories } from '../data/catalog'
import { loadState, saveState, stateLoadWarning } from '../storage'
import { createProject } from '../domain/storyTools'
import type { StoryNode } from '../types'
import { createLocalStorySource } from './localStorySource'

const v4 = 'branchverse:mvp:v4'
const legacyNodes = contract.nodes.slice(1).map((node) => ({ ...node, storyId: 'last-train', provenance: { ...node.provenance!, branchRootId: 'route-a', depth: 8 } }))
const progress = { storyId: 'last-train', currentNodeId: 'route-b', path: ['station', 'route-a', 'route-b'], updatedAt: contract.asOf }

beforeEach(() => { vi.restoreAllMocks(); localStorage.clear() })

describe('local storage upgrades and source', () => {
  it('backs up unreadable v4 before a fallback or subsequent save can overwrite it', () => {
    const unreadable = '{partial-current-data'
    localStorage.setItem(v4, unreadable)
    localStorage.setItem('branchverse:mvp:v3', JSON.stringify({ customNodes: legacyNodes, progress }))
    const state = loadState()
    saveState(state)
    const recoveries = Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index)!).filter(key => key.startsWith(`${v4}:recovery:`))
    expect(recoveries).toHaveLength(1)
    expect(localStorage.getItem(recoveries[0])).toBe(unreadable)
    expect(state.customNodes).toHaveLength(2)
  })

  it.each([1, 2, 3])('upgrades v%i without losing identities, prose, likes, counters or reading progress', (version) => {
    const key = `branchverse:mvp:v${version}`
    const raw = JSON.stringify({
      customNodes: legacyNodes, likedNodeIds: ['route-a'], signals: { 'route-a': { plays: 3, completions: 1 } },
      activeStoryId: 'last-train', rankingMode: 'new',
      ...(version === 1 ? { progress } : { progressByStory: { 'last-train': progress } }),
    })
    localStorage.setItem(key, raw)
    const state = loadState()
    expect(state.customNodes.map((node) => [node.id, node.authorId, node.body])).toEqual(legacyNodes.map((node) => [node.id, node.authorId, node.body]))
    expect(state.customNodes[1].provenance).toMatchObject({ branchRootId: 'route-b', branchedFromNodeId: 'route-a', depth: 2 })
    expect(state.progressByStory['last-train']).toEqual(progress)
    expect(state.likedNodeIds).toEqual(['route-a'])
    expect(state.signals['route-a']).toEqual({ plays: 3, completions: 1 })
    expect(state.rankingMode).toBe('newest')
    expect(localStorage.getItem(key)).toBe(raw)
    expect(localStorage.getItem(`${key}:backup`)).toBe(raw)
    expect(JSON.parse(localStorage.getItem(v4)!)).toEqual(state)
  })

  it('keeps migrated data usable and the old snapshot intact when writing v4 fails', () => {
    const raw = JSON.stringify({ customNodes: legacyNodes, progress })
    localStorage.setItem('branchverse:mvp:v3', raw)
    const original = Storage.prototype.setItem
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
      if (key === v4) throw new DOMException('Quota exceeded', 'QuotaExceededError')
      original.call(this, key, value)
    })
    const state = loadState()
    expect(state.customNodes).toHaveLength(2)
    expect(state.progressByStory['last-train']).toEqual(progress)
    expect(localStorage.getItem('branchverse:mvp:v3')).toBe(raw)
    expect(localStorage.getItem(v4)).toBeNull()
    expect(stateLoadWarning()).toContain('旧数据仍保留')
  })

  it('retains damaged graph components for repair instead of silently deleting them', () => {
    const broken = { ...legacyNodes[1], parentId: 'missing', provenance: { ...legacyNodes[1].provenance, branchedFromNodeId: 'missing' } }
    const raw = JSON.stringify({ customNodes: [broken], progress })
    localStorage.setItem('branchverse:mvp:v3', raw)
    expect(loadState().customNodes).toEqual([broken])
    expect(localStorage.getItem(v4)).toBeNull()
    expect(localStorage.getItem('branchverse:mvp:v3')).toBe(raw)
    expect(stateLoadWarning()).toContain('连接异常')
  })

  it('creates A then B with independent roots, retaining local interactions separately', () => {
    const state = loadState()
    const source = createLocalStorySource(state)
    const draft = { storyId: 'last-train', title: 'A', choiceLabel: 'Choose', body: 'A route' }
    const a = source.publish({ ...draft, parentId: 'station' })
    const b = source.publish({ ...draft, parentId: a.id, title: 'B', ending: true })
    expect(a.provenance).toMatchObject({ branchRootId: a.id, depth: 1, branchedFromNodeId: 'station' })
    expect(b.provenance).toMatchObject({ branchRootId: b.id, depth: 2, branchedFromNodeId: a.id })
    source.like('last-train', b.id, true)
    source.like('last-train', b.id, true)
    source.events({ storyId: 'last-train', nodeId: b.id, eventType: 'play' })
    source.events({ storyId: 'last-train', nodeId: b.id, eventType: 'complete' })
    expect(source.likes(b)).toBe(1)
    expect(source.signals(b)).toEqual({ plays: 1, completions: 1 })
    expect(b.likes).toBe(0)
    expect(source.getLineage('last-train', b.id).branchRoot?.id).toBe(b.id)
  })

  it('rejects invalid imports atomically and leaves other stories and progress intact on valid imports', () => {
    const state = loadState()
    state.progressByStory['last-train'] = progress
    const source = createLocalStorySource(state)
    const lunar = source.publish({ storyId: 'lunar-echo', parentId: 'lunar-signal', title: 'Lunar', choiceLabel: 'Choose', body: 'Moon route' })
    const seed = seedStories[0]
    const valid = createProject(seed.meta, [...seed.nodes, ...legacyNodes as StoryNode[]])
    const invalid = { ...valid, nodes: [...valid.nodes, { ...legacyNodes[0], id: 'broken', parentId: 'missing' }] }
    const before = JSON.stringify(state)
    expect(() => source.importProject(JSON.stringify(invalid), 'last-train')).toThrow()
    expect(JSON.stringify(state)).toBe(before)
    expect(source.importProject(JSON.stringify(valid), 'last-train')).toBe(2)
    expect(state.progressByStory['last-train']).toEqual(progress)
    expect(state.customNodes.find((node) => node.id === lunar.id)).toMatchObject({ id: lunar.id, body: lunar.body, authorId: lunar.authorId, provenance: lunar.provenance })
    expect(state.customNodes.find((node) => node.id === 'route-b')?.provenance?.branchRootId).toBe('route-b')
  })
})
