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
  /**
   * What the reader did, from the browser's own point of view.
   *
   * `branch_publish` is deliberately absent: that a publication succeeded is a server fact, and a
   * client that could report it could rank its own story (docs/architecture.md §9). The names match
   * the server's `ClientEventType`, which is the wire contract.
   */
  eventType: 'play' | 'complete' | 'branch_open' | 'choice_select' | 'story_open' | 'draft_started' | 'route_backtrack'
  sessionId?: string
  /** The client's own dedup key, so a retried report cannot be counted twice. */
  eventId?: string
}

/** Both adapters expose story language; API field names and local counters stay inside them. */
export interface StoryDataSource {
  listStories(): MaybePromise<StoryMeta[]>
  getNode(storyId: string, nodeId: string): MaybePromise<StoryNode>
  listChoices(storyId: string, parentId: string, ranking: RankingMode): MaybePromise<StoryNode[]>
  getLineage(storyId: string, nodeId: string): MaybePromise<StoryLineage>
  getReader?(storyId: string, nodeId: string, ranking: RankingMode): MaybePromise<{ story: StoryMeta; node: StoryNode; choices: StoryNode[]; origin: StoryLineage }>
  publish(input: PublishRoute, idempotencyKey?: string): MaybePromise<StoryNode>
  like(storyId: string, nodeId: string, enabled: boolean): MaybePromise<StoryNode>
  events(input: ReadingEvent): MaybePromise<void>
}
