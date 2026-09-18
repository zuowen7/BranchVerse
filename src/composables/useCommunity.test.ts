import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { useCommunity, type Dependencies } from './useCommunity'
import { ApiError } from '../communityApi'
import { AUTH_SIGNAL_KEY, type AuthSignalReason } from '../authSignals'
import type { SavedDraft } from '../draftStorage'
import { createQueuedPublication, type Outbox } from '../domain/outbox'
import type { StoryDataSource } from '../domain/dataSource'
import type { CreatorProfile, PendingAction, StoryMeta, StoryNode } from '../types'

const account: CreatorProfile = {
  id: 'reader', handle: 'reader', displayName: 'Reader', bio: '', joinedAt: '',
  // What the server sends for an active member. The fixture carries it because the composable
  // takes permissions from here and nowhere else - a fake without them is a client nobody runs.
  accountState: 'active',
  capabilities: { can_like: true, can_publish_route: true, can_derive_story: true, can_create_original_story: false },
}
const story: StoryMeta = { id: 'world', rootId: 'root', title: 'World', subtitle: '', description: '', tags: [] }
const root: StoryNode = { id: 'root', storyId: 'world', parentId: null, title: 'Root', choiceLabel: '', body: 'Body', author: 'Owner', kind: 'canon', likes: 2, createdAt: '', viewerHasLiked: false }
const child: StoryNode = { ...root, id: 'child', parentId: 'root', title: 'Child' }
const published: StoryNode = { ...child, id: 'published', parentId: 'child', title: 'New route', kind: 'community' }
const fixedNow = () => new Date('2026-09-18T00:00:00.000Z')

function queuedRoute(accountId: string, key: string) {
  return createQueuedPublication({
    accountId, idempotencyKey: key, createdAt: '2026-09-18T00:00:00.000Z',
    route: { storyId: 'world', parentId: 'child', title: 'Queued route', choiceLabel: 'Board', body: 'Written offline', ending: false },
  })
}

function setup(
  loggedIn = false,
  options: {
    queued?: Outbox
    health?: () => Promise<boolean>
    draft?: SavedDraft | null
    pending?: PendingAction | null
    /** Leave the browser's own storage and signals in place instead of substituting them. */
    browser?: boolean
  } = {},
) {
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
    login: vi.fn(async () => account), register: vi.fn(async () => account),
    requestVerification: vi.fn(async () => undefined), verify: vi.fn(async () => account),
    logout: vi.fn(async () => undefined),
  }
  let key = 0
  let persisted: Outbox = options.queued ?? []
  const outboxStore = {
    load: vi.fn(() => persisted),
    save: vi.fn((next: Outbox) => { persisted = next }),
  }
  // The browser's storage, as this composable sees it: a value that outlives one instance, which
  // is what makes a reload testable at all.
  let storedDraft: SavedDraft | null = options.draft ?? null
  const drafts = {
    load: vi.fn(() => storedDraft),
    save: vi.fn((next: SavedDraft) => { storedDraft = next }),
    clear: vi.fn(() => { storedDraft = null }),
  }
  const pending = { load: vi.fn(() => options.pending ?? null), save: vi.fn() }
  // Every tab listening on this account, and the way a test becomes one of them.
  const signalHandlers: ((reason: AuthSignalReason) => void)[] = []
  const authSignals = {
    announce: vi.fn(),
    subscribe: vi.fn((handler: (reason: AuthSignalReason) => void) => {
      signalHandlers.push(handler)
      return () => { signalHandlers.splice(signalHandlers.indexOf(handler), 1) }
    }),
  }
  const app = useCommunity({
    source, auth, health: options.health ?? (async () => true), newKey: () => `key-${++key}`,
    outbox: outboxStore, now: fixedNow,
    ...(options.browser ? {} : { drafts, pending, authSignals }),
  })
  return {
    app, source, auth, drafts, pending, authSignals,
    persisted: () => persisted,
    savedDraft: () => storedDraft,
    signal: (reason: AuthSignalReason) => signalHandlers.forEach(handler => handler(reason)),
  }
}

