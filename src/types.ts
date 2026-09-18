export type RouteKind = 'canon' | 'community' | 'personal'
export type RankingMode = 'hot' | 'newest' | 'canon'

export interface CreatorProfile {
  id: string
  handle: string
  displayName: string
  bio: string
  joinedAt: string
  /** Absent on accounts that predate email registration, and where the address is optional. */
  email?: string | null
  /** Whether publishing is allowed yet. False for an account waiting on a confirmation link. */
  emailVerified?: boolean
}

export interface BranchProvenance {
  branchedFromNodeId: string
  branchedFromAuthorId?: string
  branchedFromBranchRootId?: string
  branchRootId: string
  depth: number
}

export interface NodeSignals {
  plays: number
  completions: number
}

export interface StoryNode {
  id: string
  storyId?: string
  parentId: string | null
  title: string
  choiceLabel: string
  body: string
  author: string
  authorId?: string
  kind: RouteKind
  likes: number
  plays?: number
  completions?: number
  createdAt: string
  ending?: boolean
  provenance?: BranchProvenance
  viewerHasLiked?: boolean
  hotScore?: number
}

export interface StoryMeta {
  id: string
  title: string
  subtitle: string
  description: string
  tags: string[]
  rootId: string
  creator?: string
  releaseLabel?: string
  ownerId?: string
  visibility?: 'public' | 'unlisted' | 'private'
  nodeCount?: number
  communityCount?: number
  plays?: number
}

export interface StoryBundle {
  meta: StoryMeta
  nodes: StoryNode[]
}

export interface ReadingProgress {
  storyId: string
  currentNodeId: string
  path: string[]
  updatedAt: string
}

export interface SavedState {
  customNodes: StoryNode[]
  likedNodeIds: string[]
  progressByStory: Record<string, ReadingProgress>
  activeStoryId: string
  profile: CreatorProfile
  signals: Record<string, NodeSignals>
  rankingMode: RankingMode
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
