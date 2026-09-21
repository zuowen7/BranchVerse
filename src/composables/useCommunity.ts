import { computed, getCurrentScope, onScopeDispose, reactive, ref, watch } from 'vue'
import { apiStorySource, communityAuth } from '../adapters/apiStorySource'
import { ApiError, checkCommunityApi, requestPasswordReset, resetCommunityPassword, type BotCheckAnswer } from '../communityApi'
import { clearDraft, loadDraft, saveDraft, type SavedDraft } from '../draftStorage'
import { loadPendingAction, savePendingAction } from '../pendingActionStorage'
import { createAuthSignals, type AuthSignalReason, type AuthSignals } from '../authSignals'
import type { PublishRoute, ReadingEvent, StoryDataSource, StoryLineage } from '../domain/dataSource'
import {
  classifyFailure, createQueuedPublication, heldForOtherAccounts, queuePublication,
  readyFor, recordAttempt, removePublication, revivePublication, type Outbox,
} from '../domain/outbox'
import { loadOutbox, saveOutbox } from '../outboxStorage'
import type { Capabilities, CreatorProfile, PendingAction, RankingMode, StoryMeta, StoryNode } from '../types'
import { createBotCheck } from './useBotCheck'
import { useComposer } from './useComposer'
import { useReader } from './useReader'

/**
 * What the account modal is showing.
 *
 * Not `login | register`: registration does not end at "signed in" any more, and a two-value flag
 * cannot say "waiting for a link" without inventing a fourth combination of booleans somewhere
 * else. The password-reset views join this union with the reset slice.
 */
type AuthView = 'login' | 'register' | 'verify-email' | 'forgot-password' | 'reset-password'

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
  /** Where the half-written route and the interrupted intention survive a reload. */
  drafts: { load: () => SavedDraft | null; save: (draft: SavedDraft) => void; clear: () => void }
  pending: { load: () => PendingAction | null; save: (action: PendingAction | null) => void }
  /** How another tab, or a window coming back into focus, tells this one to ask again. */
  authSignals: AuthSignals
  now: () => Date
  botCheck: ReturnType<typeof createBotCheck>
}

