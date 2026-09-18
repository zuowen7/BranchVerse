import { seedStories } from '../data/catalog'
import { assertReadingGraph, branchLineage, normalizeRoutes } from '../domain/routes'
import type { PublishRoute, ReadingEvent, StoryDataSource } from '../domain/dataSource'
import { nodeSignals, nodeStoryId, popularityScore, rankNodes, storyNodes } from '../domain/ranking'
import { clearState, createNode, loadState, saveState, stateLoadWarning } from '../storage'
import { createProject, parseProject } from '../domain/storyTools'
import type { RankingMode, SavedState, StoryNode } from '../types'

export { loadState as loadLocalState, stateLoadWarning as localStateWarning }

export function createLocalStorySource(state: SavedState) {
  function bundleFor(storyId: string) {
    const bundle = seedStories.find((item) => item.meta.id === storyId)
    if (!bundle) throw new Error('故事不存在')
    return bundle
  }

  function getAllNodes(storyId: string) {
    return normalizeRoutes(storyNodes(bundleFor(storyId), state.customNodes), false)
  }

  function getNode(storyId: string, nodeId: string) {
    const node = getAllNodes(storyId).find((item) => item.id === nodeId)
    if (!node) throw new Error('路线不存在')
    return toView(node)
  }

  function toView(node: StoryNode): StoryNode {
    return {
      ...node,
      ...nodeSignals(node, state.signals),
      likes: node.likes + (state.likedNodeIds.includes(node.id) ? 1 : 0),
      viewerHasLiked: state.likedNodeIds.includes(node.id),
      hotScore: popularityScore(node, state.likedNodeIds, state.signals),
    }
  }

  function persist() { saveState(state) }

  function importProject(raw: string, storyId: string): number {
    const project = parseProject(raw)
    if (project.meta.id !== storyId) throw new Error('故事 ID 与当前作品不一致')
    const seed = bundleFor(storyId)
    const seedIds = new Set(seed.nodes.map((node) => node.id))
    const imported = project.nodes.filter((node) => !seedIds.has(node.id))
    const merged = new Map(state.customNodes.filter((node) => nodeStoryId(node) === storyId).map((node) => [node.id, node]))
    imported.forEach((node) => merged.set(node.id, node))
    const combined = [...seed.nodes, ...merged.values()]
    assertReadingGraph(combined)
    const normalized = normalizeRoutes(combined).slice(seed.nodes.length)
    const next = [...state.customNodes.filter((node) => nodeStoryId(node) !== storyId), ...normalized]
    // Persist before changing live data so failed imports cannot partially replace routes.
    saveState({ ...state, customNodes: next })
    state.customNodes = next
    return imported.length
  }

  const source = {
    listStories: () => seedStories.map((item) => item.meta),
    getNode,
    listChoices: (storyId: string, parentId: string, ranking: RankingMode) => rankNodes(
      getAllNodes(storyId).filter((node) => node.parentId === parentId), ranking, state.likedNodeIds, state.signals,
    ).map(toView),
    getLineage(storyId: string, nodeId: string) {
      const nodes = getAllNodes(storyId).map(toView)
      const map = new Map(nodes.map((node) => [node.id, node]))
      const node = getNode(storyId, nodeId)
      return { node, ancestors: branchLineage(node, map), branchRoot: node.provenance ? map.get(node.provenance.branchRootId) ?? null : null }
    },
    publish(input: PublishRoute) {
      const node = createNode({ ...input, parent: getNode(input.storyId, input.parentId), profile: state.profile })
      node.ending = input.ending ?? false
      saveState({ ...state, customNodes: [...state.customNodes, node] })
      state.customNodes.push(node)
      return toView(node)
    },
    like(storyId: string, nodeId: string, enabled: boolean) {
      getNode(storyId, nodeId)
      state.likedNodeIds = state.likedNodeIds.filter((id) => id !== nodeId)
      if (enabled) state.likedNodeIds.push(nodeId)
      persist()
      return getNode(storyId, nodeId)
    },
    events(input: ReadingEvent) {
      if (!input.nodeId || input.eventType === 'branch_open') return
      getNode(input.storyId, input.nodeId)
      const signal = state.signals[input.nodeId] ?? { plays: 0, completions: 0 }
      if (input.eventType === 'play') signal.plays += 1
      if (input.eventType === 'complete') signal.completions += 1
      state.signals[input.nodeId] = signal
      persist()
    },
  } satisfies StoryDataSource

  return {
    ...source, bundleFor, getAllNodes, persist, importProject,
    bundles: seedStories,
    likes: (node: StoryNode) => getNode(nodeStoryId(node), node.id).likes,
    signals: (node: StoryNode) => {
      const current = getNode(nodeStoryId(node), node.id)
      return { plays: current.plays ?? 0, completions: current.completions ?? 0 }
    },
    exportProject: (storyId: string) => JSON.stringify(createProject(bundleFor(storyId).meta, getAllNodes(storyId)), null, 2),
    reset() { clearState(); Object.assign(state, loadState()) },
  }
}
