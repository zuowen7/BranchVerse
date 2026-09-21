import { describe, expect, it, vi } from 'vitest'
import { useCommunity } from './useCommunity'
import type { StoryDataSource } from '../domain/dataSource'
import type { CreatorProfile, StoryMeta, StoryNode } from '../types'

/**
 * What the reader reports about their own behaviour, and nothing more.
 *
 * The funnel in `server/app/product_metrics.py` is only as good as the events that fill it, and two
 * mistakes are easy and invisible: reporting a fact the client cannot know (a publication), and
 * reporting a reader once per click so a rate stops meaning "of the readers who ...". These tests
 * pin the vocabulary at the client boundary and pin the per-node dedup of `draft_started`.
 */

const story: StoryMeta = { id: 'world', rootId: 'root', title: 'World', subtitle: '', description: '', tags: [] }
const root: StoryNode = {
  id: 'root', storyId: 'world', parentId: null, title: 'Root', choiceLabel: '', body: 'Body',
  author: '@owner', kind: 'canon', likes: 0, createdAt: '', viewerHasLiked: false,
}
const child: StoryNode = { ...root, id: 'child', parentId: 'root', title: 'Child' }
const ending: StoryNode = { ...root, id: 'end', parentId: 'child', ending: true }

const account: CreatorProfile = {
  id: 'reader', handle: 'reader', displayName: 'Reader', bio: '', joinedAt: '',
  accountState: 'active',
  capabilities: { can_like: true, can_publish_route: true, can_derive_story: true, can_create_original_story: false },
}

function setup() {
  const all = new Map([root, child, ending].map(node => [node.id, node]))
  const source = {
    listStories: vi.fn(async () => [story]),
    getStory: vi.fn(async () => story),
    getNode: vi.fn(async (_storyId: string, id: string) => ({ ...all.get(id)! })),
    listChoices: vi.fn(async (_storyId: string, parentId: string) => parentId === 'root' ? [{ ...child }] : parentId === 'child' ? [{ ...ending }] : []),
    getLineage: vi.fn(async (_storyId: string, id: string) => ({ node: all.get(id)!, ancestors: [], branchRoot: null })),
    publish: vi.fn<StoryDataSource['publish']>(async () => child),
    like: vi.fn(async () => root),
    events: vi.fn(async () => undefined),
  }
  const auth = {
    me: vi.fn(async () => account),
    login: vi.fn(async () => account), register: vi.fn(async () => account),
    requestVerification: vi.fn(async () => undefined), verify: vi.fn(async () => account),
    logout: vi.fn(async () => undefined),
  }
  let key = 0
  const app = useCommunity({
    source, auth, health: async () => true, newKey: () => `key-${++key}`,
    outbox: { load: () => [], save: () => undefined },
    drafts: { load: () => null, save: () => undefined, clear: () => undefined },
    pending: { load: () => null, save: () => undefined },
    authSignals: { announce: () => undefined, subscribe: () => () => undefined },
    now: () => new Date('2026-09-18T00:00:00.000Z'),
  })
  const reported = () => source.events.mock.calls.map(call => (call as unknown as [{ eventType: string; eventId?: string }])[0])
  return { app, source, reported }
}

async function reading() {
  const test = setup()
  await test.app.bootstrap()
  await test.app.openStory(story)
  return test
}

describe('reading events', () => {
  it('records entering the story, and gives every report its own key', async () => {
    const { reported } = await reading()

    const first = reported()
    expect(first[0].eventType).toBe('story_open')
    expect(first[1].eventType).toBe('play')
    // A key per report, so a retry of one event cannot be counted as two - and so two genuinely
    // different events can never collide on a shared key.
    const keys = first.map(event => event.eventId)
    expect(new Set(keys).size).toBe(keys.length)
    expect(keys.every(Boolean)).toBe(true)
  })

  it('separates choosing a route from deliberately stepping back', async () => {
    const test = await reading()

    await test.app.visit(child)
    await test.app.back()

    const types = test.reported().map(event => event.eventType)
    expect(types).toContain('choice_select')
    expect(types).toContain('route_backtrack')
    // `play` stays on every node the reader is shown, which is what the node-level counters read.
    expect(types.filter(type => type === 'play').length).toBeGreaterThanOrEqual(3)
  })

  it('never claims a publication succeeded, because only the server knows that', async () => {
    const test = await reading()

    await test.app.visit(child)
    test.app.openComposer()
    Object.assign(test.app.draft, { title: 'T', choiceLabel: 'C', body: 'B' })
    await test.app.publishBranch()

    expect(test.reported().some(event => event.eventType === 'branch_publish')).toBe(false)
    expect(test.reported().some(event => event.eventType === 'branch_open')).toBe(true)
  })

  it('counts the start of a draft once per node, not once per keystroke', async () => {
    const test = await reading()
    test.app.openComposer()

    test.app.draft.body = 'A'
    await Promise.resolve()
    test.app.draft.body = 'A longer opening'
    await Promise.resolve()
    test.app.draft.body = 'A longer opening still'
    await Promise.resolve()

    const starts = test.reported().filter(event => event.eventType === 'draft_started')
    expect(starts).toHaveLength(1)
  })
})
