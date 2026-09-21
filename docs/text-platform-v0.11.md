# BranchVerse v0.11 文本分支小说平台：前后端产品化规划

> Status: **partly implemented**（Phase 0 完成；Phase 1 的正式入口、Phase 3 的 reader aggregate 与 Phase 5 的 event_id/漏斗已落地，见下方进度）
>
> 实现进度（对照 §27）：
>
> - ✅ **Phase 0 — Auth**：v0.10 的 account state / capabilities、两阶段注册、邮箱验证恢复、draft/pending action、password reset 均已实现（见 [account-flow-v0.10](account-flow-v0.10.md) 状态栏）。
> - 🟡 **Phase 1 — 正式前端入口**：Vue Router 已引入，`/` 是 Library、`/story/:storyId/read/:nodeId` 是 Reader，当前节点进入 URL；`src/routerPaths.ts` 负责旧 query 形态兼容；生产 `FrontendStaticFiles` 对未知前端路由回退 `index.html`；正文 byline 显示 handle 而不是账号 UUID；`/lab` 已从主导航撤下。**未完成**：ReadingProgress v2（`visitedNodeIds`/mode）与 Phase 2 的正文布局细节。
> - 🟡 **Phase 3 — Backend Reader API**：`GET /api/v1/stories/{story_id}/reader/{node_id}` 已实现，单事务返回 story/current/choices/lineage/branch_root + 批量 public author summary，复用 visibility policy，前端 reader 已改走它；`choice_select`、`story_open`、`draft_started`、`route_backtrack` 已进入客户端事件词汇且前端会真发（`src/composables/useCommunity.ts`，每次上报带 `event_id` 幂等键）。**未完成**：API 形态的 metrics 端点（当前只有 CLI）。
> - 🟡 **Phase 5 — 埋点与运行监测**：`event_id` 幂等（migration 5 + 部分唯一索引 + `INSERT OR IGNORE`，跨 worker/重启有效）与 `app/product_metrics.py`（`python -m app.product_metrics`，3 条只读 SELECT，输出阅读/创作漏斗与 session 口径转化率）已落地。**未完成**：结构化 request log + `request_id`、外部 `/health` 监测、mail/backup 指标与告警。
> - ⬜ **Phase 2 / 4 / 6**：正文布局收尾、Composer 产品化与真人内容测试未完成。
>
> Precondition: [v0.10 账号体系重构](account-flow-v0.10.md) 完成或至少完成注册两阶段、账号 capability 与 pending action 恢复。
>
> Goal: 把当前“community preview”收敛成一个普通用户可以直接使用的 **文本分支小说网站**，验证“阅读 → 选择 → 探索其他分支 → 从这里续写 → 发布 → 被其他人阅读”这个核心循环。
>
> Next reader layer: [v0.12 沉浸阅读、故事地图、世界系谱与搜索](reader-experience-v0.12.md)。v0.11 先完成文本核心闭环，v0.12 再把同一套 Story/Node 数据扩展成 Interactive / Immersive / Map / Lineage / Search 五种消费能力。
>
> Architecture guardrails: [2026-09-18 架构审计](architecture-audit-2026-09-18.md) 与 [Architecture Evolution Principles](architecture-evolution.md)。
>
> Out of scope: AI 视频、视觉小说资产管线、影游、游戏引擎、推荐模型、PostgreSQL、Redis、微服务、复杂社交关系、完整创作者后台。

---

# 0. 这一阶段到底要证明什么

BranchVerse 的长期路线可以是：

~~~text
文本分支小说
    ↓
互动视觉故事
    ↓
AI 互动故事 / 视频
    ↓
影游 / 互动游戏
    ↓
叙事模型与多模态生成
~~~

但 v0.11 只回答一个问题：

> **文本故事本身的“分支 + 社区续写”机制，用户到底会不会主动玩、主动探索、主动创作？**

因此当前前后端都要围绕同一个核心闭环设计：

~~~text
发现故事
    ↓
开始阅读
    ↓
到达选择点
    ↓
选择已有路线
    ↓
继续阅读
    ↓
回到分支点探索其他路线
    ↓
产生“我想让它这样发展”的想法
    ↓
从这里续写
    ↓
登录 / 注册 / 验证
    ↓
发布
    ↓
其他人读到这条路线
~~~

如果这个闭环不能自然发生，后面的图片、语音、视频和自研模型都没有必要提前做。

---

# 1. 当前代码：哪些保留，哪些停止扩张

## 1.1 保留，不重写

以下已经足够支撑文本平台，继续沿用：

### 前端

- Vue 3 + TypeScript + Vite；
- domain/ 的 narrative / ranking / outbox 纯规则；
- StoryDataSource adapter 边界；
- useReader；
- useComposer；
- publication outbox；
- localStorage 安全写入 guard；
- 现有 route ranking；
- 现有 typed API boundary。

### 后端

- FastAPI 单体服务；
- SQLite；
- 单实例 Railway 部署；
- routers / services / repository 分层；
- provenance 模型；
- Idempotency-Key 发布；
- visibility；
- likes / plays / completions；
- migration + backup；
- auth / rate limit / bot check；
- Docker / CI / audit。

### 数据模型

继续使用：

~~~text
Story
Node
parent_id
branched_from_node_id
branch_root_node_id
branch_depth
kind = canon | community | personal
~~~

这套结构未来升级到视觉故事时仍然可用，不需要为了当前 UI 重建数据库。

---

## 1.2 暂停继续扩张

v0.11 不做：

- PostgreSQL；
- Redis；
- WebSocket；
- 多 worker；
- 微服务；
- 实时协作；
- 评论区；
- 私信；
- follow；
- 推荐算法；
- 复杂创作者等级；
- 原生 App；
- AI 视频；
- 图像生成；
- 角色长期记忆；
- 世界模型；
- Agent 群；
- 自研生成模型。

当前瓶颈不是基础设施容量，而是产品闭环没有经过真人验证。

---

# 2. 最大的前端问题：现在还是“工程演示页”

当前 CommunityApp 里仍有大量只适合开发者看的信息，例如：

- “API ONLINE”；
- “SERVER-BACKED COMMUNITY PREVIEW”；
- “SQLite”；
- “两台电脑可以共同创造同一个故事世界”；
- 原始 provenance id；
- branch_root_node_id；
- branched_from_node_id；
- 深度 D1/D2 的工程表达。

这些信息证明系统能运行，但普通读者并不关心。

