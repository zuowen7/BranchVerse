import type { StoryMeta, StoryNode, StoryProject, ValidationIssue } from './types'
import { assertReadingGraph, normalizeRoutes } from './domain/routes'

export function validateStory(meta: StoryMeta, nodes: StoryNode[]): ValidationIssue[] {
  const issues: ValidationIssue[] = []
  const ids = new Set<string>()
  const nodeMap = new Map(nodes.map((node) => [node.id, node]))
  try {
    assertReadingGraph(nodes)
    normalizeRoutes(nodes)
  } catch (error) {
    issues.push({ level: 'error', code: 'invalid-graph', message: error instanceof Error ? error.message : '故事连接无效' })
  }

  for (const node of nodes) {
    if (ids.has(node.id)) {
      issues.push({ level: 'error', code: 'duplicate-id', message: `重复节点 ID：${node.id}`, nodeId: node.id })
    }
    ids.add(node.id)

    if (!node.title.trim()) {
      issues.push({ level: 'error', code: 'missing-title', message: '节点缺少标题', nodeId: node.id })
    }
    if (!node.body.trim()) {
      issues.push({ level: 'error', code: 'missing-body', message: '节点缺少正文', nodeId: node.id })
    }
    if (node.parentId && !nodeMap.has(node.parentId)) {
      issues.push({
        level: 'error',
        code: 'missing-parent',
        message: `父节点不存在：${node.parentId}`,
        nodeId: node.id,
      })
    }
    if (node.storyId && node.storyId !== meta.id) {
      issues.push({
        level: 'warning',
        code: 'story-mismatch',
        message: `节点属于其他故事：${node.storyId}`,
        nodeId: node.id,
      })
    }
    if (
      node.provenance &&
      node.parentId &&
      node.provenance.branchedFromNodeId !== node.parentId
    ) {
      issues.push({
        level: 'warning',
        code: 'provenance-mismatch',
        message: '分支来源与剧情父节点不一致',
        nodeId: node.id,
      })
    }
  }

  if (!nodeMap.has(meta.rootId)) {
    issues.push({ level: 'error', code: 'missing-root', message: `根节点不存在：${meta.rootId}` })
  }

  const childCount = new Map<string, number>()
  for (const node of nodes) {
    if (node.parentId) childCount.set(node.parentId, (childCount.get(node.parentId) ?? 0) + 1)
  }

  for (const node of nodes) {
    const children = childCount.get(node.id) ?? 0
    if (children === 0 && !node.ending) {
      issues.push({
        level: 'warning',
        code: 'open-end',
        message: '这个节点没有后续，也没有标记为结局',
        nodeId: node.id,
      })
    }
    if (node.body.length > 1000) {
      issues.push({
        level: 'info',
        code: 'long-node',
        message: `正文较长（${node.body.length} 字符），可以考虑拆成多个节奏节点`,
        nodeId: node.id,
      })
    }
    if (node.kind !== 'canon' && !node.authorId) {
      issues.push({
        level: 'info',
        code: 'missing-author-id',
        message: '社区路线没有稳定作者 ID，后端化前建议补齐',
        nodeId: node.id,
      })
    }
  }

  const visited = new Set<string>()
  const stack = [meta.rootId]
  while (stack.length) {
    const id = stack.pop()!
    if (visited.has(id) || !nodeMap.has(id)) continue
    visited.add(id)
    for (const node of nodes) {
      if (node.parentId === id) stack.push(node.id)
    }
  }

  for (const node of nodes) {
    if (!visited.has(node.id)) {
      issues.push({ level: 'warning', code: 'unreachable', message: '节点无法从主入口到达', nodeId: node.id })
    }
  }

  return issues
}

export function createProject(meta: StoryMeta, nodes: StoryNode[]): StoryProject {
  return {
    schema: 'branchverse.story',
    version: 1,
    exportedAt: new Date().toISOString(),
    meta,
    nodes,
  }
}

export function parseProject(raw: string): StoryProject {
  const parsed = JSON.parse(raw) as Partial<StoryProject>
  if (parsed.schema !== 'branchverse.story' || parsed.version !== 1) {
    throw new Error('不是受支持的 BranchVerse 故事文件')
  }
  if (!parsed.meta || !Array.isArray(parsed.nodes)) {
    throw new Error('故事文件结构不完整')
  }
  const meta = parsed.meta
  if (typeof meta.id !== 'string' || typeof meta.rootId !== 'string' || typeof meta.title !== 'string' ||
      typeof meta.description !== 'string' || !Array.isArray(meta.tags)) throw new Error('故事文件信息不完整')
  const nodes = parsed.nodes.map((value) => {
    if (!value || typeof value !== 'object') throw new Error('故事节点结构不完整')
    const node = value as StoryNode
    if (typeof node.id !== 'string' || typeof node.title !== 'string' || typeof node.body !== 'string' ||
        typeof node.choiceLabel !== 'string' || typeof node.author !== 'string' ||
        (node.parentId !== null && typeof node.parentId !== 'string') ||
        !['canon', 'community', 'personal'].includes(node.kind)) throw new Error('故事节点结构不完整')
    if (node.storyId && node.storyId !== meta.id) throw new Error(`节点属于其他故事：${node.id}`)
    return { ...node, storyId: meta.id }
  })
  if (!nodes.some((node) => node.id === meta.rootId)) throw new Error('故事入口不存在')
  assertReadingGraph(nodes)
  return { ...parsed, meta, nodes: normalizeRoutes(nodes) } as StoryProject
}
