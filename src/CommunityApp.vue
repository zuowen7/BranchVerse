<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import ComposerFields from './components/ComposerFields.vue'
import RouteChoices from './components/RouteChoices.vue'
import { useCommunity } from './composables/useCommunity'
import { HONEYPOT_FIELD } from './composables/useBotCheck'
/* Owned here, not by main.ts, so the local product never downloads it. main.ts loads this
   component on demand for that reason. The .community-page scoping in architecture.test.ts
   is now a second line of defence rather than the only one. */
import './community.css'

const RETRY_TICK_MS = 30_000

const {
  user, capabilities, online, busy, navigating, publishing, liking, authBusy, authOpen, authView, authError, authDraft,
  botCheck, verifyNotice, resendState, pendingAction,
  message, stories, activeStory, current, children, lineage, ranking, composerOpen, composerError, composerContext,
  draft, path, queued, heldBack, flushing,
  bootstrap, openStory, closeStory, visit, back, changeRanking, toggleLike, openComposer, publishBranch,
  requestLogin, cancelLogin, submitAuth, confirmEmailDone, logout, resendVerification,
  flushOutbox, refreshConnectivity, retryQueued, discardQueued,
} = useCommunity()

/* An account can read everything while its address is unconfirmed, so this only ever gates the
   copy about publishing. Asked of the capability rather than of `emailVerified`, because on a
   deployment that does not require confirmation those two disagree: the address is unconfirmed
   and publishing works, and telling the reader otherwise would be a promise the server does not
   keep. `email` is absent on accounts that predate email registration. */
const accountEmail = computed(() => user.value?.email ?? '')
const needsVerification = computed(() => Boolean(accountEmail.value) && !capabilities.value.can_publish_route)

/* Pulled out of the bot-check object so the template reads them as plain values: refs nested
   inside a plain object are not unwrapped the way refs returned at the top level are. */
const botCheckPending = botCheck.pending
const botCheckProblem = botCheck.problem

let tick: number | undefined

/* The study's margin rail carried a chapter number and the story title. A community route
   has depth rather than chapters, so the rail carries that instead. */
const railDepth = computed(() =>
  current.value?.kind === 'canon' ? '00' : String(current.value?.provenance?.depth ?? 1).padStart(2, '0'))
const railLabel = computed(() => activeStory.value?.title ?? '')
const routeKicker = computed(() =>
  current.value?.kind === 'canon' ? '官方路线' : `社区路线 · 深度 D${current.value?.provenance?.depth ?? 1}`)

async function onConnectivity() {
  await refreshConnectivity()
  // bootstrap() returns early while the API is unreachable, so a recovered connection also
  // needs the catalog it never managed to load.
  if (online.value && !stories.value.length) await bootstrap(window.location.search)
}

onMounted(() => {
  void bootstrap(window.location.search)
  window.addEventListener('online', onConnectivity)
  window.addEventListener('offline', onConnectivity)
  tick = window.setInterval(() => void flushOutbox(), RETRY_TICK_MS)
})

onUnmounted(() => {
  window.removeEventListener('online', onConnectivity)
  window.removeEventListener('offline', onConnectivity)
  if (tick !== undefined) window.clearInterval(tick)
})
</script>