v0.11 的前端原则：

> **用户看到故事，不看到系统。**

内部仍然保存完整 provenance，但 UI 只展示用户能理解的东西：

~~~text
官方故事
社区续写
来自「她没有登上列车」
作者 @槐序
1.2k 阅读 · 83 喜欢
~~~

而不是：

~~~text
branch_root_node_id = node-a3ff2...
branched_from_node_id = node-91ef...
depth = 2
~~~

---

# 3. 前端最终信息架构

当前的：

~~~text
/                     local demo
/?mode=community       community preview
/?mode=community&story=...
~~~

应逐步退出正式产品入口。

v0.11 推荐引入 Vue Router，把正式产品变成唯一主入口。

## 3.1 正式路由

~~~text
/                               故事发现 / 作品库
/story/:storyId                 从故事开篇进入阅读
/story/:storyId/read/:nodeId    深链接到一个具体节点（互动阅读）
/verify-email?token=...         邮箱验证
/reset-password?token=...       密码重置
~~~

节点深链接**直接采用 v0.12 的 `/read/:nodeId` 形态**，不用 `/story/:storyId/:nodeId`。

理由：当前产品还没有 Vue Router，裸形态从未对外暴露过，所以现在采用 `/read/:nodeId` 不产生任何
迁移成本；反之若 v0.11 先用裸形态、v0.12 再改，那条 redirect 会因为已经有人分享过 URL 而变成
**永久兼容契约**。v0.12 的 `/immersive/:nodeId`、`/map`、`/lineage` 届时是纯新增。

`/verify-email` 与 `/reset-password` 这两条**取代** v0.10 §8.1 / §10.5 的 query 形态
（`/?mode=community&verify=<token>`、`?reset=<token>`）。v0.10 当时明确写了"不必改成单独路由"，
那是因为它不引入 Router；这里改了，所以 Router slice 必须承接过渡窗口：

~~~text
部署前已发出的邮件仍带旧形态链接
→ 兼容窗口 = 配置的 token TTL（BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES，默认 24h）
→ 该窗口内旧 query 形态必须继续可用（接受并转跳到新路由）
~~~

这是有期限的兼容，不是永久契约：过了 token TTL 就可以移除。窗口跟着**配置值**走而不是写死 24h，
否则运维把 TTL 调高后，兼容期会比 token 实际寿命短，用户手里的有效链接会 404。

与上面 `/read/:nodeId` 的情况相反——那边从未暴露过所以不需要兼容，这边已经写进真实邮件里了所以需要。

暂时不需要：

~~~text
/profile/:user
/settings
/notifications
/admin
~~~

账号操作继续使用 modal 即可。

### 3.1.1 Production deep-link contract

引入 Vue Router 不能只改前端。

当前生产镜像由 FastAPI `StaticFiles(html=True)` 提供静态文件，它不会自动把任意 `/story/... /search /studio/...` 路径回退到 `index.html`。

Router slice 必须同时实现：

- HTML navigation fallback 到 `index.html`；
- `/api/*`、`/health`、docs/OpenAPI 不被 fallback；
- 静态 asset 404 仍然是真 404；
- direct URL open / refresh / back / forward 测试。

否则开发环境里能点开的 Vue Router 页面，部署后直接刷新会 404。

---

## 3.2 原 local-first demo 怎么处理

不要在正式导航里继续出现“本地 Demo”。

建议：

1. CommunityApp 成为正式 App；
2. 原 local-first App 移到 legacy / lab 入口；
3. 生产首页不再让用户选择“本地版 / 社区版”；
4. 保留原代码和测试，直到确认没有迁移价值，再决定是否删除。

建议目录：

~~~text
src/
  app/
    AppShell.vue
  views/
    LibraryView.vue
    ReaderView.vue
    VerifyEmailView.vue
    ResetPasswordView.vue
  legacy/
    LocalPrototype.vue
~~~

v0.11 不要求立即搬完所有文件；先建立新入口，再逐步迁移。

---

# 4. 首页 / 作品库应该怎么写

首页的唯一任务：

> **让用户快速找到一个想读的故事并开始。**

不要在首页解释技术架构。

## 4.1 页面结构

~~~text
BranchVerse

每个选择，都是新的故事。

[继续上次阅读]          <- 有本地阅读进度时显示

精选故事
┌────────────────────┐
│ 雨夜列车             │
│ 一次错过，会产生多少种人生？ │
│ 悬疑 · 情感 · 12 条路线     │
│ [开始阅读]           │
└────────────────────┘

最新社区续写
...
~~~

第一阶段甚至可以只有 1–3 个故事。

**内容少时不要伪装成“大平台”。**

---

## 4.2 Story Card

至少显示：

- 标题；
- 一句话简介；
- tags；
- 节点数 / 社区路线数；
- 阅读数；
- CTA。

不要显示：

- owner UUID；
- root node id；
-数据库/服务器信息。

---

## 4.3 阅读进度

v0.11 加一个轻量的本地阅读进度：

~~~text
branchverse:reading-progress:v1
~~~

建议结构：

~~~ts
type ReadingProgress = {
  storyId: string
  nodeId: string
  path: string[]
  updatedAt: string
}
~~~

用途：

- 首页“继续阅读”；
- 刷新后回到当前节点；
- 不要求登录；
- 不写服务器。

这符合“play first”的原则。

---

# 5. Reader：整个产品最重要的页面

Reader 必须优先于创作后台。

目标：

> 打开以后 90% 的视觉注意力在故事正文和“接下来怎么办”。

## 5.1 推荐布局

桌面：

~~~text
← 作品库                故事标题

官方路线 / 社区续写
当前章节标题

正文……
正文……
正文……

接下来呢？

[ 她选择留下 ]
  @作者 · 1.2k 阅读 · 83 喜欢

[ 她登上最后一班列车 ]
  官方路线

[ 十年后再见 ]
  @作者 · 416 阅读

+ 从这里续写
  开启另一个世界
~~~

移动端：

- 单列；
- 正文优先；
- 选择卡片全宽；
- 创作按钮放在选择列表后；
- 不固定复杂侧栏。

---

## 5.2 路线来源怎么展示

保留 provenance，但人类化：

~~~text
这是一条社区续写
从「她没有登上列车」开始分叉
作者 @槐序
~~~

路线树可以作为“查看故事地图”的次级功能，不要常驻 Reader 主界面。

---

