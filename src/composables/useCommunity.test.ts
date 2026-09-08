import { describe, expect, it, vi } from 'vitest'
import { useCommunity } from './useCommunity'
import { ApiError } from '../communityApi'
import type { StoryDataSource } from '../domain/dataSource'
import type { CreatorProfile, StoryMeta, StoryNode } from '../types'

const account: CreatorProfile = { id: 'reader', handle: 'reader', displayName: 'Reader', bio: '', joinedAt: '' }
const story: StoryMeta = { id: 'world', rootId: 'root', title: 'World', subtitle: '', description: '', tags: [] }
const root: StoryNode = { id: 'root', storyId: 'world', parentId: null, title: 'Root', choiceLabel: '', body: 'Body', author: 'Owner', kind: 'canon', likes: 2, createdAt: '', viewerHasLiked: false }
const child: StoryNode = { ...root, id: 'child', parentId: 'root', title: 'Child' }
const published: StoryNode = { ...child, id: 'published', parentId: 'child', title: 'New route', kind: 'community' }

function setup(loggedIn = false) {
  const all = new Map([root, child, published].map(node => [node.id, node]))
  const source = {
    listStories: vi.fn(async () => [story]), getStory: vi.fn(async () => story),
    getNode: vi.fn(async (_storyId: string, id: string) => ({ ...all.get(id)! })),
    listChoices: vi.fn(async (_storyId: string, parentId: string) => parentId === 'root' ? [{ ...child }] : []),
    getLineage: vi.fn(async (_storyId: string, id: string) => ({ node: all.get(id)!, ancestors: [], branchRoot: null })),
    publish: vi.fn<StoryDataSource['publish']>(async () => published),
    like: vi.fn(async (_storyId: string, nodeId: string, enabled: boolean) => ({ ...all.get(nodeId)!, viewerHasLiked: enabled })),
    events: vi.fn(async () => undefined),
  }
  const auth = {
    me: vi.fn(async () => { if (!loggedIn) throw new ApiError(401, 'Login required'); return account }),
    login: vi.fn(async () => account), register: vi.fn(async () => account), logout: vi.fn(async () => undefined),
  }
  let key = 0
  const app = useCommunity({ source, auth, health: async () => true, newKey: () => `key-${++key}` })
  return { app, source, auth }
}

async function reading(loggedIn = false) {
  const test = setup(loggedIn)
  await test.app.bootstrap()
  await test.app.openStory(story)
  await test.app.visit(child)
  return test
}

function fillDraft(app: ReturnType<typeof useCommunity>) {
  Object.assign(app.draft, { title: 'New route', choiceLabel: 'Continue', body: 'A new ending', ending: true })
}

describe('community reader and auth continuation', () => {
  it('navigates forward/back using current-node and direct-choice reads only', async () => {
    const { app, source } = await reading()
    expect(app.path.value).toEqual(['root', 'child'])
    await app.back()
    expect(app.currentId.value).toBe('root')
    expect(app.path.value).toEqual(['root'])
    expect(source.listStories).toHaveBeenCalledTimes(1)
    expect(source.listChoices.mock.calls.every(call => Boolean(call[1]))).toBe(true)
    await app.changeRanking('newest')
    expect(source.listChoices).toHaveBeenLastCalledWith('world', 'root', 'newest')
  })

  it('logs in and completes the original like without moving the reader or toggling off an existing like', async () => {
    const { app, source } = await reading()
    await app.toggleLike(child)
    expect(app.authOpen.value).toBe(true)
    expect(source.like).not.toHaveBeenCalled()
    source.getNode.mockResolvedValueOnce({ ...child, viewerHasLiked: true })
    await app.submitAuth()
    expect(source.like).toHaveBeenCalledWith('world', 'child', true)
    expect(app.currentId.value).toBe('child')
    expect(app.path.value).toEqual(['root', 'child'])
    expect(app.current.value?.viewerHasLiked).toBe(true)
  })

  it.each(['like', 'compose'] as const)('canceling login clears pending %s so a later login does nothing', async (action) => {
    const { app, source } = await reading()
    if (action === 'like') await app.toggleLike(child)
    else app.openComposer()
    app.cancelLogin()
    expect(app.pendingAction.value).toBeNull()
    app.requestLogin()
    await app.submitAuth()
    expect(source.like).not.toHaveBeenCalled()
    expect(app.composerOpen.value).toBe(false)
  })

  it('registers and opens the requested composer at the same reading position', async () => {
    const { app, auth } = await reading()
    app.openComposer()
    app.authMode.value = 'register'
    await app.submitAuth()
    expect(auth.register).toHaveBeenCalledTimes(1)
    expect(app.composerOpen.value).toBe(true)
    expect(app.composerContext.value?.node.id).toBe('child')
    expect(app.path.value).toEqual(['root', 'child'])
  })

  it('preserves the draft and retry key when a session expires during publishing', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new ApiError(401, 'Expired'))
    await app.publishBranch()
    expect(app.authOpen.value).toBe(true)
    expect(app.draft.body).toBe('A new ending')
    expect(app.currentId.value).toBe('child')
    await app.submitAuth()
    expect(source.publish).toHaveBeenCalledTimes(2)
    expect(source.publish.mock.calls[0]).toEqual(source.publish.mock.calls[1])
    expect(app.currentId.value).toBe('published')
    expect(app.composerOpen.value).toBe(false)
    expect(source.events.mock.calls.some(call => (call as unknown as [{ eventType: string }])[0].eventType === 'branch_publish')).toBe(false)
  })

  it('canceling an expired-session dialog retains draft but never publishes on a later login', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new ApiError(401, 'Expired'))
    await app.publishBranch()
    app.cancelLogin()
    app.requestLogin()
    await app.submitAuth()
    expect(source.publish).toHaveBeenCalledTimes(1)
    expect(app.draft.body).toBe('A new ending')
    expect(app.composerOpen.value).toBe(true)
  })

  it('reuses a key after a network failure, but uses a new key for edited content', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new TypeError('Network failure')).mockRejectedValueOnce(new TypeError('Network failure'))
    await app.publishBranch()
    await app.publishBranch()
    expect(source.publish.mock.calls[0][1]).toBe(source.publish.mock.calls[1][1])
    app.draft.body = 'Revised draft'
    await app.publishBranch()
    expect(source.publish.mock.calls[2][1]).not.toBe(source.publish.mock.calls[0][1])
  })

  it('does not republish if the node was created but the following read fails', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.getNode.mockRejectedValueOnce(new TypeError('Offline after publishing'))
    await app.publishBranch()
    await app.publishBranch()
    expect(source.publish).toHaveBeenCalledTimes(1)
    expect(app.composerOpen.value).toBe(false)
  })

  it('logout removes viewer state and requires login for further writes', async () => {
    const { app, source } = await reading(true)
    await app.toggleLike(child)
    await app.logout()
    expect(app.user.value).toBeNull()
    expect(app.current.value?.viewerHasLiked).toBe(false)
    await app.toggleLike(child)
    expect(source.like).toHaveBeenCalledTimes(1)
    expect(app.authOpen.value).toBe(true)
  })

  it('loads an unlisted story by direct link without adding it to the catalog', async () => {
    const { app, source } = setup()
    source.listStories.mockResolvedValue([])
    await app.bootstrap('?mode=community&story=world&node=child')
    expect(source.getStory).toHaveBeenCalledWith('world')
    expect(app.currentId.value).toBe('child')
    expect(app.stories.value).toEqual([])
  })
})
