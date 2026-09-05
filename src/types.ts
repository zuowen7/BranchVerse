export type RouteKind = 'canon' | 'community' | 'personal'

export interface StoryNode {
  id: string
  parentId: string | null
  title: string
  choiceLabel: string
  body: string
  author: string
  kind: RouteKind
  likes: number
  createdAt: string
  ending?: boolean
}

export interface StoryMeta {
  id: string
  title: string
  subtitle: string
  description: string
  tags: string[]
  rootId: string
}

export interface ReadingProgress {
  currentNodeId: string
  path: string[]
  updatedAt: string
}

export interface SavedState {
  customNodes: StoryNode[]
  likedNodeIds: string[]
  progress: ReadingProgress | null
}

export interface StoryProject {
  schema: 'branchverse.story'
  version: 1
  exportedAt: string
  meta: StoryMeta
  nodes: StoryNode[]
}

export type ValidationLevel = 'error' | 'warning' | 'info'

export interface ValidationIssue {
  level: ValidationLevel
  code: string
  message: string
  nodeId?: string
}
