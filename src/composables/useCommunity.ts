import { computed, reactive, ref } from 'vue'
import { apiStorySource, communityAuth } from '../adapters/apiStorySource'
import { ApiError, checkCommunityApi, type BotCheckAnswer } from '../communityApi'
import type { PublishRoute, StoryDataSource, StoryLineage } from '../domain/dataSource'
import {
  classifyFailure, createQueuedPublication, heldForOtherAccounts, queuePublication,
  readyFor, recordAttempt, removePublication, revivePublication, type Outbox,
} from '../domain/outbox'
import { loadOutbox, saveOutbox } from '../outboxStorage'
import type { Capabilities, CreatorProfile, RankingMode, StoryMeta, StoryNode } from '../types'
import { createBotCheck } from './useBotCheck'
import { useComposer } from './useComposer'
import { useReader } from './useReader'

type PendingAction =
  | { type: 'like'; storyId: string; nodeId: string; enabled: boolean }
  | { type: 'compose'; storyId: string; node: StoryNode }
  | { type: 'publish' }

/** The slice of the auth adapter this composable drives, so a test can fake only what is called. */
export interface CommunityAuth {
  me(): Promise<CreatorProfile>
  login(input: { identifier: string; password: string }): Promise<CreatorProfile>
  register(input: { handle: string; password: string; displayName?: string; email?: string; botCheck?: BotCheckAnswer | null; companyWebsite?: string }): Promise<CreatorProfile>
  requestVerification(email: string): Promise<void>
  verify(token: string): Promise<CreatorProfile>
  logout(): Promise<void>
}

export interface Dependencies {
  source: StoryDataSource & { getStory(id: string): Promise<StoryMeta> }
  auth: CommunityAuth
  health: () => Promise<boolean>
  newKey: () => string
  outbox: { load: () => Outbox; save: (outbox: Outbox) => void }
  now: () => Date
  botCheck: ReturnType<typeof createBotCheck>
}

