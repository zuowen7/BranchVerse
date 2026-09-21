<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import {
  ApiError, createRemoteStory, getCommunityUser, listStudioStories, loginCommunityUser,
  publishRemoteStory, type CommunityUser, type RemoteStory,
} from './communityApi'

/**
 * The Creator's own shelf: what this account owns, including drafts nobody else can see yet.
 *
 * It is a separate surface from the Library on purpose. The Library is what a reader sees, so a
 * draft appearing there would be a leak; and a creator needs to see the draft to publish it, so
 * the two lists cannot be the same request. Ownership itself is decided by the server - this
 * component only renders what `GET /api/v1/studio/stories` already refused or returned.
 *
 * A guest, or an active member without a Creator grant, gets told which of the two they are. The
 * server refuses either way with `403 CREATOR_REQUIRED`; the copy exists so the refusal is
 * explained before the reader fills in a form that cannot succeed.
 *
 * Signing in happens in place rather than by sending the reader back to the Library modal: the
 * thing they came here to do is create a story, and a round trip through another page loses it.
 * The credential is the same `identifier` the Library accepts, so an address works as well as a
 * handle; the server decides which one it was given.
 */
const account = ref<CommunityUser | null>(null)
const signedOut = ref(false)
const stories = ref<RemoteStory[]>([])
const loading = ref(true)
const failure = ref('')
const creating = ref(false)
const publishing = ref('')
const draft = ref({ title: '', subtitle: '', description: '' })
const credentials = ref({ identifier: '', password: '' })
const signingIn = ref(false)

const canCreateOriginal = computed(() => Boolean(account.value?.capabilities?.can_create_original_story))

async function signIn() {
  if (signingIn.value) return
  signingIn.value = true
  failure.value = ''
  try {
    account.value = await loginCommunityUser({
      identifier: credentials.value.identifier.trim().replace(/^@/, ''),
      password: credentials.value.password,
    })
    credentials.value = { identifier: '', password: '' }
    signedOut.value = false
    await load()
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '登录失败。'
  } finally { signingIn.value = false }
}

async function load() {
  loading.value = true
  failure.value = ''
  try {
    // The account first, because the capability decides which of the three panels below is the
    // honest one. A signed-out visitor is a normal visitor here, not an error.
    account.value = await getCommunityUser()
    signedOut.value = false
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      signedOut.value = true
      loading.value = false
      return
    }
    failure.value = error instanceof Error ? error.message : '无法读取你的账号。'
    loading.value = false
    return
  }
  try {
    stories.value = await listStudioStories()
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '无法读取你的作品列表。'
  } finally { loading.value = false }
}

async function createStory() {
  if (creating.value) return
  creating.value = true
  failure.value = ''
  try {
    const story = await createRemoteStory({
      title: draft.value.title.trim(),
      subtitle: draft.value.subtitle.trim(),
      description: draft.value.description.trim(),
    })
    stories.value = [story, ...stories.value]
    draft.value = { title: '', subtitle: '', description: '' }
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '创建作品失败。'
  } finally { creating.value = false }
}

async function publish(story: RemoteStory) {
  if (publishing.value) return
  publishing.value = story.id
  failure.value = ''
  try {
    const updated = await publishRemoteStory(story.id)
    stories.value = stories.value.map(item => item.id === updated.id ? updated : item)
  } catch (error) {
    failure.value = error instanceof Error ? error.message : '发布失败。'
  } finally { publishing.value = '' }
}

onMounted(() => { void load() })
</script>

<template>
  <main class="community-page studio-page">
    <header class="community-nav">
      <RouterLink class="community-brand" to="/">
        <b>BranchVerse</b>
        <small>创作中心</small>
      </RouterLink>
      <nav class="community-nav-tools">
        <RouterLink to="/">作品库</RouterLink>
      </nav>
    </header>

    <section class="community-shell">
      <div class="community-edition">
        <span>创作中心 · STUDIO</span>
        <span><i></i>{{ stories.length }} 部作品</span>
      </div>

      <p v-if="loading" class="community-panel">正在加载…</p>

      <template v-else>
        <section v-if="signedOut" class="community-panel identity-panel">
          <div>
            <small>创作需要账号</small>
            <h2>先登录，再创建自己的世界</h2>
            <p>阅读不需要账号。创建一部全新作品需要 Creator 资格，我们用它来保证每个世界都有人负责。</p>
          </div>
          <form class="studio-signin" @submit.prevent="signIn">
            <label>邮箱或用户名<input v-model="credentials.identifier" required minlength="2" maxlength="254" autocomplete="username" /></label>
            <label>密码<input v-model="credentials.password" type="password" required minlength="8" maxlength="128" autocomplete="current-password" /></label>
            <button class="button-ink" type="submit" :disabled="signingIn">{{ signingIn ? '正在登录…' : '登录' }}<span>→</span></button>
          </form>
        </section>

        <section v-else-if="!canCreateOriginal" class="community-panel identity-panel">
          <div>
            <small>还不是 Creator</small>
            <h2>你可以续写，也可以从一个节点衍生新世界</h2>
            <p>从零创建 Original 作品需要 Creator 资格；普通成员可以继续任何公开故事的路线，也可以从允许衍生的节点开启自己的 Variant。</p>
          </div>
          <RouterLink class="text-link" to="/">去找一个故事</RouterLink>
        </section>

        <template v-else>
          <section class="community-panel studio-new">
            <div>
              <small>新建作品</small>
              <h2>创建一个新的世界</h2>
              <p>先给它一个名字。作品创建后是草稿，只有你和你发布之后的世界会看到它。</p>
            </div>
            <form class="studio-form" @submit.prevent="createStory">
              <label>作品名<input v-model="draft.title" required minlength="1" maxlength="120" /></label>
              <label>副标题<input v-model="draft.subtitle" maxlength="180" /></label>
              <label>简介<textarea v-model="draft.description" rows="3" maxlength="1200"></textarea></label>
              <button class="button-ink publish" type="submit" :disabled="creating">
                {{ creating ? '正在创建…' : '创建草稿' }}<span>→</span>
              </button>
            </form>
          </section>

          <section class="community-panel">
            <div>
              <small>我的作品</small>
              <h2>{{ stories.length ? `${stories.length} 部作品` : '还没有作品' }}</h2>
            </div>
            <ul class="studio-list">
              <li v-for="story in stories" :key="story.id">
                <div>
                  <b>{{ story.title }}</b>
                  <small>{{ story.node_count }} 个节点 · {{ story.status === 'draft' ? '草稿' : story.visibility === 'public' ? '公开' : '未公开' }}</small>
                </div>
                <button v-if="story.status !== 'published'" type="button" :disabled="publishing === story.id" @click="publish(story)">发布</button>
                <span v-else class="studio-live">已发布</span>
              </li>
            </ul>
          </section>
        </template>

        <p v-if="failure" class="community-panel" role="alert">{{ failure }}</p>
      </template>
    </section>
  </main>
</template>

<style scoped>
.studio-page :deep(.studio-form),
.studio-page :deep(.studio-signin) { display: grid; gap: 14px; margin-top: 18px; }
.studio-page :deep(.studio-form label),
.studio-page :deep(.studio-signin label) { display: grid; gap: 6px; font-size: 11px; letter-spacing: 1px; color: var(--muted); }
.studio-page :deep(.studio-list) { list-style: none; margin: 16px 0 0; padding: 0; display: grid; gap: 12px; }
.studio-page :deep(.studio-list li) { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding-top: 12px; border-top: var(--rule); }
.studio-page :deep(.studio-live) { font-size: 10px; letter-spacing: 1.4px; color: var(--muted); }
</style>