## 5.3 返回和浏览历史

正式 URL 必须跟随当前 node：

~~~text
/story/rain-train/read/node-xxx
~~~

选择一个分支时 push router history。

这样：

- 浏览器返回键自然可用；
- 可以复制当前剧情链接；
- 邮件/聊天分享后能直接打开当前节点；
- 刷新不丢当前阅读位置。

Reader 内自己的 path 仍用于展示路线历史，但不要与浏览器 history 对抗。

---

# 6. 分支选择 UI

当前 listChoices + ranking 的后端能力保留。

产品上分三类：

~~~text
官方路线
社区热门
社区最新
~~~

第一版不必提供三个明显的排序按钮一直占空间。

推荐：

1. 官方路线优先显示；
2. 社区续写按 hot 排；
3. 用户点击“更多路线”后才出现“热门 / 最新”。

原因：普通读者首先想读故事，不是操作一个排行榜。

---

# 7. 创作流程：降低到最低摩擦

当前 Composer 的工程模型是对的，但字段语义要变得像“续写故事”。

## 7.1 入口

统一使用：

> **从这里续写**

不要：

- Create server branch；
- fork；
- branch root；
- publish node。

---

## 7.2 第一版编辑器

推荐：

~~~text
从「她转身走进雨里」继续

这个选择叫什么？
[ 她决定追上去                       ]

接下来发生了什么？
┌─────────────────────────────────┐
│                                 │
│                                 │
└─────────────────────────────────┘

路线标题（可选）
[                                   ]

□ 这是一个结局

[发布续写]
~~~

内部仍然映射：

~~~text
choiceLabel
body
title
ending
derivationPermission
~~~

当当前 Story 的 `derivation_policy=open` 时，在“更多设置”中提供一个**默认关闭**的站内衍生授权：

~~~text
□ 允许其他人在 BranchVerse 内基于这条续写开启独立世界
  会保留这条路线和你的作者署名。
~~~

原因：Story owner 允许 Variant，不等于 community author 自动同意自己的正文成为独立 Variant 的来源。

若不勾选，仍可正常发布 community route，只是该 node 的 `derivation_permission=story_only`。

---

## 7.3 title 是否必填

后端暂时可以继续要求 title。

前端可以把它变成可选：

如果为空：

1. 从 choiceLabel 生成；
2. 或正文首句截断生成。

例如：

~~~text
title = choiceLabel.slice(0, 60)
~~~

这样减少一个必填字段，不需要改数据库。

---

## 7.4 AI 按钮先留接口，不实现

v0.11 可以在组件结构上预留：

~~~text
[帮我起草]
~~~

但默认隐藏 / feature flag off。

真正加入 AI 文本生成应该发生在**文本闭环已经有人使用之后**。

否则无法判断：

- 用户喜欢“分支小说”；
- 还是只喜欢“点一下 AI 生成”。

---

# 8. Auth 如何嵌进产品

账号系统按 [v0.10](account-flow-v0.10.md) 实现。

Reader 永远允许匿名阅读。

需要身份的动作：

~~~text
点赞
从这里续写
发布续写
开启另一个世界
~~~

其中建议：

- 点赞：有 session 即可；
- 发布 community route：必须 active / verified；
- 从现有路线开启 Variant Story：active / verified Member 即可，但源 Story 必须允许衍生；
- 从零创建 Original Story：只有 Creator。

关键体验：

~~~text
用户写完
→ 点击发布
→ 注册
→ 邮箱验证
→ 回原页面
→ 自动发布刚才的草稿
~~~

账号系统不能把用户从故事里“带走”。

---

# 9. Story 有两种创建方式：Original 与 Variant

v0.11 不允许普通账号凭空创建 Original Story，但允许所有 active Member 从允许衍生的剧情节点创建独立 Variant Story。

~~~text
Member
├─ 当前 Story 内“从这里续写”
│   └─ community route
│
└─ “从这里开启另一个世界”
    └─ Variant Story
         ├─ own Canon
         └─ own community routes

Creator
└─ “创建原创故事”
    └─ Original Story
~~~

因此 Creator 的特权不是“拥有 Story”，而是：

> **可以从零创建 Original Story。**

普通 Member 从已有世界衍生 Variant 后，同样成为新 Story owner，并可以维护那个变体世界自己的 Canon。

系统由两张互相嵌套的图构成：

~~~text
Story Derivation Graph
+
Node Narrative Graph
~~~

Reader 对用户展示两个不同动作：

~~~text
[从这里续写]
→ 仍在当前世界

[开启另一个世界]
→ 创建独立 Variant Story
~~~

产品 UI 不使用 fork 术语。

Story 当前仍承担“故事世界 / 宇宙的最小单位”，暂不新增 Universe 表。完整的 Story provenance、derivation policy、权限、Studio、API、数据库迁移和测试见：

> [Creator / Story World 子系统规划](creator-system-v0.11.md)

---

# 10. 前端代码结构

目标不是为了“漂亮架构”搬文件，而是让页面职责清楚。

推荐逐步收敛到：

~~~text
src/
  main.ts
  router.ts

  views/
    LibraryView.vue
    ReaderView.vue
    VerifyEmailView.vue
    ResetPasswordView.vue

  components/
    StoryCard.vue
    ReaderHeader.vue
    StoryBody.vue
    RouteChoiceCard.vue
    RouteChoices.vue
    BranchComposer.vue
    AuthModal.vue

  composables/
    useAuth.ts
    useAuthSync.ts
    useReader.ts
    useReadingProgress.ts
    useComposer.ts
    useCommunity.ts

  adapters/
    apiStorySource.ts
    localStorySource.ts

  domain/
    dataSource.ts
    routes.ts
    ranking.ts
    outbox.ts
    storyTools.ts

  storage/
    readingProgressStorage.ts
    pendingActionStorage.ts
    outboxStorage.ts
~~~

不要求一次移动所有旧文件。

---

# 11. 状态管理：暂时不要引入 Pinia

v0.11 不需要为了“正规”再加一个状态库。

继续使用 composables 即可。

全局只需要少数长期状态：

- auth；
- 当前 reader；
- draft；
- pending action。

如果未来页面明显增多、状态跨多个独立 view 大量共享，再评估 Pinia。

现在增加它只会制造一次无产品收益的迁移。

---

# 12. 后端：继续单体，不重写

目标形态：

