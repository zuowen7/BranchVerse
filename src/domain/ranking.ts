import type {
  NodeSignals,
  RankingMode,
  StoryBundle,
  StoryNode,
} from '../types'

const LEGACY_STORY_ID = 'last-train'

export function nodeStoryId(node: StoryNode): string {
  return node.storyId ?? LEGACY_STORY_ID
}

export function storyNodes(bundle: StoryBundle, customNodes: StoryNode[]): StoryNode[] {
  return [
    ...bundle.nodes,
    ...customNodes.filter((node) => nodeStoryId(node) === bundle.meta.id),
  ]
}

export function nodeSignals(
  node: StoryNode,
  localSignals: Record<string, NodeSignals>,
): NodeSignals {
  const local = localSignals[node.id]
  return {
    plays: (node.plays ?? 0) + (local?.plays ?? 0),
    completions: (node.completions ?? 0) + (local?.completions ?? 0),
  }
}

export function popularityScore(
  node: StoryNode,
  likedNodeIds: string[],
  localSignals: Record<string, NodeSignals>,
  now = Date.now(),
): number {
  const signals = nodeSignals(node, localSignals)
  const likes = node.likes + (likedNodeIds.includes(node.id) ? 1 : 0)
  const completionRate = signals.completions / Math.max(1, signals.plays)
  const timestamp = new Date(node.createdAt).getTime()
  const ageHours = Number.isFinite(timestamp) ? Math.max(0, (now - timestamp) / 3_600_000) : 0
  return Number((likes * 4 + signals.plays * 1.2 + signals.completions * 3 + completionRate * 20 + 12 / Math.sqrt(ageHours + 4)).toFixed(3))
}

export function rankNodes(
  nodes: StoryNode[],
  mode: RankingMode,
  likedNodeIds: string[],
  localSignals: Record<string, NodeSignals>,
  now = Date.now(),
): StoryNode[] {
  return [...nodes].sort((a, b) => {
    const idOrder = a.id < b.id ? -1 : a.id > b.id ? 1 : 0
    if (mode === 'canon') {
      if (a.kind === 'canon' && b.kind !== 'canon') return -1
      if (a.kind !== 'canon' && b.kind === 'canon') return 1
      return popularityScore(b, likedNodeIds, localSignals, now) - popularityScore(a, likedNodeIds, localSignals, now) || idOrder
    }
    if (mode === 'newest') {
      return (Date.parse(b.createdAt) || 0) - (Date.parse(a.createdAt) || 0) || idOrder
    }
    return popularityScore(b, likedNodeIds, localSignals, now) - popularityScore(a, likedNodeIds, localSignals, now) || idOrder
  })
}