async function reading(loggedIn = false, options: { queued?: Outbox } = {}) {
  const test = setup(loggedIn, options)
  await test.app.bootstrap()
  await test.app.openStory(story)
  await test.app.visit(child)
  return test
}

function fillDraft(app: ReturnType<typeof useCommunity>) {
  Object.assign(app.draft, { title: 'New route', choiceLabel: 'Continue', body: 'A new ending', ending: true })
}

describe('recovering from an interruption', () => {
  it('brings back the draft and the request after a reload', async () => {
    const first = await reading()
    first.app.openComposer()
    fillDraft(first.app)
    await first.app.publishBranch()
    expect(first.savedDraft()).toMatchObject({ storyId: 'world', nodeId: 'child', body: 'A new ending' })

    // The reload: a second composable over the same browser storage, opening the same URL.
    const second = setup(false, { draft: first.savedDraft(), pending: { type: 'publish' } })
    await second.app.bootstrap('?story=world&node=child')

    expect(second.app.composerOpen.value).toBe(true)
    expect(second.app.draft.body).toBe('A new ending')
    expect(second.app.pendingAction.value).toEqual({ type: 'publish' })
    // The reload does not redo it: publishing is something the reader asks for again, or confirms.
    expect(second.source.publish).not.toHaveBeenCalled()
  })

  it('leaves a draft alone when the reload lands on a different node', async () => {
    const first = await reading()
    first.app.openComposer()
    fillDraft(first.app)

    const second = setup(false, { draft: first.savedDraft() })
    await second.app.bootstrap('?story=world&node=root')

    expect(second.app.composerOpen.value).toBe(false)
    expect(second.app.draft.body).toBe('')
  })

  it('resumes once when another tab announces and this window is focused as well', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue({
      ...account, email: 'reader@example.com', emailVerified: false,
      accountState: 'verification-pending',
      capabilities: { can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false },
    })
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()
    test.auth.me.mockResolvedValue(account)

    // Two triggers in the same breath, which is what a real confirmation produces: the other tab
    // broadcasts, and this window is focused by the reader coming back to it.
    test.signal('signal')
    test.signal('focus')
    await vi.waitFor(() => expect(test.source.publish).toHaveBeenCalledTimes(1))

    // And a third arrival later must still not publish the same route twice.
    test.signal('signal')
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(test.source.publish).toHaveBeenCalledTimes(1)
    expect(test.authSignals.announce).not.toHaveBeenCalled()
  })

  it('does not ask the server on focus alone when nothing is waiting to be learned', async () => {
    const test = await reading(true)
    const asked = test.auth.me.mock.calls.length

    test.signal('focus')
    await new Promise(resolve => setTimeout(resolve, 0))

    expect(test.auth.me.mock.calls.length).toBe(asked)
  })

  it('asks again on focus while the account is waiting for a link', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue({
      ...account, email: 'reader@example.com', emailVerified: false,
      accountState: 'verification-pending',
      capabilities: { can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false },
    })
    test.app.requestLogin()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()
    const asked = test.auth.me.mock.calls.length
    test.auth.me.mockResolvedValue(account)

    test.signal('focus')
    await vi.waitFor(() => expect(test.auth.me.mock.calls.length).toBe(asked + 1))

    expect(test.app.accountState.value).toBe('active')
  })

  it('tells the other tabs when this one confirms an address', async () => {
    const test = await reading(true)

    await test.app.verifyEmailToken('a-token')

    expect(test.authSignals.announce).toHaveBeenCalledTimes(1)
  })

  it('forgets the draft once it has been published', async () => {
    const test = await reading(true)
    test.app.openComposer()
    fillDraft(test.app)

    await test.app.publishBranch()

    expect(test.drafts.clear).toHaveBeenCalled()
    expect(test.savedDraft()).toBeNull()
  })
})