~~~text
FastAPI
  routers/
      auth.py
      stories.py
      interactions.py

  services/
      auth.py
      verification.py
      stories.py
      interactions.py

  repository.py
      AccountRepository
      StoryRepository
      InteractionRepository

SQLite
~~~

不拆服务。

不换 ORM。

不改数据库，只为了“看起来更现代”。

---

# 13. 后端当前最值得补的：Reader 聚合接口

当前社区 Reader 每移动一次，需要并行请求：

1. get node；
2. list choices；
3. lineage。

即使并行，也意味着一次点击触发 3 个 HTTP round trip。

Railway 上真实网络延迟会比本地明显。

建议新增一个专门服务 Reader 的聚合接口：

~~~http
GET /api/v1/stories/{story_id}/reader/{node_id}?ranking=hot
~~~

返回：

~~~json
{
  "story": {
    "id": "rain-train",
    "title": "雨夜列车"
  },
  "node": {},
  "choices": [],
  "lineage": {
    "ancestors": [],
    "branch_root": null
  }
}
~~~

要求：

- 一个 service transaction / connection；
- counters 批量查询；
- 不能产生 N+1；
- 保留原 endpoints，避免一次性破坏其他调用方。

前端 Reader 以后优先使用这个 endpoint。

---

# 14. 后端必须补作者公开信息

当前 NodeOut 主要返回：

~~~text
author_id
~~~

前端最终很容易显示成：

~~~text
@user-<uuid>
~~~

这不是产品可接受的作者身份。

v0.11 给公开 node 增加安全的作者摘要：

~~~json
{
  "author": {
    "id": "user-...",
    "handle": "槐序",
    "display_name": "槐序"
  }
}
~~~

绝对不要返回：

- email；
- email_verified_at；
- session；
- account 内部字段。

Repository 应批量查询作者，不能对 choices 每个 node 单独查一次。

---

# 15. API：哪些保留

现有故事 API 的语义尽量不动：

~~~text
GET  stories
GET  story
GET  node
GET  choices
GET  lineage
POST node / publish
PUT/POST like
POST events
~~~

v0.11 新增的主要能力：

~~~text
GET /stories/{story_id}/reader/{node_id}
~~~

以及 v0.10 auth 接口。

不要为了 URL 漂亮重写整套 API。

产品 URL 和 API URL 没必要长得一样。

---

# 16. 数据闭环：现在必须开始埋点

v0.11 需要埋点，但目的不是做一套“数据平台”，而是让第一轮真人测试不再只靠主观感觉。

这里先区分三个概念：

~~~text
产品埋点 Product Analytics
→ 回答：用户有没有读、选、回看、续写、发布？

运行日志 Logs
→ 回答：某次请求为什么失败？某封邮件为什么没发出去？

线上监控 Monitoring / Alerting
→ 回答：服务现在是不是坏了？要不要立刻处理？
~~~

三者不能混在一张 events 表里，也不应该为了“实时大屏”引入复杂基础设施。

---

## 16.1 这一阶段的数据问题

v0.11 只需要回答五个问题：

1. 用户打开故事后，会不会真的继续读？
2. 到选择点后，会不会做选择？
3. 做完一个选择后，会不会主动探索第二条路线？
4. 哪些节点最容易让用户产生“我想续写”的冲动？
5. 点了“从这里续写”的人，最后有多少真的发布？

这些问题直接决定 BranchVerse 的文本玩法是否成立。

DAU、MAU、复杂留存、用户画像、推荐特征，在样本很小的时候都不是当前重点。

---

## 16.2 v0.11 必须记录的事件

现有事件已经有：

- play；
- complete；
- branch_open；
- branch_publish（服务端）。

v0.11 增加：

### story_open

用户真正进入一个故事时记录一次。

用途：

~~~text
首页曝光 → story_open
~~~

如果 v0.11 不记录首页曝光，就先只把 story_open 当阅读漏斗起点，不必为了完整漏斗新增 impression 系统。

### choice_select

用户点击一个已有剧情选择时记录。

推荐仍使用现有 events 表：

~~~text
event_type = choice_select
story_id   = 当前 story
node_id    = 被选择的目标 node
session_id = 当前匿名阅读 session
~~~

不必为 from_node_id 立即加数据库字段，因为目标 node 的 parent_id 就是这次选择发生的位置，可以在分析时从 narrative graph 推回来源。

### route_backtrack

用户主动返回上一个节点或重新探索路线时记录。

用途：

> 区分“用户读完就走”和“用户开始主动探索故事图”。

如果第一版实现成本明显增加，可以延后；choice_select + 同 session 的节点序列已经能近似推导一部分回溯行为。

### draft_started

用户第一次真正开始输入续写正文时记录一次。

不要每次键盘输入都记录。

### publish_attempt / publish_success

publish_success 可以继续由现有 branch_publish 代表。

是否增加 publish_attempt 取决于前端能否稳定区分：

- 用户点了发布；
- 因 auth/verification 被打断；
- 真正向服务器发起 publication。

若加入，只记录状态和错误类别，不记录正文。

---

## 16.3 不要埋什么

Analytics 中禁止记录：

- 密码；
- session cookie；
- 邮箱验证 token；
- password reset token；
- 完整邮箱；
- 用户输入的故事正文；
- composer draft；
- GeeTest token；
- HTTP Authorization/Cookie header；
- 原始异常堆栈。

故事正文已经作为产品内容存在于 nodes 表，不需要再复制一份进 analytics。

未来做 AI 训练数据时，应另建明确的数据导出/数据集构建流程，而不是直接把 analytics 表当训练集。

---

## 16.4 Session 与匿名用户

匿名阅读也必须能形成完整漏斗。

沿用当前浏览器侧 sessionId：

~~~text
anonymous session
    ↓
story_open
    ↓
play
    ↓
choice_select
    ↓
branch_open
~~~

如果用户后来登录：

- 后续事件可以同时带 user_id；
- 不必强行把之前所有匿名行为 retroactively 绑定到账号；
- v0.11 先按 session 观察行为即可。

避免为了“跨设备用户画像”增加复杂 fingerprinting。

---

## 16.5 第一阶段真正看哪些指标

### 阅读漏斗

~~~text
story_open
    ↓
first choice_select
    ↓
second choice_select
    ↓
complete
~~~

关注：

- story_open → 首次 choice_select 转化率；
- 平均每 session 选择次数；
- route completion rate；
- 中途退出最多发生在哪些 node。

### 路线探索

关注：