<template>
  <main class="community-page">
    <header class="community-nav">
      <a class="community-brand" href="/">
        <b>BranchVerse</b>
        <small>COMMUNITY · 每个选择，都是新的故事。</small>
      </a>
      <div class="community-nav-tools">
        <span :class="['api-status', { online }]">{{ online ? 'API ONLINE' : 'API OFFLINE' }}</span>
        <a href="/">本地 Demo</a>
      </div>
    </header>

    <section class="community-shell">
      <div v-if="!activeStory" class="community-edition">
        <span>SERVER-BACKED COMMUNITY PREVIEW</span>
        <span><i></i>v0.7 · 共享世界</span>
      </div>

      <div v-if="!activeStory" class="community-cover">
        <p class="chapter-kicker"><i class="mark"></i>COMMUNITY CANON</p>
        <h1>现在，两台电脑可以共同创造同一个故事世界。</h1>
        <p class="community-lede">用户、分支来源、点赞、试玩与完读都写进 SQLite。关掉浏览器再打开，社区数据仍然存在。</p>
        <div class="community-message">{{ message }}</div>
      </div>

      <section v-if="busy" class="community-panel">正在加载…</section>

      <!-- Reached from the link in a verification mail. Shown before the account panel because it
           is the one thing the reader came here to see. -->
      <section v-if="!busy && verifyNotice" :class="['community-panel', 'verify-panel', verifyNotice.kind]">
        <div>
          <small>EMAIL CONFIRMATION</small>
          <h2>{{ verifyNotice.kind === 'ok' ? '邮箱已确认' : '无法完成确认' }}</h2>
          <p>{{ verifyNotice.text }}</p>
        </div>
        <button v-if="verifyNotice.kind === 'error'" type="button" :disabled="resendState === 'sending'" @click="resendVerification">
          重新发送确认链接
        </button>
      </section>

      <template v-else-if="online">
        <section v-if="!activeStory" class="community-panel identity-panel">
          <div>
            <small>COMMUNITY ACCOUNT</small>
            <h2>{{ user ? `@${user.handle}` : '访客浏览' }}</h2>
            <p v-if="user">{{ user.displayName }} · 已登录</p>
            <p v-else>登录后即可发布路线和点赞。</p>
            <p v-if="needsVerification" class="verify-state">
              邮箱 {{ accountEmail }} 尚未确认：可以继续阅读，确认后才能发布路线。
            </p>
            <p v-else-if="user" class="verify-state ok">邮箱 {{ accountEmail }} 已确认。</p>
          </div>
          <button v-if="user" type="button" @click="logout">退出登录</button>
          <button v-else type="button" @click="requestLogin()">登录或注册</button>
        </section>

        <!-- A standing notice rather than a one-off toast: publishing is refused until this is
             done, so the reason has to stay visible while the reader writes. -->
        <section v-if="!activeStory && needsVerification" class="community-panel verify-panel">
          <div>
            <small>CONFIRM YOUR EMAIL</small>
            <h2>还差一步就能发布路线</h2>
            <p>我们向 {{ accountEmail }} 发送了确认链接。点开链接即可，阅读和点赞不受影响。</p>
          </div>
          <button type="button" :disabled="resendState === 'sending'" @click="resendVerification">
            {{ resendState === 'sending' ? '正在发送…' : resendState === 'sent' ? '已重新发送' : '重新发送确认链接' }}
          </button>
        </section>

        <section v-if="!activeStory && (queued.length || heldBack.length)" class="community-panel outbox-panel">
          <div>
            <small>PENDING PUBLICATIONS</small>
            <h2>{{ queued.length ? `${queued.length} 条待发布` : '没有待发布的路线' }}</h2>
          </div>
          <p v-if="queued.length">每条都保留原来的幂等键，重试或刷新页面都不会产生重复路线。</p>
          <ul>
            <li v-for="entry in queued" :key="entry.idempotencyKey">
              <b>{{ entry.title }}</b>
              <span v-if="entry.status === 'blocked'" class="outbox-error">服务端已拒绝：{{ entry.lastError }}</span>
              <span v-else-if="entry.lastError">失败 {{ entry.attempts }} 次：{{ entry.lastError }}</span>
              <span v-else>等待网络恢复…</span>
              <button type="button" :disabled="flushing" @click="retryQueued(entry.idempotencyKey)">立即重试</button>
              <button type="button" @click="discardQueued(entry.idempotencyKey)">丢弃</button>
            </li>
          </ul>
          <p v-if="heldBack.length" class="outbox-note">
            另有 {{ heldBack.length }} 条待发布属于其他账号，登录对应账号后才会发送。
          </p>
        </section>

        <section v-if="!activeStory" class="story-browser">
          <article v-for="story in stories" :key="story.id" class="remote-story-card">
            <div class="story-card-index">{{ story.tags.join(' · ') }}</div>
            <h2>{{ story.title }}</h2>
            <p>{{ story.description }}</p>
            <div class="story-card-meta">
              <span><b>{{ story.nodeCount }}</b> 节点</span>
              <span><b>{{ story.communityCount }}</b> 社区路线</span>
              <span><b>{{ story.plays }}</b> 次试玩</span>
            </div>
            <button class="text-link story-card-open" type="button" :disabled="navigating" @click="openStory(story)">
              进入共享故事<span>→</span>
            </button>
          </article>
        </section>

        <section v-else-if="current" class="remote-reader">
          <div class="reader-topline">
            <button class="back-link" type="button" @click="closeStory">← 作品库</button>
            <span>{{ activeStory.title }}</span>
            <button class="reader-tool" type="button" :disabled="navigating || path.length <= 1" @click="back">
              上一步<span>←</span>
            </button>
          </div>

          <div class="reader-layout">
            <aside class="reader-margin" aria-hidden="true">
              <span class="chapter-number">{{ railDepth }}</span>
              <span class="vertical-label">{{ railLabel }}</span>
              <i class="margin-line"></i>
            </aside>

            <article class="reading-column">
              <header class="reading-heading">
                <p class="chapter-kicker"><i class="mark"></i>{{ routeKicker }}</p>
                <h1>{{ current.title }}</h1>
                <p class="chapter-time">
                  <span>@{{ current.authorId }}</span>
                  <span>{{ path.length - 1 }} 次选择</span>
                  <span>▶ {{ current.plays }} 次试玩</span>
                </p>
              </header>

              <div class="remote-meta">
                <button type="button" :class="{ liked: current.viewerHasLiked }" :disabled="liking || navigating" @click="toggleLike(current)">
                  ♥ {{ current.likes }} 次共鸣
                </button>
              </div>

              <div v-if="current.kind !== 'canon'" class="remote-lineage">
                <b>路线来源</b>
                <span>创作来源 {{ current.provenance?.branchedFromNodeId }}</span>
                <span>本路线起点 {{ current.provenance?.branchRootId }}</span>
                <span v-if="lineage">{{ lineage.ancestors.length }} 个可追溯上游节点</span>
              </div>

              <div class="story-text">
                <p v-for="paragraph in current.body.split('\n\n')" :key="paragraph">{{ paragraph }}</p>
              </div>

              <section class="remote-choices">
                <div class="choice-heading">
                  <span>◆</span>{{ children.length ? '接下来呢？' : '这条路线暂时结束' }}
                </div>
                <div class="choice-switch">
                  <button :class="{ active: ranking === 'hot' }" type="button" :disabled="navigating" @click="changeRanking('hot')">热门</button>
                  <button :class="{ active: ranking === 'newest' }" type="button" :disabled="navigating" @click="changeRanking('newest')">最新</button>
                  <button :class="{ active: ranking === 'canon' }" type="button" :disabled="navigating" @click="changeRanking('canon')">官方优先</button>
                </div>
                <fieldset class="choice-list" :disabled="navigating">
                  <RouteChoices :nodes="children" variant="community" @visit="visit($event)" />
                </fieldset>
                <button class="text-link remote-create" type="button" :disabled="navigating" @click="openComposer()">
                  从这里发布共享路线<span>＋</span>
                </button>
              </section>
            </article>

            <aside class="reader-aside">
              <div class="route-index">
                <p class="index-caption">这一页的路线</p>
                <div class="route-current">
                  <i></i>
                  <div>
                    {{ current.title }}
                    <small>{{ current.kind === 'canon' ? '官方路线 · 正读' : `社区 D${current.provenance?.depth} · 正读` }}</small>
                  </div>
                </div>
                <div v-if="lineage" class="route-unknown">
                  <i></i>
                  <div>{{ lineage.ancestors.length }} 个可追溯上游节点</div>
                </div>
                <div v-if="lineage?.branchRoot" class="route-unknown">
                  <i></i>
                  <div>本路线起点「{{ lineage.branchRoot.title }}」</div>
                </div>
              </div>
            </aside>
          </div>
        </section>
      </template>
    </section>

    <div v-if="composerOpen" class="community-overlay" @click.self="!publishing && (composerOpen = false)">
      <form class="community-composer" role="dialog" aria-modal="true" aria-label="发布共享路线" @submit.prevent="publishBranch">
        <button class="close" type="button" :disabled="publishing" @click="composerOpen = false">×</button>
        <small>CREATE SERVER BRANCH</small>
        <h2>从「{{ composerContext?.node.title }}」创造新路线</h2>
        <p>每次发布都会创建独立路线，并保留来源节点和作者。</p>
        <fieldset class="composer-fields" :disabled="publishing">
          <ComposerFields :model-value="draft" variant="community" @update:model-value="Object.assign(draft, $event)" />
        </fieldset>
        <p v-if="composerError" role="alert">{{ composerError }}</p>
        <button class="button-ink publish" type="submit" :disabled="publishing">
          {{ publishing ? '正在发布…' : '发布共享路线' }}<span>→</span>
        </button>
      </form>
    </div>

    <div v-if="authOpen" class="community-overlay" @click.self="cancelLogin">
      <form class="community-composer auth-form" role="dialog" aria-modal="true" aria-label="社区账号" @submit.prevent="submitAuth">
        <button class="close" type="button" :disabled="authBusy || botCheckPending" @click="cancelLogin">×</button>
        <small>COMMUNITY ACCOUNT</small>
        <!-- Registering no longer ends at "signed in": the account exists and the session is
             real, but nothing is confirmed, so the server will still refuse to publish. This third
             state is the one the reader has to be told about - congratulating them and then
             refusing the thing they were doing is the loop this view removes. -->
        <template v-if="authView === 'verify-email'">
          <h2>检查你的邮箱</h2>
          <p>我们已向 {{ accountEmail }} 发送确认链接，点开链接即完成注册。</p>
          <p v-if="pendingAction?.type === 'publish'">确认后会继续发布你刚才写的路线，草稿一直留着。</p>
          <p v-else-if="pendingAction">确认后会继续你刚才的操作。</p>
          <p v-else>确认前可以正常阅读和点赞。</p>
        </template>
        <template v-else>
          <h2>{{ authView === 'login' ? '登录社区' : '创建社区账号' }}</h2>
          <p>账号密码只用于确认你的作者身份。</p>
          <!-- One credential, two names. Signing in takes whichever the reader remembers, so the
               field says so and accepts an address as well as a handle. Registration is where a
               handle is created, so there the field is only the handle. -->
          <label v-if="authView === 'login'">
            邮箱或用户名
            <input v-model="authDraft.identifier" minlength="2" maxlength="254" required autocomplete="username" placeholder="you@example.com 或 用户名" />
            <small class="field-note">注册时填的邮箱或用户名，任选一个。</small>
          </label>
          <label v-else>
            用户名
            <input v-model="authDraft.handle" minlength="2" maxlength="32" required autocomplete="username" />
            <!-- Stated up front rather than revealed by a rejection, and it says what the name is
                 used for: it is the login name *and* the name shown as @handle, so there is no
                 second name field to fill in. -->
            <small class="field-note">中文、英文字母、数字，以及 _ . - ；登录用它，显示也是它。</small>
          </label>
          <!-- Optional to the schema and required by whichever deployment asks for a confirmed
               address. The server decides, and answers REGISTER_EMAIL_REQUIRED if it must. -->
          <label v-if="authView === 'register'">
            邮箱
            <input v-model="authDraft.email" type="email" maxlength="254" autocomplete="email" placeholder="you@example.com" />
            <small class="field-note">用于确认身份；确认前可以阅读，确认后才能发布路线。</small>
          </label>
          <label>密码<input v-model="authDraft.password" type="password" minlength="8" maxlength="128" required /></label>
          <!-- The hidden field. Off-screen rather than display:none, because scripts that fill
               every input sometimes skip what a browser would not render. A person never sees it,
               never tabs into it, and posts it empty; the server refuses a registration that
               fills it. The name must match RegisterIn.company_website on the server. -->
          <div class="form-decoy" aria-hidden="true">
            <label>
              公司网站
              <input
                v-model="authDraft.companyWebsite"
                type="text"
                :name="HONEYPOT_FIELD"
                tabindex="-1"
                autocomplete="off"
                maxlength="200"
              />
            </label>
          </div>
        </template>
        <p v-if="authError" role="alert">{{ authError }}</p>
        <p v-if="botCheckProblem" role="alert">{{ botCheckProblem }}</p>
        <template v-if="authView === 'verify-email'">
          <button class="button-ink publish" type="button" :disabled="authBusy" @click="confirmEmailDone">
            {{ authBusy ? '正在检查…' : '我已完成验证' }}<span>→</span>
          </button>
          <button class="auth-switch" type="button" :disabled="resendState === 'sending'" @click="resendVerification">
            {{ resendState === 'sending' ? '正在发送…' : resendState === 'sent' ? '已重新发送' : '重新发送确认链接' }}
          </button>
          <!-- A view switch, not a cancel: signing in as somebody else is a different intention
               from abandoning what the reader was doing. The × above is the cancel. -->
          <button class="auth-switch" type="button" @click="authView = 'login'">返回登录</button>
        </template>
        <template v-else>
          <button class="button-ink publish" type="submit" :disabled="authBusy || botCheckPending">
            {{ botCheckPending ? '请在验证组件中完成验证…' : authView === 'login' ? '登录' : '创建账号' }}<span>→</span>
          </button>
          <button class="auth-switch" type="button" :disabled="authBusy || botCheckPending" @click="authView = authView === 'login' ? 'register' : 'login'">
            {{ authView === 'login' ? '没有账号？创建一个' : '已有账号？去登录' }}
          </button>
        </template>
      </form>
    </div>
  </main>
</template>

<style scoped>
/* The shared components render a bare fieldset; this is the only reset that has to outrank
   their defaults. Everything else lives in community.css under .community-page. */
.composer-fields { padding: 0; margin: 0; border: 0; min-width: 0; }
</style>