describe('with the real browser storage', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
  })

  async function browserReading(loggedIn = false) {
    const test = setup(loggedIn, { browser: true })
    await test.app.bootstrap()
    await test.app.openStory(story)
    await test.app.visit(child)
    return test
  }

  const waiting: CreatorProfile = {
    ...account, email: 'reader@example.com', emailVerified: false,
    accountState: 'verification-pending',
    capabilities: { can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false },
  }

  /** A guest writes, presses publish, and registers rather than signing in. */
  async function interrupted() {
    const test = await browserReading()
    test.auth.register.mockResolvedValue(waiting)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()
    return test
  }

  it('leaves the draft and the request in the browser, not only in memory', async () => {
    const test = await interrupted()

    expect(test.app.authView.value).toBe('verify-email')
    expect(JSON.parse(sessionStorage.getItem('branchverse:composer:draft:v1')!)).toMatchObject({
      storyId: 'world', nodeId: 'child', title: 'New route', body: 'A new ending',
    })
    expect(JSON.parse(sessionStorage.getItem('branchverse:pending-action:v1')!)).toEqual({ type: 'publish' })
    // And nothing landed in the storage that outlives the tab.
    expect(localStorage.getItem('branchverse:pending-action:v1')).toBeNull()
  })

  it('picks both of them up again in a second instance, which is what a reload is', async () => {
    await interrupted()

    const reloaded = setup(false, { browser: true })
    await reloaded.app.bootstrap('?story=world&node=child')

    expect(reloaded.app.composerOpen.value).toBe(true)
    expect(reloaded.app.draft.body).toBe('A new ending')
    expect(reloaded.app.draft.choiceLabel).toBe('Continue')
    expect(reloaded.app.pendingAction.value).toEqual({ type: 'publish' })
  })

  it('releases the held route when the other tab really announces it, exactly once', async () => {
    const test = await interrupted()
    test.auth.me.mockResolvedValue(account)

    // A real storage event: what a browser without BroadcastChannel delivers, and what this suite
    // can deliver through the same code path the app listens on.
    window.dispatchEvent(new StorageEvent('storage', { key: AUTH_SIGNAL_KEY }))
    await vi.waitFor(() => expect(test.source.publish).toHaveBeenCalledTimes(1))

    expect(sessionStorage.getItem('branchverse:pending-action:v1')).toBeNull()
    expect(test.app.authOpen.value).toBe(false)

    // A second announcement finds nothing to release, in memory or in the browser.
    window.dispatchEvent(new StorageEvent('storage', { key: AUTH_SIGNAL_KEY }))
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(test.source.publish).toHaveBeenCalledTimes(1)
  })

  it('asks the server on focus while waiting, which is how another device is noticed', async () => {
    const test = await interrupted()
    const asked = test.auth.me.mock.calls.length
    test.auth.me.mockResolvedValue(account)

    window.dispatchEvent(new Event('focus'))
    await vi.waitFor(() => expect(test.source.publish).toHaveBeenCalledTimes(1))

    expect(test.auth.me.mock.calls.length).toBe(asked + 1)
    expect(test.app.accountState.value).toBe('active')
  })
})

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

  it('canceling login clears the pending action so a later login does nothing', async () => {
    const { app, source } = await reading()
    await app.toggleLike(child)
    app.cancelLogin()
    expect(app.pendingAction.value).toBeNull()
    app.requestLogin()
    await app.submitAuth()
    expect(source.like).not.toHaveBeenCalled()
  })

  it('lets a guest write a draft, and asks for an account only at publish', async () => {
    const { app, source } = await reading()
    app.openComposer()
    fillDraft(app)

    await app.publishBranch()

    expect(app.user.value).toBeNull()
    expect(app.composerOpen.value).toBe(true)
    expect(app.pendingAction.value).toEqual({ type: 'publish' })
    expect(app.authOpen.value).toBe(true)
    expect(source.publish).not.toHaveBeenCalled()
  })

  it('signs in with whatever the reader typed, and leaves the choice of credential to the server', async () => {
    const { app, auth } = await reading()
    app.requestLogin()
    Object.assign(app.authDraft, { identifier: '  reader@example.com  ', password: 'a-long-password' })

    await app.submitAuth()

    expect(auth.login).toHaveBeenCalledWith({ identifier: 'reader@example.com', password: 'a-long-password' })
  })

  it('reports the state and capabilities the server sent, not one worked out from the address', async () => {
    const test = setup(false)
    test.auth.me.mockResolvedValue({
      ...account, email: 'reader@example.com', emailVerified: false,
      accountState: 'verification-pending',
      capabilities: { can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false },
    })

    await test.app.bootstrap()

    expect(test.app.accountState.value).toBe('verification-pending')
    expect(test.app.capabilities.value).toEqual({
      can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false,
    })
  })

  it('gives a guest the empty capability set rather than a guess about one', async () => {
    const test = setup(false)

    await test.app.bootstrap()

    expect(test.app.accountState.value).toBe('guest')
    expect(Object.values(test.app.capabilities.value).some(Boolean)).toBe(false)
  })

  it('registers and opens the requested composer at the same reading position', async () => {
    const { app, auth } = await reading()
    app.openComposer()
    app.authView.value = 'register'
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

describe('publication outbox', () => {
  it('keeps a network-failed route and publishes it on a later load under the same key', async () => {
    const { app, source, persisted } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new TypeError('Network failure'))
    await app.publishBranch()

    expect(app.queued.value).toHaveLength(1)
    const key = app.queued.value[0].idempotencyKey
    expect(app.message.value).toContain('待发布')
    // The composer still holds the draft, so a manual retry stays available too.
    expect(app.draft.body).toBe('A new ending')
    expect(app.composerOpen.value).toBe(true)

    // A reload is a fresh composable reading the persisted queue.
    const reloaded = setup(true, { queued: persisted() })
    await reloaded.app.bootstrap()
    expect(reloaded.source.publish).toHaveBeenCalledTimes(1)
    expect(reloaded.source.publish.mock.calls[0][1]).toBe(key)
    expect(reloaded.app.queued.value).toEqual([])
    expect(reloaded.app.message.value).toContain('已自动发布')
  })

  it('holds a route belonging to another account instead of publishing it', async () => {
    const test = setup(true, { queued: [queuedRoute('someone-else', 'theirs')] })
    await test.app.bootstrap()
    expect(test.source.publish).not.toHaveBeenCalled()
    expect(test.app.queued.value).toHaveLength(1)
    expect(test.app.heldBack.value).toHaveLength(1)
  })

  it('holds everything while signed out, then publishes once the session exists', async () => {
    const guest = setup(false, { queued: [queuedRoute('reader', 'mine')] })
    await guest.app.bootstrap()
    expect(guest.source.publish).not.toHaveBeenCalled()
    expect(guest.app.heldBack.value).toHaveLength(1)

    guest.app.requestLogin()
    await guest.app.submitAuth()
    expect(guest.source.publish).toHaveBeenCalledTimes(1)
    expect(guest.source.publish.mock.calls[0][1]).toBe('mine')
    expect(guest.app.queued.value).toEqual([])
  })

  it('stops at an expired session without spending an attempt', async () => {
    const test = setup(true, { queued: [queuedRoute('reader', 'mine')] })
    test.source.publish.mockRejectedValueOnce(new ApiError(401, 'Expired'))
    await test.app.bootstrap()
    expect(test.app.queued.value).toHaveLength(1)
    expect(test.app.queued.value[0].attempts).toBe(0)
    expect(test.app.queued.value[0].status).toBe('pending')
  })

  it('backs off after a transient failure instead of retrying on every tick', async () => {
    const test = setup(true, { queued: [queuedRoute('reader', 'mine')] })
    test.source.publish.mockRejectedValueOnce(new TypeError('Network failure'))
    await test.app.bootstrap()
    expect(test.source.publish).toHaveBeenCalledTimes(1)
    expect(test.app.queued.value[0].attempts).toBe(1)

    // The injected clock has not moved, so the backoff window is still open.
    await test.app.flushOutbox()
    expect(test.source.publish).toHaveBeenCalledTimes(1)

    await test.app.retryQueued('mine')
    expect(test.source.publish).toHaveBeenCalledTimes(2)
    expect(test.app.queued.value).toEqual([])
  })

  it('blocks a route the server refuses, and stays quiet until the user discards it', async () => {
    const test = setup(true, { queued: [queuedRoute('reader', 'mine')] })
    test.source.publish.mockRejectedValue(new ApiError(409, 'Conflict'))
    await test.app.bootstrap()
    expect(test.app.queued.value[0].status).toBe('blocked')

    await test.app.flushOutbox()
    expect(test.source.publish).toHaveBeenCalledTimes(1)

    test.app.discardQueued('mine')
    expect(test.app.queued.value).toEqual([])
    expect(test.persisted()).toEqual([])
  })

  it('replaces the queued route when the draft is edited rather than publishing both', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new TypeError('Network failure'))
    await app.publishBranch()
    expect(app.queued.value).toHaveLength(1)

    app.draft.body = 'Revised draft'
    source.publish.mockRejectedValueOnce(new TypeError('Network failure'))
    await app.publishBranch()
    expect(app.queued.value).toHaveLength(1)
    expect(app.queued.value[0].body).toBe('Revised draft')
  })

  it('does not queue a route the server rejected outright', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new ApiError(422, '输入无效'))
    await app.publishBranch()
    expect(app.queued.value).toEqual([])
    expect(app.composerError.value).toContain('输入无效')
  })

  it('clears a queued entry once the same route finally publishes', async () => {
    const { app, source } = await reading(true)
    app.openComposer()
    fillDraft(app)
    source.publish.mockRejectedValueOnce(new TypeError('Network failure'))
    await app.publishBranch()
    expect(app.queued.value).toHaveLength(1)

    await app.publishBranch()
    expect(app.queued.value).toEqual([])
    expect(app.composerOpen.value).toBe(false)
  })
})