- 单 session 访问不同 node 数；
- 单 session 访问不同 ending 数；
- 是否在同一个分支点尝试多个 child；
- 完成一条路线以后是否继续探索。

最关键的早期信号之一：

> **用户是否会自发打开第二条路线。**

### 创作漏斗

~~~text
branch_open
    ↓
draft_started
    ↓
publish_attempt
    ↓
branch_publish
~~~

关注：

- node view → branch_open；
- branch_open → draft_started；
- draft_started → publish；
- 哪些 node 的创作转化最高。

### 账号阻塞漏斗

v0.10 完成后补：

~~~text
publish intent
    ↓
register
    ↓
verification-pending
    ↓
verified
    ↓
publish success
~~~

如果大量用户死在 verification-pending，就说明账号链路仍然在杀创作转化。

---

## 16.6 事件必须有稳定语义

同一个 event type 以后不能今天表示“按钮点击”，明天又表示“接口成功”。

每个事件在代码旁边或单独文档明确：

~~~text
事件名
触发时机
最多触发几次
匿名是否允许
node_id 表示什么
失败是否记录
~~~

例如：

~~~text
branch_open
触发：用户真正打开续写编辑器
不是：按钮在页面上出现
不是：鼠标经过按钮
~~~

这样以后数据才可比较。

---

# 17. Analytics 的实现方式：保持极简

## 17.1 继续用当前 events 表

第一批 5–20 个测试用户，没有理由引入第三方 analytics 平台或数据仓库。

继续使用 SQLite 的 events 表即可。

### 17.1.1 ✅ event_type 的 CHECK 约束已移除（Phase 5 的前置条件已解决）

“继续用当前 events 表”不等于“零迁移”。events 表原先带一条：

~~~sql
event_type TEXT NOT NULL CHECK (event_type IN ('play', 'complete', 'branch_open', 'branch_publish'))
~~~

而 v0.11 + v0.12 规划要新增的事件类型合计约 20 个（`story_open`、`choice_select`、
`draft_started`、`reader_mode_enter`、`map_open`、`search_submit`、`variant_story_created`……）。
SQLite **不能** ALTER 一条 CHECK 约束，唯一路径是 12 步表重建（建新表 → 拷数据 → drop → rename）——
即每个里程碑背一次重建，而漏掉的那次会在生产环境而不是 review 里失败。

**方案 A 已实现**（migration 4，`_event_type_check_removed`）。决定性论据不是“少写迁移”，而是失败半径：

> `StoryService.create_node` 在**发布事务内部**写它的 `branch_publish` 事件，而
> `test_publish_event_failure_rolls_back_node_and_retry_key` 证明 events 插入被拒时节点会一起回滚。
> 所以一条过期的 CHECK 不是“少一条埋点”，而是**“没人能发布”**。

方案 B（保留 CHECK、每里程碑重建）因此被否掉：它把产品里改动最频繁的枚举，变成每次改动都要付一次
表重建的税，而漏付的代价落在发布路径上。

重建里三个刻意的细节（详见 migration docstring）：

1. **不需要 `PRAGMA foreign_keys=OFF`**：没有任何表对 `events` 建外键，它永远只是子表。这一点必须核实，
   因为迁移框架在 `BEGIN IMMEDIATE` **之前**就打开了该 pragma，而它在事务内是 no-op，框架无法为单条
   迁移临时关掉它。
2. **恢复 `sqlite_sequence`**：AUTOINCREMENT 的意义是承诺 id 永不复用，而普通重建会把它悄悄降级成
   `max(存活 id)`——删过行就更低。v0.12 §18 计划把 `event_id` 交给客户端做去重，复用 id 会是真问题。
3. **两个索引随表重建**：`idx_events_node_type`、`idx_events_story_type`。索引属于表，drop 表就一起没了。

> ⚠️ 现有的 fresh-DB / upgraded-DB 一致性测试
> （`test_a_fresh_database_and_an_upgraded_one_end_up_identical`）**看不到这个约束**：它比较的是
> `PRAGMA table_info` 的列和 `PRAGMA index_list` 的索引，CHECK 两者都不在里面。所以
> `tests/test_event_types.py` 单独对 fresh 和 upgraded 两条路径断言 DDL 里没有 CHECK，并以
> “迁移前的 fixture DDL 里确实有 CHECK”作反证，防止这条断言空转。

#### 枚举的单一来源

同时修正一处此前的表述：本节与审计报告 §2.11 原先把 `EventType` 缺 `branch_publish` 称为“既存脱节”
（引 `code-audit-2026-09.md` §2.4-4）。**这个说法是错的**——那不是脱节，是机制：

~~~text
CLIENT_EVENT_TYPES   客户端可以声称发生了什么 → EventIn.event_type；非法值在边界上就是 422
SERVER_EVENT_TYPES   只有服务端能确立的事实   → branch_publish 喂 hot_score
~~~

如果客户端可写的集合包含 `branch_publish`，任何匿名请求就能自报发布成功、给自己的故事加热排名。
`test_clients_cannot_report_publication_or_cross_story_events` 已经钉住了这一点。

真正的缺陷是三条，都已修：

1. **两个集合没有名字，意图不可见** → 新增 `server/app/event_types.py`，用两个 Literal 显式分开；
2. **`services/stories.py` 用裸字符串 `"branch_publish"` 写入**，绕开一切检查 → 改用 `BRANCH_PUBLISH` 常量；
3. **没有测试钉住“服务端专属”这个列表** → `test_a_client_cannot_report_any_server_only_event_type`
   按 `SERVER_EVENT_TYPES` 参数化，将来新增第二个服务端类型自动被覆盖，不需要有人记得补测试。

DB 层的拦截没有消失，而是移到了唯一的写入口：`InteractionsRepository.insert_event` 是这张表唯一的
INSERT，遇到未知类型就抛错。对拼写错误来说这比 CHECK 更早、更准——它在写下错别字的那次运行里报错，
而不是在生产环境抛 IntegrityError，更不是被存进去然后在所有读它的聚合里静默缺席。

**Phase 5 加埋点时的动作**：在 `app/event_types.py` 的 `ClientEventType` 里加一项。就这一处——
`EVENT_TYPES` 由 `get_args` 派生，`EventIn` 按名字引用 `ClientEventType`，`insert_event` 的运行时守卫
读同一个元组，数据库侧不再有任何副本，因此**不触发迁移**。

