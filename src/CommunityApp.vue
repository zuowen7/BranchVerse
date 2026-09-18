<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import ComposerFields from './components/ComposerFields.vue'
import RouteChoices from './components/RouteChoices.vue'
import { useCommunity } from './composables/useCommunity'

const RETRY_TICK_MS = 30_000

const {
  user, online, busy, navigating, publishing, liking, authBusy, authOpen, authMode, authError, authDraft,
  message, stories, activeStory, current, children, lineage, ranking, composerOpen, composerError, composerContext,
  draft, path, queued, heldBack, flushing,
  bootstrap, openStory, closeStory, visit, back, changeRanking, toggleLike, openComposer, publishBranch,
  requestLogin, cancelLogin, submitAuth, logout,
  flushOutbox, refreshConnectivity, retryQueued, discardQueued,
} = useCommunity()

let tick: number | undefined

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
      <a href="/">← 本地 Demo</a>
      <strong>BranchVerse Community v0.6</strong>
      <span :class="['api-status', { online }]">{{ online ? '● API Online' : '○ API Offline' }}</span>
    </header>

    <section class="community-shell">
      <div class="community-hero">
        <span>SERVER-BACKED COMMUNITY PREVIEW</span>
        <h1>现在，两台电脑可以<br />共同创造同一个故事世界。</h1>
        <p>用户、分支来源、点赞、试玩与完读都写进 SQLite。关掉浏览器再打开，社区数据仍然存在。</p>
        <div class="community-message">{{ message }}</div>
      </div>

      <section v-if="busy" class="community-panel">正在加载…</section>

      <template v-else-if="online">
        <section class="community-panel identity-panel">
          <div><small>COMMUNITY ACCOUNT</small><h2>{{ user ? `@${user.handle}` : '访客浏览' }}</h2></div>
          <p v-if="user">{{ user.displayName }} · 已登录</p>
          <p v-else>登录后即可发布路线和点赞。</p>
          <button v-if="user" type="button" @click="logout">退出登录</button>
          <button v-else type="button" @click="requestLogin()">登录或注册</button>
        </section>

        <section v-if="queued.length || heldBack.length" class="community-panel outbox-panel">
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
            <span>{{ story.tags.join(' · ') }}</span>
            <h2>{{ story.title }}</h2>
            <p>{{ story.description }}</p>
            <div><b>{{ story.nodeCount }}</b> 节点 · <b>{{ story.communityCount }}</b> 社区路线 · <b>{{ story.plays }}</b> 次试玩</div>
            <button type="button" :disabled="navigating" @click="openStory(story)">进入共享故事 →</button>
          </article>
        </section>

        <section v-else-if="current" class="remote-reader">
          <div class="reader-toolbar">
            <button type="button" @click="closeStory">← 作品库</button>
            <button v-if="path.length > 1" type="button" :disabled="navigating" @click="back">← 上一步</button>
            <span>{{ activeStory.title }}</span>
            <span>{{ path.length - 1 }} 次选择</span>
          </div>

          <article class="remote-chapter">
            <div class="remote-meta">
              <span>{{ current.kind === 'canon' ? '官方路线' : `社区 D${current.provenance?.depth}` }}</span>
              <span>@{{ current.authorId }}</span>
              <span>▶ {{ current.plays }}</span>
              <button type="button" :class="{ liked: current.viewerHasLiked }" :disabled="liking || navigating" @click="toggleLike(current)">♥ {{ current.likes }}</button>
            </div>
            <h1>{{ current.title }}</h1>
            <div v-if="current.kind !== 'canon'" class="remote-lineage">
              <b>路线来源</b>
              <span>创作来源 {{ current.provenance?.branchedFromNodeId }}</span>
              <span>本路线起点 {{ current.provenance?.branchRootId }}</span>
              <span v-if="lineage">{{ lineage.ancestors.length }} 个可追溯上游节点</span>
            </div>
            <p v-for="paragraph in current.body.split('\n\n')" :key="paragraph">{{ paragraph }}</p>
          </article>

          <section class="remote-choices">
            <div class="remote-choice-head">
              <h2>{{ children.length ? '接下来呢？' : '这条路线暂时结束' }}</h2>
              <div>
                <button :class="{ active: ranking === 'hot' }" type="button" :disabled="navigating" @click="changeRanking('hot')">热门</button>
                <button :class="{ active: ranking === 'newest' }" type="button" :disabled="navigating" @click="changeRanking('newest')">最新</button>
                <button :class="{ active: ranking === 'canon' }" type="button" :disabled="navigating" @click="changeRanking('canon')">官方优先</button>
              </div>
            </div>
            <fieldset class="choice-list" :disabled="navigating">
              <RouteChoices :nodes="children" variant="community" @visit="visit($event)" />
            </fieldset>
            <button class="remote-create" type="button" :disabled="navigating" @click="openComposer()">＋ 从这里发布共享路线</button>
          </section>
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
        <button class="publish" type="submit" :disabled="publishing">{{ publishing ? '正在发布…' : '发布共享路线' }}</button>
      </form>
    </div>

    <div v-if="authOpen" class="community-overlay" @click.self="cancelLogin">
      <form class="community-composer auth-form" role="dialog" aria-modal="true" aria-label="社区账号" @submit.prevent="submitAuth">
        <button class="close" type="button" :disabled="authBusy" @click="cancelLogin">×</button>
        <small>COMMUNITY ACCOUNT</small>
        <h2>{{ authMode === 'login' ? '登录社区' : '创建社区账号' }}</h2>
        <p>账号密码只用于确认你的作者身份。</p>
        <label>Handle<input v-model="authDraft.handle" minlength="2" maxlength="32" required /></label>
        <label v-if="authMode === 'register'">显示名称<input v-model="authDraft.displayName" maxlength="64" required /></label>
        <label>密码<input v-model="authDraft.password" type="password" minlength="8" maxlength="128" required /></label>
        <p v-if="authError" role="alert">{{ authError }}</p>
        <button class="publish" type="submit" :disabled="authBusy">{{ authMode === 'login' ? '登录' : '注册并登录' }}</button>
        <button class="auth-switch" type="button" :disabled="authBusy" @click="authMode = authMode === 'login' ? 'register' : 'login'">
          {{ authMode === 'login' ? '没有账号？创建一个' : '已有账号？去登录' }}
        </button>
      </form>
    </div>
  </main>
</template>

<style scoped>
.choice-list, .composer-fields { padding: 0; margin: 0; border: 0; min-width: 0; }
.community-composer [role="alert"] { color: #ffb2a5; }
button:disabled { opacity: .55; cursor: wait; }
.outbox-panel ul { list-style: none; padding: 0; margin: 12px 0 0; display: grid; gap: 8px; }
.outbox-panel li { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.outbox-panel li b { flex: 1 1 12ch; }
.outbox-error { color: #ffb2a5; }
.outbox-note { opacity: .75; }
</style>
