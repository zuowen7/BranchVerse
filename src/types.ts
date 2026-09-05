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

export interface SavedState {
  customNodes: StoryNode[]
  likedNodeIds: string[]
}