> ⚠️ 未收口的部分：前端还有两份客户端枚举的副本，`src/domain/dataSource.ts:27` 与
> `src/communityApi.ts:211`，都是 `'play' | 'complete' | 'branch_open'`。两份都正确地不含
> `branch_publish`，所以这不是安全问题，但意味着一个跨栈的新事件类型目前要改三处。
> 合理的收口位置是 `src/types.ts`（依赖链的最底层）。本次没有动它：这两个文件所在的目录正被另一个
> 改动占用，且它属于前端边界而非本 slice。Phase 5 实现时应一并处理。

需要的分析方式：

~~~text
SQLite query
→ Python analysis script
→ CSV / Markdown summary
~~~

建议新增：

~~~text
server/scripts/product_metrics.py
~~~

输出至少：

- unique sessions；
- story opens；
- choice selections；
- completion rate；
- average choices per session；
- branch_open count；
- published branches；
- branch_open → publish conversion；
- top branch-triggering nodes。

第一阶段跑一次命令就能看到结果即可。

---

## 17.2 暂时不做实时产品 dashboard

产品 analytics **不需要秒级实时**。

真人测试阶段：

- 测试结束后跑一次；
- 每天跑一次；
- 每批用户后跑一次；

都足够。

不要现在做：

- 实时 DAU 面板；
- ClickHouse；
- Kafka；
- Redis Streams；
- 自建 Mixpanel；
- 独立数据仓库；
- BI 平台。

真正有几十、几百日活以后，再决定是否把产品事件发送到专门 analytics 系统。

---

## 17.3 未来训练叙事模型时的数据价值

未来真正有价值的是这种样本：

~~~text
故事上下文
+ 当前 node
+ 可选 routes
+ 用户实际选择
+ 是否继续阅读
+ 是否回退
+ 是否触发续写
+ 续写最终是否被其他用户选择
~~~

它能用于：

- narrative ranking；
- branch preference；
- continuation quality evaluation；
- 用户选择预测；
- 后续生成模型 preference tuning。

所以现在最重要的是**事件语义稳定、故事图关系稳定、时间顺序可信**，而不是数据规模看起来很大。

---

# 18. 线上监测：这个需要接近实时

产品埋点可以一天后看，线上事故不能。

v0.11 对外测试以后至少需要监测：

~~~text
服务健康
请求错误
请求延迟
Railway 重启
Volume 空间
SQLite 备份
邮件发送
~~~

---

## 18.1 第一层：服务存活

现有：

~~~text
GET /health
~~~

继续保留。

外部监测至少定时访问这个地址。

告警条件建议：

- 连续 2–3 次失败；
- 或持续数分钟不可用。

不要因为一次瞬时失败就疯狂报警。

---

## 18.2 第二层：HTTP 错误与延迟

后端增加结构化请求日志，至少包含：

~~~text
request_id
method
route template
status_code
duration_ms
timestamp
~~~

不要把完整 query string 无脑写日志。

尤其：

~~~text
verify-email?token=...
reset-password?token=...
~~~

日志必须避免把敏感 token 原样记录下来。

第一阶段重点观察：

- 5xx；
- reader endpoint latency；
- auth failures 的类别；
- publication failures；
- mail failures。

建议告警不是按单次 500，而是按一个短窗口的错误率。

例如可从“5 分钟内有足够请求且 5xx 占比明显异常”开始，再根据真实流量调整；低流量阶段更实用的是直接关注连续 5xx 和关键接口失败。

---

## 18.3 第三层：关键依赖健康

### 邮件

邮件是当前最容易出现“网站看着正常、实际用户卡死”的依赖。

至少记录：

~~~text
verification_mail_send_success
verification_mail_send_failure
password_reset_mail_send_success
password_reset_mail_send_failure
~~~

这里属于 operational metrics/logs，不要混进用户行为 analytics。

出现连续发送失败时应告警。

### Volume

至少关注：

- 剩余空间；
- 数据库文件持续异常增长；
- Railway volume 是否仍挂载。

建议在空间达到明显风险区间前报警，例如 80% 左右开始提示，而不是等写满。

### Backup

当前数据库每 6 小时备份一次、保留最近 8 份，但备份仍位于同一 Volume。

至少监测：

~~~text
last_backup_success_at
latest_backup_age
backup_failure
~~~

如果超过两个正常备份周期仍没有成功备份，应视为异常。

另一个阶段性任务仍然是：

> 增加 off-site backup，避免整个 Railway Volume 丢失时数据库和备份一起消失。

---

## 18.4 第四层：应用级健康

/health 只能证明进程活着，不代表核心能力都能用。

不建议把所有外部服务都塞进 /health，否则 Resend 临时故障可能让 Railway 误判整个应用要重启。

更合理：

### liveness

~~~text
/health
~~~

只回答：

> 进程和基础数据库是否可工作。

### operational checks

单独记录/监控：

- mail send failures；
- backup failures；
- database write failures；
- event ingestion failures。

以后有需要再增加：

~~~text
/ready
~~~

但 v0.11 不必为了形式先做一套 Kubernetes 风格探针。

---

# 19. Logging：要能定位问题，但不要泄露用户数据

日志建议统一为结构化日志。

至少区分：

~~~text
INFO
WARN
ERROR
~~~

典型：

### INFO

- deployment/version startup；
- migration complete；
- backup complete；
- mail sent；
- publication success。

### WARN

- rate limit triggered；
- bot honeypot hit；
- invalid token；
- publication conflict；
- near-full disk（如果应用能获取）。

### ERROR

- mail provider unreachable；
- backup failed；
- database operation failed；
- unexpected 5xx；
- bot provider degraded/fail-open。

不要在日志中记录：

- 密码；
- cookie；
- 原始验证 token；
- reset token；
- story draft；
- 完整请求 body。

给每个请求一个 request_id，前端如果遇到真正的服务端异常，未来可以显示一个短错误编号，方便从日志定位。

---

# 20. 第一阶段的数据与监控架构

v0.11 目标架构保持简单：

~~~text
                    ┌─────────────────────┐
Browser ───────────→│ FastAPI + SQLite    │
                    │                     │
                    │ stories / accounts  │
                    │ events              │
                    └─────────┬───────────┘
                              │
                 ┌────────────┴────────────┐
                 │                         │
          product analytics           operational logs
                 │                         │
        SQLite events table        Railway / app logs
                 │                         │
        product_metrics.py          health / alerts
                 │
        CSV / Markdown report
