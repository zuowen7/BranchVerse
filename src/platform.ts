import type {
  NodeSignals,
  RankingMode,
  StoryBundle,
  StoryNode,
} from './types'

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
): number {
  const signals = nodeSignals(node, localSignals)
  const likes = node.likes + (likedNodeIds.includes(node.id) ? 1 : 0)
  const completionRate = signals.plays > 0 ? signals.completions / signals.plays : 0
  const freshnessDays = Math.max(
    0,
    (Date.now() - new Date(node.createdAt).getTime()) / 86_400_000,
  )
  const freshness = Math.max(0, 14 - freshnessDays)
  return likes * 4 + Math.log10(signals.plays + 10) * 120 + completionRate * 600 + freshness * 8
}

export function rankNodes(
  nodes: StoryNode[],
  mode: RankingMode,
  likedNodeIds: string[],
  localSignals: Record<string, NodeSignals>,
): StoryNode[] {
  return [...nodes].sort((a, b) => {
    if (mode === 'canon') {
      if (a.kind === 'canon' && b.kind !== 'canon') return -1
      if (a.kind !== 'canon' && b.kind === 'canon') return 1
      return popularityScore(b, likedNodeIds, localSignals) - popularityScore(a, likedNodeIds, localSignals)
    }
    if (mode === 'new') {
      return b.createdAt.localeCompare(a.createdAt)
    }
    return popularityScore(b, likedNodeIds, localSignals) - popularityScore(a, likedNodeIds, localSignals)
  })
}

export function branchLineage(node: StoryNode, nodeMap: Map<string, StoryNode>): StoryNode[] {
  const lineage: StoryNode[] = []
  let cursor: StoryNode | undefined = node
  const seen = new Set<string>()

  while (cursor?.provenance?.branchedFromNodeId) {
    const parent = nodeMap.get(cursor.provenance.branchedFromNodeId)
    if (!parent || seen.has(parent.id)) break
    lineage.unshift(parent)
    seen.add(parent.id)
    cursor = parent
  }
  return lineage
}

export function branchDepth(node: StoryNode): number {
  return node.provenance?.depth ?? (node.kind === 'canon' ? 0 : 1)
}

export function directForkCount(node: StoryNode, nodes: StoryNode[]): number {
  return nodes.filter(
    (candidate) =>
      candidate.provenance?.branchedFromNodeId === node.id ||
      (candidate.kind !== 'canon' && candidate.parentId === node.id),
  ).length
}