export function useCommunity(dependencies: Partial<Dependencies> = {}) {
  const { source, auth, health, newKey, outbox: outboxStore, now, botCheck } = {
    source: apiStorySource, auth: communityAuth, health: checkCommunityApi,
    newKey: () => crypto.randomUUID(), outbox: { load: loadOutbox, save: saveOutbox },
    now: () => new Date(),
    // Constructed here, while the app mounts, because the vendor requires the widget to be
    // initialized during page load to collect the behavioural data it decides on. See useBotCheck.
    botCheck: createBotCheck({ captchaId: import.meta.env.VITE_GEETEST_CAPTCHA_ID }),
    ...dependencies,
  }
  const reader = useReader()
  const user = ref<CreatorProfile | null>(null)
  // What the server says this account may do, and which state it is in. Nothing below is worked
  // out from `emailVerified`: that one boolean answers "is the address confirmed", while
  // permissions are a rule that has already outgrown it, and a second copy of a rule is a copy
  // that goes stale without saying so. A guest gets the empty set rather than a guess.
  const accountState = computed(() => user.value?.accountState ?? 'guest')
  const capabilities = computed<Capabilities>(() => user.value?.capabilities ?? {
    can_like: false, can_publish_route: false, can_derive_story: false, can_create_original_story: false,
  })
  const online = ref(false)
  const busy = ref(true)
  const navigating = ref(false)
  const composer = useComposer()
  const publishing = composer.busy
  const liking = ref(false)
  const authBusy = ref(false)
  const authOpen = ref(false)
  const authMode = ref<'login' | 'register'>('login')
  const authError = ref('')
  const message = ref('正在连接社区…')
  // `companyWebsite` is the hidden field a person cannot reach; it is only ever filled by
  // something filling every input, which is the signal. See the register form.
  // `identifier` is the login field and carries either credential; `handle` is the name being
  // created at registration. They are separate fields because they are separate questions, and
  // the mode decides which one the form asks - see CommunityApp's account form.
  const authDraft = reactive({ identifier: '', handle: '', displayName: '', email: '', password: '', companyWebsite: '' })
  const verifyNotice = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const verifying = ref(false)
  const resendState = ref<'idle' | 'sending' | 'sent'>('idle')
  const stories = ref<StoryMeta[]>([])
  const activeStory = ref<StoryMeta | null>(null)
  const current = ref<StoryNode | null>(null)
  const children = ref<StoryNode[]>([])
  const lineage = ref<StoryLineage | null>(null)
  const ranking = ref<RankingMode>('hot')
  const composerOpen = composer.open
  const composerError = composer.error
  const composerContext = composer.target
  const draft = composer.draft
  const pendingAction = ref<PendingAction | null>(null)
  const queued = ref<Outbox>(outboxStore.load())
  const heldBack = ref<Outbox>([])
  const flushing = ref(false)
  const sessionId = newKey()
  let generation = 0
  let publishAttempt: { signature: string; key: string } | null = null

  const errorText = (error: unknown) => error instanceof Error ? error.message : '操作失败，请稍后重试。'
  const failureKind = (error: unknown) => classifyFailure(error instanceof ApiError ? error.status : null)

  function persistQueued(next: Outbox) {
    queued.value = next
    heldBack.value = heldForOtherAccounts(next, user.value?.id ?? null)
    outboxStore.save(next)
  }

  function refreshHeldBack() {
    heldBack.value = heldForOtherAccounts(queued.value, user.value?.id ?? null)
  }

  function enqueueRoute(route: PublishRoute, key: string) {
    if (!user.value) return
    persistQueued(queuePublication(queued.value, createQueuedPublication({
      accountId: user.value.id, idempotencyKey: key, route, createdAt: now().toISOString(),
    })))
  }

  function dropQueued(key: string) {
    if (!queued.value.some(entry => entry.idempotencyKey === key)) return
    persistQueued(removePublication(queued.value, key))
  }

  /**
   * Send what the signed-in account still owes the server, oldest first.
   *
   * Stops on an expired session instead of burning attempts, and on a transient failure
   * instead of hammering a network that is already down; the backoff in the queue decides
   * when the next tick is allowed to try again.
   */
  async function flushOutbox() {
    if (flushing.value || !user.value) return
    const due = readyFor(queued.value, user.value.id, now().getTime())
    if (!due.length) return
    flushing.value = true
    try {
      for (const entry of due) {
        const route: PublishRoute = {
          storyId: entry.storyId, parentId: entry.parentId, title: entry.title,
          choiceLabel: entry.choiceLabel, body: entry.body, ending: entry.ending,
        }
        try {
          const created = await source.publish(route, entry.idempotencyKey)
          dropQueued(entry.idempotencyKey)
          message.value = `已自动发布共享路线：${created.title}`
        } catch (error) {
          const kind = failureKind(error)
          if (kind === 'auth') return
          persistQueued(recordAttempt(queued.value, entry.idempotencyKey, {
            at: now().toISOString(), error: errorText(error), blocked: kind === 'permanent',
          }))
          if (kind === 'transient') return
        }
      }
    } finally { flushing.value = false }
  }

  async function refreshConnectivity() {
    try { online.value = await health() } catch { online.value = false }
    if (online.value) await flushOutbox()
  }

  async function retryQueued(key: string) {
    persistQueued(revivePublication(queued.value, key))
    await flushOutbox()
  }

  function discardQueued(key: string) {
    dropQueued(key)
    message.value = '已丢弃这条待发布路线。'
  }

  function clearViewer() {
    if (current.value) current.value = { ...current.value, viewerHasLiked: false }
    children.value = children.value.map(node => ({ ...node, viewerHasLiked: false }))
  }

  function requestLogin(action: PendingAction | null = null) {
    pendingAction.value = action
    authMode.value = 'login'
    authError.value = ''
    authOpen.value = true
  }

  function cancelLogin() {
    if (authBusy.value) return
    pendingAction.value = null
    authOpen.value = false
    authError.value = ''
    authDraft.password = ''
    // An attempt nobody is waiting for any more: its answer must not arrive and submit later.
    botCheck.cancel()
  }

  function failed(error: unknown, action?: PendingAction) {
    message.value = errorText(error)
    if (error instanceof ApiError && error.status === 401) {
      user.value = null
      clearViewer()
      requestLogin(action ?? null)
      message.value = '登录已失效，请重新登录；阅读位置和草稿已保留。'
    }
  }

  async function read(storyId: string, nodeId: string) {
    const [node, choices, origin] = await Promise.all([
      source.getNode(storyId, nodeId), source.listChoices(storyId, nodeId, ranking.value), source.getLineage(storyId, nodeId),
    ])
    return { node, choices, origin }
  }

  function apply(data: Awaited<ReturnType<typeof read>>) {
    current.value = data.node
    children.value = data.choices
    lineage.value = data.origin
  }

  async function recordVisit(node: StoryNode, storyId: string) {
    try {
      await source.events({ storyId, nodeId: node.id, eventType: 'play', sessionId })
      if (node.ending) await source.events({ storyId, nodeId: node.id, eventType: 'complete', sessionId })
    } catch { /* Reading remains available when telemetry cannot be delivered. */ }
  }

  async function refreshCurrent() {
    if (!activeStory.value || !reader.currentId.value) return
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(activeStory.value.id, reader.currentId.value)
      if (token === generation) apply(data)
    } finally { if (token === generation) navigating.value = false }
  }

  async function openStory(story: StoryMeta, nodeId = story.rootId) {
    if (!nodeId) { message.value = '这个故事尚未发布开篇。'; return }
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(story.id, nodeId)
      if (token !== generation) return
      activeStory.value = story
      reader.openStory(story.id, nodeId)
      apply(data)
      void recordVisit(data.node, story.id)
    } catch (error) { failed(error) }
    finally { if (token === generation) navigating.value = false }
  }

  async function visit(node: StoryNode, backwards = false) {
    if (!activeStory.value) return
    const storyId = activeStory.value.id
    const token = ++generation
    navigating.value = true
    try {
      const data = await read(storyId, node.id)
      if (token !== generation) return
      if (backwards) reader.back()
      else reader.visit(data.node)
      apply(data)
      void recordVisit(data.node, storyId)
    } catch (error) { failed(error) }
    finally { if (token === generation) navigating.value = false }
  }

  async function back() {
    const id = reader.path.value[reader.path.value.length - 2]
    if (id && current.value) await visit({ ...current.value, id }, true)
  }

  function closeStory() {
    generation++
    activeStory.value = null
    current.value = null
    children.value = []
    lineage.value = null
    navigating.value = false
    reader.clear()
  }

  async function changeRanking(mode: RankingMode) {
    if (navigating.value) return
    ranking.value = mode
    if (!activeStory.value || !current.value) return
    const token = ++generation
    try {
      const choices = await source.listChoices(activeStory.value.id, current.value.id, mode)
      if (token === generation) children.value = choices
    } catch (error) { failed(error) }
  }

  async function performLike(action: Extract<PendingAction, { type: 'like' }>) {
    if (!user.value) { requestLogin(action); return }
    if (liking.value) return
    liking.value = true
    try {
      const updated = await source.like(action.storyId, action.nodeId, action.enabled)
      if (current.value?.id === updated.id) current.value = updated
      children.value = children.value.map(node => node.id === updated.id ? updated : node)
    } catch (error) { failed(error, action) }
    finally { liking.value = false }
  }

  async function toggleLike(node: StoryNode) {
    if (!activeStory.value || navigating.value) return
    await performLike({ type: 'like', storyId: activeStory.value.id, nodeId: node.id, enabled: !node.viewerHasLiked })
  }

  function openComposer(context = activeStory.value && current.value ? { storyId: activeStory.value.id, node: current.value } : null) {
    if (!context || navigating.value) return
    if (!user.value) { requestLogin({ type: 'compose', ...context }); return }
    // A different node means a different attempt; the old key is not ours to reuse.
    if (composerContext.value?.node.id !== context.node.id) publishAttempt = null
    composer.show(context)
    void Promise.resolve(source.events({ storyId: context.storyId, nodeId: context.node.id, eventType: 'branch_open', sessionId })).catch(() => undefined)
  }

  async function publishBranch() {
    if (!composerContext.value || publishing.value) return
    if (composer.incomplete()) {
      composerError.value = '路线名、选择文案和正文都需要填写。'
      return
    }
    if (!user.value) { requestLogin({ type: 'publish' }); return }
    const input = composer.route() as PublishRoute
    const signature = JSON.stringify(input)
    if (publishAttempt?.signature !== signature) {
      // Editing starts a new attempt, which supersedes whatever this composer queued before.
      if (publishAttempt) dropQueued(publishAttempt.key)
      publishAttempt = { signature, key: newKey() }
    }
    publishing.value = true
    composerError.value = ''
    let created: StoryNode
    try {
      created = await source.publish(input, publishAttempt.key)
    } catch (error) {
      composerError.value = errorText(error)
      failed(error, { type: 'publish' })
      if (failureKind(error) === 'transient') {
        // The draft only exists in memory; the queue is what survives a reload. Same key,
        // so a later flush and a manual retry cannot both create the route.
        enqueueRoute(input, publishAttempt.key)
        message.value = '网络不可用，这条路线已存入待发布，恢复后会自动重试。'
      }
      return
    } finally { publishing.value = false }
    // A refresh failure after a confirmed publication must not send another publication.
    dropQueued(publishAttempt.key)
    composer.hide()
    publishAttempt = null
    message.value = `已发布共享路线：${created.title}`
    await visit(created)
  }

  async function submitAuth() {
    if (authBusy.value) return
    authBusy.value = true
    authError.value = ''
    authDraft.handle = authDraft.handle.trim().replace(/^@/, '')
    authDraft.email = authDraft.email.trim()
    // Only the "@" a reader typed in front of their own name comes off here. Which credential
    // this is - address or handle - is the server's call, and it does its own folding.
    authDraft.identifier = authDraft.identifier.trim().replace(/^@/, '')
    if (authMode.value === 'login') {
      try {
        user.value = await auth.login({ identifier: authDraft.identifier, password: authDraft.password })
      } catch (error) {
        authError.value = errorText(error)
        return
      } finally { authBusy.value = false }
      await afterSignIn()
      return
    }
    // Registration goes through the widget when one is configured. When the backend has the bot
    // check off there is no widget at all, and the server decides what an absent answer means.
    if (!botCheck.ready.value) {
      try {
        user.value = await auth.register(authDraft)
      } catch (error) {
        authError.value = errorText(error)
        return
      } finally { authBusy.value = false }
      await afterSignIn()
      return
    }
    await botCheck.submit(async (answer) => {
      try {
        user.value = await auth.register({ ...authDraft, botCheck: answer })
      } catch (error) {
        authError.value = errorText(error)
        // A spent or refused answer must be thrown away, or the next attempt is guaranteed to
        // fail as well and the form reads as broken rather than as "try once more".
        if (error instanceof ApiError && (error.code === 'BOT_CHECK_FAILED' || error.code === 'BOT_CHECK_EXPIRED')) {
          botCheck.reset()
        }
        return
      } finally { authBusy.value = false }
      await afterSignIn()
    })
  }

  /** Everything that follows a successful sign-in, whichever route reached it. */
  async function afterSignIn() {
    authOpen.value = false
    authDraft.password = ''
    authDraft.companyWebsite = ''
    resendState.value = 'idle'
    message.value = `已登录：@${user.value!.handle}`
    refreshHeldBack()
    const action = pendingAction.value
    pendingAction.value = null
    try { await refreshCurrent() }
    catch (error) {
      failed(error, action ?? undefined)
      if (error instanceof ApiError && error.status === 401) return
    }
    if (action?.type === 'like') await performLike(action)
    if (action?.type === 'compose') openComposer(action)
    // A pending publish is retried by the composer itself; flushing here would race it with
    // the same key, which the server would answer with the node it already created.
    if (action?.type === 'publish') await publishBranch()
    else await flushOutbox()
  }

  async function logout() {
    try {
      await auth.logout()
      user.value = null
      pendingAction.value = null
      clearViewer()
      refreshHeldBack()
      message.value = '已退出登录。'
      try { await refreshCurrent() } catch { closeStory() }
    } catch (error) { failed(error) }
  }

  /** Ask for another confirmation link.
   *
   * The server answers 202 whether or not the address exists, so the wording here must not
   * promise that a message was sent - it says what was asked, not what the server knows.
   */
  async function resendVerification() {
    const email = user.value?.email
    if (!email || resendState.value === 'sending') return
    resendState.value = 'sending'
    try {
      await auth.requestVerification(email)
      resendState.value = 'sent'
      message.value = `已重新发送确认链接到 ${email}，请查看收件箱（以及垃圾邮件箱）。`
    } catch (error) {
      resendState.value = 'idle'
      failed(error)
    }
  }

  /** Spend a `?verify=` token from the link in the mail.
   *
   * A reader may follow this on a device where they are not signed in, so it works without a
   * session and never grants one: confirming an address is not signing in as its owner.
   */
  async function verifyEmailToken(token: string) {
    if (verifying.value) return
    verifying.value = true
    verifyNotice.value = null
    try {
      const verified = await auth.verify(token)
      // The session belongs to whoever is signed in, so its account is only refreshed when the
      // confirmed address is theirs.
      if (user.value?.id === verified.id) user.value = verified
      verifyNotice.value = {
        kind: 'ok',
        text: user.value?.id === verified.id
          ? '邮箱已确认，现在可以发布路线了。'
          : `@${verified.handle} 的邮箱已确认。如果这是你的账号，登录后即可发布路线。`,
      }
      message.value = verifyNotice.value.text
    } catch (error) {
      const text = errorText(error)
      verifyNotice.value = { kind: 'error', text }
      message.value = text
    } finally { verifying.value = false }
  }

  async function bootstrap(search = '') {
    busy.value = true
    const params = new URLSearchParams(search)
    const token = params.get('verify')
    try {
      online.value = await health()
      if (!online.value) { message.value = '社区服务未启动，请先启动后端，再刷新页面。'; return }
      try { user.value = await auth.me() }
      catch (error) { if (!(error instanceof ApiError && error.status === 401)) throw error }
      refreshHeldBack()
      // Only now, because owning the confirmed account is decided against the session: whether
      // the notice may say "you can publish now" depends on who is signed in. This costs one
      // request of latency on a link click, and the alternative is telling a reader that someone
      // else's address was confirmed.
      if (token) await verifyEmailToken(token)
      stories.value = await source.listStories()
      message.value = user.value ? `已登录：@${user.value.handle}` : '正在以访客身份浏览共享社区'
      const storyId = params.get('story')
      if (storyId) {
        const story = await source.getStory(storyId)
        await openStory(story, params.get('node') || story.rootId)
      }
      // A reload is exactly when a queued route needs another chance.
      await flushOutbox()
      // Last, so the outcome of the link is what the reader sees rather than being overwritten
      // by the sign-in banner a line above.
      if (verifyNotice.value) message.value = verifyNotice.value.text
    } catch (error) { failed(error) }
    finally { busy.value = false }
  }

  return {
    user, accountState, capabilities, online, busy, navigating, publishing, liking, authBusy, authOpen, authMode, authError, authDraft,
    botCheck, verifyNotice, verifying, resendState,
    message, stories, activeStory, current, children, lineage, ranking, composerOpen, composerError, composerContext,
    draft, pendingAction, currentId: reader.currentId, path: reader.path,
    queued, heldBack, flushing,
    bootstrap, openStory, closeStory, visit, back, changeRanking, toggleLike, openComposer, publishBranch,
    requestLogin, cancelLogin, submitAuth, logout, resendVerification, verifyEmailToken,
    flushOutbox, refreshConnectivity, retryQueued, discardQueued,
  }
}