~~~

现在不要额外部署：

- analytics server；
- metrics database；
- log aggregation cluster；
- message queue。

如果后续真实流量增长，再把这三个出口分别替换，业务代码的事件语义不需要变化。

---

# 21. 数据质量比数据量重要

每个新增埋点必须有测试。

至少验证：

- 正确操作会触发一次；
- 重复 render 不会重复触发；
- navigation race 不会重复记 choice；
- telemetry 失败不会阻塞阅读；
- rate limit 仍然保护匿名 events endpoint；
- private/personal 数据不会因为 analytics 泄露。

前端事件应尽量由用户动作或成功状态驱动，而不是组件 mount 数量驱动。

例：

~~~text
错误：
ReaderView mounted → complete

正确：
真正进入 ending node 且该 session 尚未记录 → complete
~~~

---

# 22. 后端内容权限

权限必须区分 **账号能力** 与 **资源所有权**。

## 普通 active Member

可以：

- 阅读可见 Story；
- 点赞；
- 在 `branch_policy=open` 的 published Story 内创建 community route；
- 从别人的 community route 继续写；
- 在 `derivation_policy=open` 且 source content 可衍生时创建 Variant Story；
- 维护自己拥有的 Variant Story Canon。

不能：

- 凭空创建 Original Story；
- 修改别人 Story 的 Canon；
- 修改别人已经发布的 Node；
- 改写 provenance。

## Creator

在 Member 能力之外：

- 可以从零创建 Original Story。

CreatorGrant **只控制创建新的 Original Story**。

Creator 创建 Original 以后，即使未来 grant 被撤销，既有 Story 的管理权仍由 `owner_id` 决定；如果平台需要禁止某个 owner 继续写入，应使用独立的 suspension/moderation 机制，而不是滥用 CreatorGrant。

## Story Owner

不论 Story 是 Original 还是 Variant，owner 都可以在 Story lifecycle/policy 允许时：

- 编辑 draft metadata；
- 写自己的 Canon；
- publish/archive；
- 管理 branch_policy；
- 管理 derivation_policy。

完整 Creator/Variant 规则见 [Creator / Story World 子系统规划](creator-system-v0.11.md)。

---

# 23. 内容修改、治理与删除：保留 Graph identity

不要在 v0.11 做完整 version history，但“管理员隐藏某个 node”必须有真实的数据语义，不能只写一句产品要求。

第一版最低模型：

~~~text
moderation_state = active | hidden | redacted
~~~

适用于至少 Node；Story 级治理与 Creator/Variant lifecycle 一起落地。

规则：

- hidden/redacted 不进入正常 choices / Library / Search / Map 展开 / 新 branch / 新 Variant；
- 不直接物理删除中间 graph node；
- descendants/provenance 继续引用稳定 node id；
- Reader/Lineage 必要时显示“来源内容不可用”占位，而不是泄漏正文；
- 第一版可以只有 CLI/admin script，不需要 admin UI。

普通作者对**已发布且已有 descendants** 的内容暂不支持破坏性编辑。未来用 NodeRevision 解决。

Account deletion 需要区分：

- 已发布内容：匿名化并保留 graph anchor；
- 未发布 draft：默认应删除，不应因为旧的“保留 published graph”逻辑而永久保存私人草稿。

完整状态矩阵见 Creator/Variant 文档与 architecture audit。

---

# 24. 前端错误处理

普通用户不应该看到：

- 422；
- HTTP status；
- constraint；
- UUID；
- idempotency；
- API offline。

建议映射为产品语言。

例如：

~~~text
401
→ 登录状态已失效，请重新登录。

403 email not verified
→ 请先确认邮箱，确认后会继续发布。

409 idempotency conflict
→ 这次发布状态异常，请重新确认草稿后再试。

429
→ 操作太频繁，请稍后再试。

network
→ 网络暂时不可用，草稿已保留。
~~~

工程 detail 只进 log / dev mode。

---

# 25. Loading 与网络体验

Reader 是内容产品，不应该每一次选择都让整页闪“正在加载”。

原则：

- 保留当前正文；
- 选择卡片进入 loading 状态；
- 请求成功后切换正文；
- 失败则原 node 不动；
- prefetch 热门 choices 可后续做，不是首版要求。

Reader 聚合 endpoint 完成后，再评估是否需要预取。

---

# 26. 旗舰故事比更多功能重要

v0.11 上线前必须有至少一个“不是为了测试 API 写的故事”。

建议旗舰故事：

- 10–20 分钟可走完一条路线；
- 5–10 个关键节点；
- 至少 3 个有明显差异的结局；
- 2–3 个特别容易让人产生“我想改这里”的节点；
- 开头 1 分钟内出现明确冲突；
- 文本质量比故事数量重要。

第一批测试不要放 20 个半成品。

宁可：

~~~text
1 个真正好玩的故事
+
2 个不同题材短故事
~~~

---

# 27. 实施顺序

## Phase 0 — v0.10 Auth

先完成：

- account state / capabilities；
- 两阶段注册；
- 邮箱验证恢复；
- draft / pending action；
- password reset。

这是正式用户流程的前置条件。

---

## Phase 1 — 正式前端入口

目标：去掉 preview 感。

工作：

1. 引入 Vue Router；
2. / 成为 Library；
3. /story/:storyId/read/:nodeId 成为 Reader；
4. 移除正式页面的 API/SQLite/preview 文案；
5. local demo 从主导航撤下；
6. 当前 story/node 进入 URL；
7. 加 ReadingProgress。

完成标准：

> 一个陌生人打开首页，不需要解释就知道这是“可以选择剧情路线的故事网站”。

---

## Phase 2 — Reader 产品化

工作：

1. 正文布局；
2. choice card；
3. 官方 / 社区来源的人类化展示；
4. 浏览器 back；
5. 分享深链接；
6. 作者 handle；
7. 点赞；
8. “从这里续写”。

完成标准：

> 用户可以连续读完整个故事，而不会接触任何工程术语。

---

## Phase 3 — Backend Reader API

工作：

1. reader aggregate endpoint；
2. 作者 public summary；
3. 批量 query 防 N+1；
4. choice_select event；
5. 保留原 endpoint 兼容；
6. API tests。

完成标准：

> Reader 一次导航核心数据只需要一个主请求。

---

## Phase 4 — Composer 产品化

工作：

