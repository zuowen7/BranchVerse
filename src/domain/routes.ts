import type { StoryNode } from '../types'

/** Retain graph connections; only derive the metadata of each independent route. */
export function normalizeRoutes(nodes: StoryNode[], strict = true): StoryNode[] {
  const nodeMap = new Map<string, StoryNode>()
  for (const node of nodes) {
    if (nodeMap.has(node.id) && strict) throw new Error(`重复节点 ID：${node.id}`)
    nodeMap.set(node.id, node)
  }
  const depths = new Map<string, number>()
  const visiting = new Set<string>()
  const sourceId = (node: StoryNode) => node.parentId

  function depth(node: StoryNode): number {
    const cached = depths.get(node.id)
    if (cached !== undefined) return cached
    if (node.kind === 'canon') return 0
    if (visiting.has(node.id)) throw new Error(`路线来源存在循环：${node.id}`)
    visiting.add(node.id)
    try {
      const id = sourceId(node)
      const parent = id ? nodeMap.get(id) : undefined
      if (!parent) throw new Error(`路线来源不存在：${id ?? node.id}`)
      if (parent.storyId && node.storyId && parent.storyId !== node.storyId) {
        throw new Error(`路线来源属于其他故事：${node.id}`)
      }
      const result = depth(parent) + 1
      depths.set(node.id, result)
      return result
    } finally {
      visiting.delete(node.id)
    }
  }

  return nodes.map((node) => {
    if (node.kind === 'canon') return { ...node, provenance: undefined }
    try {
      const routeDepth = depth(node)
      const parent = nodeMap.get(sourceId(node)!)!
      return {
        ...node,
        provenance: {
          branchedFromNodeId: parent.id,
          branchedFromAuthorId: parent.authorId,
          branchedFromBranchRootId: parent.kind === 'canon' ? undefined : parent.id,
          branchRootId: node.id,
          depth: routeDepth,
        },
      }
    } catch (error) {
      if (strict) throw error
      // A damaged legacy component remains available for export and repair.
      return { ...node }
    }
  })
}

export function assertReadingGraph(nodes: StoryNode[]): void {
  const nodeMap = new Map(nodes.map((node) => [node.id, node]))
  for (const node of nodes) {
    const seen = new Set<string>([node.id])
    let cursor = node
    while (cursor.parentId) {
      if (seen.has(cursor.parentId)) throw new Error(`剧情连接存在循环：${node.id}`)
      const parent = nodeMap.get(cursor.parentId)
      if (!parent) throw new Error(`父节点不存在：${cursor.parentId}`)
      if (parent.storyId && node.storyId && parent.storyId !== node.storyId) throw new Error(`父节点属于其他故事：${node.id}`)
      seen.add(parent.id)
      cursor = parent
    }
  }
}

export function branchLineage(node: StoryNode, nodeMap: Map<string, StoryNode>): StoryNode[] {
  const lineage: StoryNode[] = []
  let cursor: StoryNode | undefined = node
  const seen = new Set<string>([node.id])

  while (cursor?.parentId) {
    const parent = nodeMap.get(cursor.parentId)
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
