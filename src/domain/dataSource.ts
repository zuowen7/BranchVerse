import type { RankingMode, StoryMeta, StoryNode } from '../types'

export type MaybePromise<T> = T | Promise<T>

export interface RouteDraft {
  title: string
  choiceLabel: string
  body: string
  ending: boolean
}

export interface PublishRoute extends Omit<RouteDraft, 'ending'> {
  storyId: string
  parentId: string
  ending?: boolean
}

export interface StoryLineage {
  node: StoryNode
  ancestors: StoryNode[]
  branchRoot: StoryNode | null
}

export interface ReadingEvent {
  storyId: string
  nodeId?: string
  eventType: 'play' | 'complete' | 'branch_open'
  sessionId?: string
}

/** Both adapters expose story language; API field names and local counters stay inside them. */
export interface StoryDataSource {
  listStories(): MaybePromise<StoryMeta[]>
  getNode(storyId: string, nodeId: string): MaybePromise<StoryNode>
  listChoices(storyId: string, parentId: string, ranking: RankingMode): MaybePromise<StoryNode[]>
  getLineage(storyId: string, nodeId: string): MaybePromise<StoryLineage>
  publish(input: PublishRoute, idempotencyKey?: string): MaybePromise<StoryNode>
  like(storyId: string, nodeId: string, enabled: boolean): MaybePromise<StoryNode>
  events(input: ReadingEvent): MaybePromise<void>
}