export function useCommunity(dependencies: Partial<Dependencies> = {}) {
  const { source, auth, health, newKey, outbox: outboxStore, drafts, pending, authSignals, now, botCheck } = {
    source: apiStorySource, auth: communityAuth, health: checkCommunityApi,
    newKey: () => crypto.randomUUID(), outbox: { load: loadOutbox, save: saveOutbox },
    drafts: { load: loadDraft, save: saveDraft, clear: clearDraft },
    pending: { load: loadPendingAction, save: savePendingAction },
    authSignals: createAuthSignals(),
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
  const authView = ref<AuthView>('login')
  const authError = ref('')
  const message = ref('正在连接社区…')
  // `companyWebsite` is the hidden field a person cannot reach; it is only ever filled by
  // something filling every input, which is the signal. See the register form.
  // `identifier` is the login field and carries either credential; `handle` is the name being
  // created at registration. They are separate fields because they are separate questions, and
  // the mode decides which one the form asks - see CommunityApp's account form.
  const authDraft = reactive({ identifier: '', handle: '', displayName: '', email: '', password: '', resetPassword: '', companyWebsite: '' })
  const resetToken = ref('')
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
  // The rule is the same one the outbox keeps: the draft only exists on the server once the
  // reader has published it, and until then it exists here. So it is written down as it changes -
  // a reload, or a confirmation link that pulls the reader into another tab and back, is the
  // interruption this is for.
  watch(draft, () => {
    if (!composerOpen.value || !composerContext.value) { drafts.clear(); return }
    drafts.save({
      storyId: composerContext.value.storyId, nodeId: composerContext.value.node.id,
      title: draft.title, choiceLabel: draft.choiceLabel, body: draft.body, ending: draft.ending,
      updatedAt: now().toISOString(),
    })
  }, { deep: true })
  const pendingAction = ref<PendingAction | null>(pending.load())
  // Written down as it changes: an intention formed before a reload is still the reader's, and
  // the flow that resumes it is the same one a sign-in uses.
  watch(pendingAction, action => pending.save(action ?? null))
  const queued = ref<Outbox>(outboxStore.load())
  const heldBack = ref<Outbox>([])
  const flushing = ref(false)
  const sessionId = newKey()
  let generation = 0
  let publishAttempt: { signature: string; key: string } | null = null
  let draftStarted: string | null = null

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
    authView.value = 'login'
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
    if (source.getReader) return source.getReader(storyId, nodeId, ranking.value)
    const [node, choices, origin] = await Promise.all([
      source.getNode(storyId, nodeId), source.listChoices(storyId, nodeId, ranking.value), source.getLineage(storyId, nodeId),
    ])
    return { story: activeStory.value!, node, choices, origin }
  }

  function apply(data: Awaited<ReturnType<typeof read>>) {
    current.value = data.node
    children.value = data.choices
    lineage.value = data.origin
  }

  /** Report one reading event, and never let the report decide whether reading works.
   *
   * Every event carries its own key, so a retry after a lost response is not a second event: the
   * server keeps a partial unique index on `event_id` and answers the stored row. Telemetry still
   * cannot block navigation - the caller does not await it - and a failure is swallowed rather than
   * surfaced, because a reader who cannot send a metric has still read the page.
   */
  function reportEvent(input: Omit<ReadingEvent, 'sessionId' | 'eventId'>) {
    // `Promise.resolve` because the data-source contract is `MaybePromise`: the local adapter
    // reports synchronously, and a reporter that assumed a promise would throw on it.
    void Promise.resolve(source.events({ ...input, sessionId, eventId: newKey() }))
      .catch(() => { /* Reading remains available when telemetry cannot be delivered. */ })
  }

  async function recordVisit(node: StoryNode, storyId: string) {
    try {
      await source.events({ storyId, nodeId: node.id, eventType: 'play', sessionId, eventId: newKey() })
      if (node.ending) await source.events({ storyId, nodeId: node.id, eventType: 'complete', sessionId, eventId: newKey() })
    } catch { /* Reading remains available when telemetry cannot be delivered. */ }
  }

  // `draft_started` is "the reader began writing here", recorded once per node rather than once per
  // keystroke: the first body character is a decision, the second is typing. Keyed by node, so
  // returning to a different node and writing there is a second start - which is what it is - and
  // the key is never cleared, so one draft cannot be counted twice however long it is edited.
  watch([composerOpen, composerContext, () => draft.body], () => {
    const context = composerContext.value
    if (!composerOpen.value || !context || !draft.body.trim() || draftStarted === context.node.id) return
    draftStarted = context.node.id
    reportEvent({ storyId: context.storyId, nodeId: context.node.id, eventType: 'draft_started' })
  })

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
      // The funnel starts here rather than at "a card was rendered in the library": entering a
      // story is the reader's decision, and it is the denominator every later rate divides by.
      reportEvent({ storyId: story.id, nodeId: data.node.id, eventType: 'story_open' })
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
      // A deliberate step back is not the same reader as one who chose a route: keeping them apart
      // is what lets the funnel answer "did anyone explore a second branch" without guessing.
      reportEvent({
        storyId, nodeId: data.node.id,
        eventType: backwards ? 'route_backtrack' : 'choice_select',
      })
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

  /**
   * Put back what the reader was writing, if this is where they were writing it.
   *
   * Only on the way in, and only for the node the draft names: a draft is an intention about one
   * node, and reopening it somewhere else would put the reader's own words in the wrong place,
   * which reads as a bug in the story rather than as a recovered draft.
   */
  function restoreDraft() {
    const saved = drafts.load()
    if (!saved || !activeStory.value || !current.value) return
    if (saved.storyId !== activeStory.value.id || saved.nodeId !== current.value.id) return
    composer.show({ storyId: saved.storyId, node: current.value }, {
      title: saved.title, choiceLabel: saved.choiceLabel, body: saved.body, ending: saved.ending,
    })
  }

  function openComposer(context = activeStory.value && current.value ? { storyId: activeStory.value.id, node: current.value } : null) {
    if (!context || navigating.value) return
    // A guest may write. The draft is theirs and lives in this browser; it is publishing that
    // needs an account, and that is where the server says so. Asking for a sign-in before they
    // can type would turn the first thing they click into a wall, and it would make the flow
    // docs/account-flow-v0.10.md section 2.2 describes - write, press publish, register, carry
    // on - impossible to walk at all.
    if (composerContext.value?.node.id !== context.node.id) publishAttempt = null
    composer.show(context)
    reportEvent({ storyId: context.storyId, nodeId: context.node.id, eventType: 'branch_open' })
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

  async function submitAuth(identifier?: string, password?: string) {
    if (authBusy.value) return
    // The community modal posts its own fields; a second surface (Studio) asks for the same
    // sign-in in its own layout and passes the two values straight in. The view is chosen by the
    // caller either way, so this stays the one place that knows how to sign in.
    if (identifier !== undefined) authDraft.identifier = identifier
    if (password !== undefined) authDraft.password = password
    if (authView.value === 'forgot-password') {
      authBusy.value = true
      authError.value = ''
      try {
        await requestPasswordReset(authDraft.email.trim())
        message.value = '如果这个邮箱注册过 BranchVerse，我们会向它发送重置邮件。'
        authView.value = 'login'
      } catch (error) { authError.value = errorText(error) }
      finally { authBusy.value = false }
      return
    }
    if (authView.value === 'reset-password') {
      authBusy.value = true
      authError.value = ''
      try {
        await resetCommunityPassword(resetToken.value, authDraft.resetPassword)
        authDraft.resetPassword = ''
        resetToken.value = ''
        authView.value = 'login'
        message.value = '密码已更新，请重新登录。'
      } catch (error) { authError.value = errorText(error) }
      finally { authBusy.value = false }
      return
    }
    if (authView.value !== 'login' && authView.value !== 'register') return
    authBusy.value = true
    authError.value = ''
    authDraft.handle = authDraft.handle.trim().replace(/^@/, '')
    authDraft.email = authDraft.email.trim()
    // Only the "@" a reader typed in front of their own name comes off here. Which credential
    // this is - address or handle - is the server's call, and it does its own folding.
    authDraft.identifier = authDraft.identifier.trim().replace(/^@/, '')
    if (authView.value === 'login') {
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
      await afterRegister()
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
      await afterRegister()
    })
  }

  /**
   * Run what the reader was doing before the account flow interrupted them - but only if the
   * account may do it now.
   *
   * The capability check is the whole point of this function. Consuming the action because a
   * session exists is how a reader ends up watching a publish be refused on an address they have
   * not confirmed, having just been told they were signed in: the action is spent either way, and
   * the draft looks published to nobody but them. Something this account cannot do yet stays
   * pending, and the view explaining why is what opens instead - see holdAtVerification.
   */
  async function tryResumePendingAction(): Promise<boolean> {
    const action = pendingAction.value
    if (!action || !user.value) return false
    const permitted = action.type === 'like' ? capabilities.value.can_like : capabilities.value.can_publish_route
    if (!permitted) return false
    // Cleared synchronously, before anything is awaited: two triggers arriving together - a click
    // and a tab coming back into focus - cannot both run it.
    pendingAction.value = null
    if (action.type === 'like') await performLike(action)
    // A pending publish is retried by the composer itself; flushing here would race it with
    // the same key, which the server would answer with the node it already created.
    if (action.type === 'publish') await publishBranch()
    return true
  }

  /** Everything that follows a successful sign-in, whichever route reached it. */
  async function afterSignIn() {
    authDraft.password = ''
    authDraft.companyWebsite = ''
    resendState.value = 'idle'
    message.value = `已登录：@${user.value!.handle}`
    refreshHeldBack()
    try { await refreshCurrent() } catch (error) { failed(error) }
    if (await tryResumePendingAction()) {
      // Closing the modal leaves it on the view it should open with next time.
      authView.value = 'login'
      authOpen.value = false
      return
    }
    holdAtVerification()
    if (!authOpen.value) await flushOutbox()
  }

  /**
   * Registration does not end where a sign-in ends.
   *
   * The account is real and the session is real, so the reader is signed in - but nothing has been
   * confirmed yet, and the server will refuse to publish. Saying "registered and signed in",
   * closing the modal and firing the held action at a door that is shut is the exact loop this
   * slice removes. So the modal stays, the draft stays, the action stays, and the one thing that
   * stands in the way is what the reader is shown.
   */
  async function afterRegister() {
    authDraft.password = ''
    authDraft.companyWebsite = ''
    resendState.value = 'idle'
    message.value = `已创建账号：@${user.value!.handle}`
    refreshHeldBack()
    try { await refreshCurrent() } catch (error) { failed(error) }
    if (await tryResumePendingAction()) {
      authView.value = 'login'
      authOpen.value = false
      return
    }
    holdAtVerification()
  }

  /** Stay on "check your inbox" while an unconfirmed address is what holds the action back. */
  function holdAtVerification() {
    if (pendingAction.value && accountState.value === 'verification-pending') {
      authView.value = 'verify-email'
      authOpen.value = true
      message.value = '确认邮箱后会继续你刚才的操作。'
      return
    }
    authOpen.value = false
  }

  /**
   * Another tab - or this window coming back into focus - says the account may have changed.
   *
   * Focus says nothing on its own: it happens every time somebody alt-tabs. So it only asks when
   * there is something to learn, which is an account still waiting on a link that may have been
   * followed on a phone. A message from another tab is news, and is acted on as such.
   */
  async function refreshAccountFromSignal(reason: AuthSignalReason) {
    if (!user.value) return
    if (reason === 'focus' && accountState.value !== 'verification-pending') return
    try {
      user.value = await auth.me()
    } catch {
      // A session that has gone away in the meantime is not this function's news to break.
      return
    }
    refreshHeldBack()
    if (await tryResumePendingAction()) {
      authView.value = 'login'
      authOpen.value = false
      message.value = '邮箱已确认，继续你刚才的操作。'
    }
  }

  const stopSignals = authSignals.subscribe(reason => { void refreshAccountFromSignal(reason) })
  // A composable driven outside a component - from a test - has no scope to clean up with, and
  // subscribing is still the right thing there.
  if (getCurrentScope()) onScopeDispose(stopSignals)

  /**
   * "我已完成验证" - ask the server whether the link has been followed.
   *
   * Asking rather than assuming: the link may have been opened in another tab, another browser or
   * on a phone, and this page has no way to know. It is a request, not a poll: one click, one
   * answer, and the reader is told plainly when the answer is still "not yet".
   */
  async function confirmEmailDone() {
    if (authBusy.value) return
    authBusy.value = true
    authError.value = ''
    try {
      user.value = await auth.me()
    } catch (error) {
      authError.value = errorText(error)
      return
    } finally { authBusy.value = false }
    refreshHeldBack()
    try { await refreshCurrent() } catch (error) { failed(error) }
    if (await tryResumePendingAction()) {
      authView.value = 'login'
      authOpen.value = false
      message.value = '邮箱已确认，继续你刚才的操作。'
      return
    }
    if (accountState.value === 'verification-pending') {
      message.value = '还没看到确认：请点开邮件里的链接，或重新发送一封。'
      return
    }
    authView.value = 'login'
    authOpen.value = false
    message.value = '邮箱已确认。'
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
      if (user.value?.id === verified.id) {
        user.value = verified
        // The link was followed in this tab and the address is this account's, so what the
        // confirmation was holding back can go ahead now - here, and in every other tab that is
        // waiting on the same account.
        refreshHeldBack()
        authSignals.announce()
        if (await tryResumePendingAction()) authOpen.value = false
      }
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
    const reset = params.get('reset-password') || params.get('reset')
    if (reset) {
      resetToken.value = reset
      authView.value = 'reset-password'
      authOpen.value = true
    }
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
      restoreDraft()
      // A reload is exactly when a queued route needs another chance.
      await flushOutbox()
      // Last, so the outcome of the link is what the reader sees rather than being overwritten
      // by the sign-in banner a line above.
      if (verifyNotice.value) message.value = verifyNotice.value.text
    } catch (error) { failed(error) }
    finally { busy.value = false }
  }

  return {
    user, accountState, capabilities, online, busy, navigating, publishing, liking, authBusy, authOpen, authView, authError, authDraft,
    resetToken,
    botCheck, verifyNotice, verifying, resendState,
    message, stories, activeStory, current, children, lineage, ranking, composerOpen, composerError, composerContext,
    draft, pendingAction, currentId: reader.currentId, path: reader.path,
    queued, heldBack, flushing,
    bootstrap, openStory, closeStory, visit, back, changeRanking, toggleLike, openComposer, publishBranch,
    requestLogin, cancelLogin, submitAuth, confirmEmailDone, logout, resendVerification, verifyEmailToken,
    flushOutbox, refreshConnectivity, retryQueued, discardQueued,
  }
}