1. “从这里续写”；
2. choiceLabel + body 为主要字段；
3. title 可选并自动生成 fallback；
4. draft persistence；
5. auth v0.10 seamless resume；
6. publication outbox 继续负责网络失败。

完成标准：

> 从产生想法到进入正文输入框，不超过一次点击。

---

## Phase 5 — 埋点与运行监测

工作：

1. 补 story_open / choice_select / draft_started；
2. 保持 branch_open / branch_publish 语义稳定；
3. 增加 product_metrics.py；
4. 结构化 request log + request_id；
5. 外部 /health 监测；
6. 监测 mail send failure；
7. 监测 backup age / failure；
8. 确认 Railway Volume 空间可观察；
9. 所有敏感 token / cookie 不进入日志。

完成标准：

> 第一批真人测试开始时，既能回答“用户怎么玩”，也能在站点或关键依赖坏掉时尽快知道。

---

## Phase 6 — 内容与第一轮用户测试

工作：

1. 写旗舰故事；
2. 准备 2 个短故事；
3. Railway 上真实 E2E；
4. 找 5–20 个不知道设计意图的人试玩；
5. 不解释产品；
6. 记录行为和访谈。

测试重点：

- 能不能自己理解“选择路线”；
- 会不会主动走第二条路线；
- 会不会点“从这里续写”；
- 是否真的发布；
- 最后能否用一句话解释 BranchVerse。

---

# 28. 第一轮用户测试之前，不再加什么

测试前禁止因为“看起来还不完整”而补：

- AI 写作；
- 图像；
- BGM；
- 角色立绘；
- 视频；
- follow；
- 评论；
- 排行榜大屏；
- 推荐；
- 创作者收益；
- 复杂个人中心。

第一轮测试失败时，这些功能不会告诉我们核心机制为什么失败。

---

# 29. AI 文本生成什么时候进

满足下面条件后，再做 v0.12 AI Draft：

- 有真实用户完成阅读；
- 有真实 create click；
- 有人真的手写过分支；
- 能确认创作摩擦确实是问题。

第一版 AI 只做：

~~~text
用户输入剧情方向
    ↓
现有 LLM
    ↓
生成一段 continuation draft
    ↓
用户修改
    ↓
发布
~~~

不要先训练模型。

先收真实：

- context；
- user direction；
- generated draft；
- user edit；
- published version；
- downstream reads / likes / choices。

这些数据以后比“批量合成小说语料”更有价值。

---

# 30. 前后端 Definition of Done

## Frontend

- [x] 正式首页不再出现 local/community 模式选择；
- [x] 正式 UI 不出现 API / SQLite / UUID / provenance 字段名；
- [x] Vue Router 支持首页、story、node、verify、reset；
- [x] 当前 node 有稳定可分享 URL；
- [x] 浏览器返回键行为正确；
- [x] 匿名可以完整阅读；
- [ ] ReadingProgress 能恢复；
- [ ] choice cards 能区分官方与社区路线；
- [x] 作者显示 handle，而不是 user UUID；
- [ ] “从这里续写”流程可理解；
- [x] draft 刷新不丢；
- [x] v0.10 注册/验证完成后可以继续原发布动作；
- [x] mobile 阅读体验可用。

## Backend

- [ ] FastAPI + SQLite 保持单体；
- [ ] narrative/provenance contract 不变；
- [x] reader aggregate endpoint 完成；
- [x] Node public output 有安全作者摘要；
- [x] reader endpoint 无 N+1；
- [x] choice_select 可记录；
- [ ] 现有 rate limit / auth / visibility 不退化；
- [ ] publication idempotency 不退化；
- [ ] Railway Volume 数据持久化验证通过；
- [ ] CI 全绿。

## Data / Operations

- [ ] story_open / choice_select / branch_open / branch_publish 语义明确且有测试；
- [x] 匿名 session 能形成完整阅读路径；
- [x] product_metrics.py 能输出第一轮核心漏斗；
- [x] telemetry 失败不阻塞阅读；
- [ ] /health 有外部监测；
- [ ] 关键 5xx / mail failure / backup failure 有可发现路径；
- [ ] 最新备份时间可检查；
- [ ] 日志不记录 cookie、密码、邮箱验证 token、reset token 或故事草稿；
- [ ] Railway Volume 空间可观察；
- [ ] off-site backup 被明确记录为公开测试后的基础设施任务。

## Product

- [ ] 至少 1 个完整旗舰故事；
- [ ] 至少 3 个明显不同结局；
- [ ] 至少 2 个强创作诱因节点；
- [ ] 5–20 名陌生测试用户完成试玩；
- [ ] 收集真实选择与创作漏斗数据。

---

# 31. 给 Agent 的实施约束

1. 不重写 narrative/provenance。
2. 不把 SQLite 换掉。
3. 不引入 Pinia，除非有明确跨 view 状态问题无法由 composable 解决。
4. 不为了 URL 美观重写已有 API。
5. 新 reader endpoint 必须复用现有 StoriesService/Repository 规则，而不是复制权限逻辑。
6. author public summary 绝不包含 email。
7. 正式前端不展示内部 node id / user id。
8. local prototype 与正式产品分离时，先保证原测试仍能跑，再决定删除。
9. publication outbox 的语义不变。
10. analytics 只加真正回答产品问题的事件。
11. 每个 phase 独立提交并保持 CI 绿色。
12. 所有 UI 改动优先 mobile reader。
13. 不顺手加入未来蓝图中的 AI、图片、视频或游戏功能。

---

# 32. 当前优先级

如果只能按顺序做五件事：

~~~text
1. 完成 v0.10 账号流程
2. 把 Community Preview 变成正式 Library + Reader
3. 做 Reader 聚合接口 + 作者公开信息
4. 把“从这里续写”创作流程降到最低摩擦
5. 补核心埋点、health/mail/backup/volume 监测，再做旗舰故事和真人测试
~~~

在这五件完成前，继续增加未来功能的收益都低于把文本闭环跑通。

---

## 最终判断标准

v0.11 不是看代码量，也不是看页面数量。

只看一个陌生用户能否自然完成：

~~~text
打开 BranchVerse
→ 找到故事
→ 开始读
→ 做选择
→ 看另一条路线
→ 从某个节点续写
→ 注册并验证
→ 发布
→ 其他人能读到
~~~

如果这一条流畅成立，BranchVerse 才真正拥有了向视觉故事、AI 互动故事和多模态叙事继续演进的第一层产品基础。
