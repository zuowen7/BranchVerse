import { describe, expect, it } from 'vitest'
import contract from '../../tests/fixtures/narrative-contract.json'
import { branchLineage, popularityScore, rankNodes } from '../platform'
import { parseProject } from '../storyTools'
import type { StoryNode } from '../types'
import { assertReadingGraph, normalizeRoutes } from './routes'

const nodes = contract.nodes as StoryNode[]
const now = new Date(contract.asOf).getTime()
const meta = { id: 'contract-story', rootId: 'station', title: 'Contract', subtitle: '', description: '', tags: [] }

describe('shared narrative contract', () => {
  it('includes the complete official reading ancestry just like API lineage', () => {
    const root = nodes[0]
    const official = { ...root, id: 'official-chapter', parentId: root.id }
    const a = { ...nodes[1], parentId: official.id }
    const normalized = normalizeRoutes([root, official, a])
    expect(branchLineage(normalized[2], new Map(normalized.map(node => [node.id, node]))).map(node => node.id)).toEqual([root.id, official.id])
  })

  it('gives every created route its own root while keeping original source, author, and content', () => {
    const old = nodes.map((node) => node.id === 'route-b'
      ? { ...node, provenance: { ...node.provenance!, branchedFromNodeId: 'station', branchRootId: 'route-a', depth: 9 } }
      : node)
    const normalized = normalizeRoutes(old)
    expect(normalized).toEqual(nodes)
    expect(old[2].provenance?.branchRootId).toBe('route-a')
    expect(branchLineage(normalized[2], new Map(normalized.map((node) => [node.id, node]))).map((node) => node.id)).toEqual(['station', 'route-a'])
  })

  it('matches server hot scores and all three rankings at the same clock time', () => {
    for (const [index, node] of nodes.entries()) {
      expect(popularityScore(node, [], {}, now)).toBeCloseTo(contract.nodes[index].expectedHotScore, 3)
    }
    expect(rankNodes(nodes, 'hot', [], {}, now).map((node) => node.id)).toEqual(contract.expectedOrder.hot)
    expect(rankNodes(nodes, 'newest', [], {}, now).map((node) => node.id)).toEqual(contract.expectedOrder.newest)
    expect(rankNodes(nodes, 'canon', [], {}, now).map((node) => node.id)).toEqual(contract.expectedOrder.canon)
  })

  it('uses ascending IDs when ranking scores or timestamps are tied', () => {
    const tied = ['b', 'A', 'a'].map((id) => ({ ...nodes[0], id }))
    for (const ranking of ['hot', 'newest', 'canon'] as const) {
      expect(rankNodes(tied, ranking, [], {}, now).map((node) => node.id)).toEqual(['A', 'a', 'b'])
    }
    const dates = [
      { ...nodes[0], id: 'z', createdAt: '2026-09-08T08:00:00+08:00' },
      { ...nodes[0], id: 'a', createdAt: '2026-09-08T00:00:00Z' },
      { ...nodes[0], id: 'invalid', createdAt: 'invalid' },
    ]
    expect(rankNodes(dates, 'newest', [], {}, now).map((node) => node.id)).toEqual(['a', 'z', 'invalid'])
  })

  it('normalizes a v1 project without changing node IDs, parent connections or prose', () => {
    const legacy = nodes.map(({ provenance: _provenance, ...node }) => node)
    const project = parseProject(JSON.stringify({ schema: 'branchverse.story', version: 1, exportedAt: contract.asOf, meta, nodes: legacy }))
    expect(project.nodes).toEqual(nodes)
  })

  it('rejects cyclic and broken imported graphs without looping or dropping nodes', () => {
    const cyclic = nodes.map((node) => node.id === 'route-a' ? {
      ...node, parentId: 'route-b', provenance: { ...node.provenance!, branchedFromNodeId: 'route-b' },
    } : node)
    expect(() => assertReadingGraph(cyclic)).toThrow('循环')
    expect(() => normalizeRoutes(cyclic)).toThrow('循环')
    expect(normalizeRoutes(cyclic, false)).toHaveLength(3)
    const broken = nodes.map((node) => node.id === 'route-b' ? { ...node, parentId: 'missing' } : node)
    expect(() => parseProject(JSON.stringify({ schema: 'branchverse.story', version: 1, meta, nodes: broken }))).toThrow('父节点不存在')
  })
})