describe('email confirmation', () => {
  const unconfirmed: CreatorProfile = {
    ...account, email: 'reader@example.com', emailVerified: false,
    accountState: 'verification-pending',
    capabilities: { can_like: true, can_publish_route: false, can_derive_story: false, can_create_original_story: false },
  }

  function registered(profile: CreatorProfile = unconfirmed) {
    const test = setup()
    test.auth.register.mockResolvedValue(profile)
    test.auth.verify.mockResolvedValue({ ...profile, emailVerified: true })
    return test
  }

  it('carries the address through registration', async () => {
    const { app, auth } = registered()
    app.requestLogin()
    app.authView.value = 'register'
    Object.assign(app.authDraft, { handle: 'reader', displayName: 'Reader', password: 'a-long-password', email: '  reader@example.com  ' })

    await app.submitAuth()

    expect(auth.register).toHaveBeenCalledWith(expect.objectContaining({ email: 'reader@example.com' }))
    expect(app.user.value?.emailVerified).toBe(false)
  })

  it('stops at "check your inbox" instead of promising something the server will refuse', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(unconfirmed)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })

    await test.app.submitAuth()

    expect(test.app.authView.value).toBe('verify-email')
    expect(test.app.authOpen.value).toBe(true)
    // The draft, the composer and the request all survive being told to wait.
    expect(test.app.composerOpen.value).toBe(true)
    expect(test.app.draft.body).toBe('A new ending')
    expect(test.app.pendingAction.value).toEqual({ type: 'publish' })
    expect(test.source.publish).not.toHaveBeenCalled()
  })

  it('publishes the held route once the reader says the link is done and the server agrees', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(unconfirmed)
    test.auth.me.mockResolvedValue(account)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()
    expect(test.source.publish).not.toHaveBeenCalled()

    await test.app.confirmEmailDone()

    expect(test.source.publish).toHaveBeenCalledTimes(1)
    expect(test.app.pendingAction.value).toBeNull()
    expect(test.app.authOpen.value).toBe(false)
    // Published, so the composer closes and the reader is taken to what they wrote.
    expect(test.app.composerOpen.value).toBe(false)
  })

  it('lets an unconfirmed account like straight away, because liking is not publishing', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(unconfirmed)
    await test.app.toggleLike(child)
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })

    await test.app.submitAuth()

    expect(test.source.like).toHaveBeenCalledWith('world', 'child', true)
    expect(test.app.authOpen.value).toBe(false)
    expect(test.app.pendingAction.value).toBeNull()
  })

  it('says plainly when the address is still unconfirmed rather than pretending to have checked', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(unconfirmed)
    test.auth.me.mockResolvedValue(unconfirmed)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()

    await test.app.confirmEmailDone()

    expect(test.app.authView.value).toBe('verify-email')
    expect(test.app.message.value).toContain('还没看到确认')
    expect(test.source.publish).not.toHaveBeenCalled()
  })

  it('holds nothing back on a deployment that never asked for a confirmation', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(account)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })

    await test.app.submitAuth()

    expect(test.source.publish).toHaveBeenCalledTimes(1)
    expect(test.app.authOpen.value).toBe(false)
    expect(test.app.authView.value).toBe('login')
  })

  it('abandons the held action when the modal is closed, and keeps the draft', async () => {
    const test = await reading()
    test.auth.register.mockResolvedValue(unconfirmed)
    test.app.openComposer()
    fillDraft(test.app)
    await test.app.publishBranch()
    test.app.authView.value = 'register'
    Object.assign(test.app.authDraft, { handle: 'reader', password: 'a-long-password' })
    await test.app.submitAuth()

    test.app.cancelLogin()

    expect(test.app.pendingAction.value).toBeNull()
    expect(test.app.authOpen.value).toBe(false)
    // Closing the modal is "not now", not "throw away what I wrote".
    expect(test.app.composerOpen.value).toBe(true)
    expect(test.app.draft.body).toBe('A new ending')
  })

  it('sends the bot answer with the registration when a widget is configured', async () => {
    const vendor = { ready: ref(true), problem: ref(''), pending: ref(false), submit: vi.fn(), reset: vi.fn(), cancel: vi.fn() }
    const test = setup()
    test.auth.register.mockResolvedValue(unconfirmed)
    const app = useCommunity({
      source: test.source, auth: test.auth, health: async () => true, newKey: () => 'key',
      outbox: { load: () => [], save: () => undefined }, now: fixedNow,
      botCheck: vendor as unknown as Dependencies['botCheck'],
    })
    app.requestLogin()
    app.authView.value = 'register'
    Object.assign(app.authDraft, { handle: 'reader', displayName: 'Reader', password: 'a-long-password', email: 'reader@example.com' })

    await app.submitAuth()

    // The widget is shown, and registration happens only once it answers.
    expect(vendor.submit).toHaveBeenCalledTimes(1)
    expect(test.auth.register).not.toHaveBeenCalled()
    const deliver = vendor.submit.mock.calls[0][0] as (answer: unknown) => Promise<void>
    await deliver({ lot_number: 'lot', captcha_output: 'out', pass_token: 'pass', gen_time: '1' })
    expect(test.auth.register).toHaveBeenCalledWith(
      expect.objectContaining({ botCheck: { lot_number: 'lot', captcha_output: 'out', pass_token: 'pass', gen_time: '1' } }),
    )
  })

  it('throws away a spent challenge so the next attempt can succeed', async () => {
    const vendor = { ready: ref(true), problem: ref(''), pending: ref(false), submit: vi.fn(), reset: vi.fn(), cancel: vi.fn() }
    const test = setup()
    test.auth.register.mockRejectedValueOnce(new ApiError(400, '验证失败', 'BOT_CHECK_FAILED'))
    const app = useCommunity({
      source: test.source, auth: test.auth, health: async () => true, newKey: () => 'key',
      outbox: { load: () => [], save: () => undefined }, now: fixedNow,
      botCheck: vendor as unknown as Dependencies['botCheck'],
    })
    app.requestLogin()
    app.authView.value = 'register'
    Object.assign(app.authDraft, { handle: 'reader', displayName: 'Reader', password: 'a-long-password' })

    await app.submitAuth()
    const deliver = vendor.submit.mock.calls[0][0] as (answer: unknown) => Promise<void>
    await deliver(null)

    // Without this the next submission reuses a spent answer and is guaranteed to fail too,
    // which reads to the visitor as "registration is broken".
    expect(vendor.reset).toHaveBeenCalledTimes(1)
    expect(app.authError.value).toContain('验证失败')
  })

  it('does not throw away a challenge the server refused for an unrelated reason', async () => {
    const vendor = { ready: ref(true), problem: ref(''), pending: ref(false), submit: vi.fn(), reset: vi.fn(), cancel: vi.fn() }
    const test = setup()
    test.auth.register.mockRejectedValueOnce(new ApiError(409, 'handle already exists', 'REGISTER_HANDLE_TAKEN'))
    const app = useCommunity({
      source: test.source, auth: test.auth, health: async () => true, newKey: () => 'key',
      outbox: { load: () => [], save: () => undefined }, now: fixedNow,
      botCheck: vendor as unknown as Dependencies['botCheck'],
    })
    app.requestLogin()
    app.authView.value = 'register'
    Object.assign(app.authDraft, { handle: 'reader', displayName: 'Reader', password: 'a-long-password' })

    await app.submitAuth()
    await (vendor.submit.mock.calls[0][0] as (answer: unknown) => Promise<void>)(null)

    expect(vendor.reset).not.toHaveBeenCalled()
  })

  it('asks for another link and reports that it asked, not that one arrived', async () => {
    const { app, auth } = registered()
    app.user.value = unconfirmed

    await app.resendVerification()

    expect(auth.requestVerification).toHaveBeenCalledWith('reader@example.com')
    expect(app.resendState.value).toBe('sent')
    // The server answers 202 whatever the address, so promising delivery would be a lie.
    expect(app.message.value).toContain('已重新发送')
  })

  it('does not ask when the account has no address at all', async () => {
    const { app, auth } = registered()
    app.user.value = { ...account, email: null }

    await app.resendVerification()

    expect(auth.requestVerification).not.toHaveBeenCalled()
  })

  it('spends a verification link from the URL, without needing to be signed in', async () => {
    const { app, auth } = setup()
    auth.verify.mockResolvedValue({ ...unconfirmed, emailVerified: true })

    await app.bootstrap('?mode=community&verify=tok-from-mail')

    expect(auth.verify).toHaveBeenCalledWith('tok-from-mail')
    expect(app.verifyNotice.value?.kind).toBe('ok')
    // Confirming an address does not sign anyone in.
    expect(app.user.value).toBeNull()
  })

  it('refreshes the signed-in account once its own address is confirmed', async () => {
    const { app, auth } = setup()
    auth.me.mockResolvedValue(unconfirmed)
    auth.verify.mockResolvedValue({ ...unconfirmed, emailVerified: true })

    await app.bootstrap('?verify=tok-from-mail')

    expect(auth.me).toHaveBeenCalled()
    expect(auth.verify).toHaveBeenCalledWith('tok-from-mail')
    expect(app.user.value?.emailVerified).toBe(true)
    expect(app.verifyNotice.value?.text).toContain('可以发布路线')
  })

  it('shows why a link could not be spent', async () => {
    const { app, auth } = setup()
    auth.verify.mockRejectedValue(new ApiError(400, '这个链接已失效', 'VERIFY_BAD_TOKEN'))

    await app.bootstrap('?verify=stale-token')

    expect(app.verifyNotice.value?.kind).toBe('error')
    expect(app.verifyNotice.value?.text).toContain('已失效')
  })

  it('loads the catalog even when the link in the mail is bad', async () => {
    const { app, auth, source } = setup()
    auth.verify.mockRejectedValue(new ApiError(400, '这个链接已失效', 'VERIFY_BAD_TOKEN'))

    await app.bootstrap('?verify=stale-token')

    expect(source.listStories).toHaveBeenCalled()
    expect(app.busy.value).toBe(false)
  })
})
