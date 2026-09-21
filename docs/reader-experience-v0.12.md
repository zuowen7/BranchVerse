# BranchVerse v0.12 Reader Experience：沉浸阅读、故事地图、世界系谱与搜索

> Status: **planned**
>
> Depends on: v0.10 Account Flow、v0.11 Text Platform、v0.11 Creator / Story World。
>
> Goal: 在同一套 Story / Node / provenance 数据之上，为不同类型读者提供 **沉浸阅读、互动阅读、结构探索、世界系谱、搜索发现** 五种互相连通的消费能力，并让前端架构未来平滑演进到视觉小说、AI 互动视频和影游。
>
> Architecture audit note (2026-09-18): 本文已按 [architecture audit](architecture-audit-2026-09-18.md) 与 [architecture evolution principles](architecture-evolution.md) 修正。特别注意：当前持久化拓扑是 rooted tree，不存在 Route entity；中文搜索不能直接依赖默认 FTS5 tokenizer；正式路由需要 production SPA fallback。
>
> Non-goal: v0.12 不做复杂图编辑器、实时协作、推荐模型、向量数据库、Elasticsearch、AI 自动导演、视频生成、Universe 表。

---

# 0. 产品结论

BranchVerse 不应该假设所有人都喜欢在阅读过程中不断做选择。

用户至少有五种意图：

~~~text
想找内容       → Search
想连续看故事   → Immersive
想自己做选择   → Interactive
想理解结构     → Story Map / Lineage
想参与创作     → Continue / Variant
~~~

同一个 Story 支持多种观看方式，而不是复制成不同内容类型。

~~~text
                         Story
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
    Immersive          Interactive            Map
    连续体验             主动选择            结构探索
        │                  │                  │
        └──────────────────┼──────────────────┘
                           │
                      Creative Actions
                  ┌────────┴────────┐
                  │                 │
             Continue Route     Start Variant
             当前世界续写        开启另一个世界
~~~

底层始终只有一份叙事数据。

---

# 1. 统一核心：Narrative Player

现在的 Reader 不应继续被理解成“一个文本节点页面”。

长期正确抽象是：

> **Narrative Player：给定 Story、当前 narrative state 和 playback mode，把叙事连续呈现给用户。**

今天：

~~~text
Node.body
→ choice
→ Node.body
~~~

未来：

~~~text
Scene
├── text
├── background
├── portrait
├── voice
├── music
├── animation
└── video
~~~

再未来：

~~~text
AI generated scene
→ narrative state transition
→ next generated scene
~~~

因此 v0.12 的前端重构要避免写死“纯文本 Reader”。

## 1.1 PlayerMode

建议领域类型：

~~~ts
type PlayerMode =
  | 'interactive'
  | 'immersive'
~~~

Map / Lineage 是 explorer，不是 PlayerMode。Search 是 discovery，不是 PlayerMode。

## 1.2 PlaybackPolicy

沉浸模式需要回答“遇到多个 child 时沿哪条走”。

第一版：

~~~ts
type PlaybackPolicy =
  | { kind: 'canon' }
  | { kind: 'path-to-node'; targetNodeId: string }
~~~

当前服务端没有 first-class Route entity，所以 v0.12 不使用 routeId。当前 rooted tree 可以通过 targetNodeId 唯一恢复 root → target 的 ancestry path。

未来真的引入命名 Route/Transition 后，再增加 route-based policy。recommended / ai_director / personalized 也继续后置。

---

# 2. 信息架构

正式路由建议：

~~~text
/                                  Library / Discover
/search                            Global Search

/story/:storyId                    Story Landing
/story/:storyId/read/:nodeId       Interactive Player
/story/:storyId/immersive/:nodeId  Immersive Player

/story/:storyId/map                Story Map
/story/:storyId/lineage            Story Lineage

/studio                            Owned Stories
/studio/new                        Create Original Story
/studio/derive                     Create Variant Story
/studio/story/:storyId             Story Studio
~~~

`/read/:nodeId` 这个形态由 v0.11 直接落地（见 `text-platform-v0.11.md` §3.1），裸形态
`/story/:storyId/:nodeId` **从未对外暴露过**，因此这里不需要兼容重定向。

> 不要因为"v0.12 换了路径形态"就补一条 redirect——没有已分享的旧 URL 需要保护，
> 加了反而是凭空造出一个永久兼容契约。v0.12 的 `/immersive/:nodeId`、`/map`、`/lineage`
> 相对 v0.11 是纯新增。

**部署前置条件：** 当前 FastAPI `StaticFiles(html=True)` 不会自动把任意 `/story/... /search /studio/...` 路径回退到 `index.html`。Router slice 必须同时实现 production SPA fallback，并保证 `/api/*`、`/health`、docs/OpenAPI 和真实静态资源不会被 fallback 吞掉。CI 增加 direct-open + refresh + back/forward 集成测试。

---

# 3. Story Landing：先问“怎么看”

进入 Story 首页后，主 CTA 保持一个：

> **开始故事**

有阅读记录时恢复上次模式。

次级入口：

~~~text
沉浸阅读
连续体验一条完整路线

互动阅读
自己决定故事走向

故事地图
看看这个故事有哪些可能

世界系谱
看看它从哪里来，又衍生出了什么
~~~

不要把四个按钮做成同等重量。Primary 是开始/继续阅读，Secondary 是阅读方式，Tertiary 是地图/系谱。

本地保存 reader preferences：preferredMode + immersivePolicy。

---

# 4. Interactive Player

互动模式保留核心玩法：

~~~text
正文
↓
选择点
↓
官方路线 / 社区路线
↓
用户选择
↓
继续阅读
~~~

界面：

~~~text
← 雨夜列车                         ···

第三章 · 最后一班列车

正文……
正文……

接下来呢？

[ 她登上最后一班列车 ]
  官方路线

[ 她决定留在站台 ]
  @槐序 · 416 阅读

[ 更多路线 ]

从这里续写
开启另一个世界
~~~

正文占绝大多数视觉注意力；Map / Search / Lineage 放次级导航；创作 CTA 在读完当前节点后出现。

---

# 5. Immersive Player

沉浸模式解决：

> “我喜欢故事，但不想不断被路线、作者、点赞和创作按钮打断。”

## 5.1 核心不是“每个 Node 点继续”，而是连续阅读

第一版沉浸模式默认把一条确定路径连续渲染成阅读流：

~~~text
第三章 · 雨夜站台

正文……
正文……

────────

她最终登上了列车

正文……
正文……

────────

下一段……
~~~

当 successor 唯一且已确定时：

- 预取下一 Node；
- 接近底部时追加；
- 不显示 choice panel；
- 不要求每个 Node 再点一次“继续”；
- Node 边界只用轻量 section/chapter separator。

这样才真正满足“只想连续看故事”的用户。

## 5.2 UI chrome

默认隐藏：

- 点赞；
- 社区作者卡；
- route ranking；
- 续写；
- Variant；
- Map；
- Lineage；
- 技术 provenance。

顶部/底部 controls 在用户主动操作时出现，静止阅读时弱化；不能依赖 hover，移动端和键盘都必须可达。

## 5.3 Canon playback

当前 persisted topology 是 rooted tree。

~~~text
current node
→ resolve canonical successor
→ 唯一确定：继续 append
→ 无 successor：结局
→ 多个且没有 default：停止自动推进，进入低干扰选择
~~~

实施前先审计：

- 是否存在一个 Canon node 多个 Canon child；
- 是否已经有足够规则推导唯一 successor。

如果需要显式默认官方路线，第一版可以增加一个最小 default-successor 语义，但它必须集中在 NarrativeService/DTO，不允许多个组件各自“取第一个 child”。

未来 Transition entity 出现后，default 应迁移为 edge/transition property。

## 5.4 Community path playback

当前没有 Route entity。

用户在某个 community node 点：

> 沉浸阅读到这里

Player 使用该 `targetNodeId` 的唯一 ancestry path：

~~~text
root → ... → targetNode
~~~

连续呈现。

到达 target 后，不擅自替用户选择新的 community child。若存在明确 canonical successor，可以按产品规则继续；否则停在自然断点，让用户主动选择。

## 5.5 URL / browser history

自动滚过一个新 Node 不应该每次都 `pushState`，否则浏览器 Back 会变成逐段倒退。

建议：

- 自动阅读进度：更新 local progress，必要时 replace 当前 URL/state；
- 用户主动 choice / Map jump / Search jump：正常 push navigation；
- Back/Forward 保持浏览器预期；
- 分享时 URL 指向当前可恢复的 Story/Node。

## 5.6 阅读节奏

第一版不自动滚动，也不自动定时翻页。

支持正常滚动、键盘导航、移动端触摸、Esc/返回退出沉浸、当前进度持久化。

视觉小说阶段再加入 Auto、Skip、Backlog、语音和文字速度。

---

# 6. Story Map：当前 Story 内的叙事图

Story Map 回答：

> **这个故事内部有哪些路线？我现在在哪？**

图模型：Node = narrative node；Edge = parent → child choice。

节点至少包含 id、title、kind、ending、author、depth、isCurrent、isVisited。边包含 from、to、label。

## 6.1 Reader 图谱交互

默认使用 **layered / hierarchical directed layout**，因为故事具有明确方向；“像 Obsidian”指 pan/zoom/focus/探索能力，不代表第一版使用 force-directed spaghetti graph。

支持 pan、zoom、fit view、center current、节点预览、跳转阅读、只看当前路径、Canon only、Community 显隐、ending 标记。

不做拖节点改剧情、拖线创建 child、图上富文本编辑、多人协同画布。

图是导航与理解工具，不是 v0.12 主编辑器。

## 6.2 大图退化策略

以后可能几百/几千节点，不能默认一次返回全部。

API 支持 center、depth、kind，默认 current neighborhood，用户显式“展开更多”。小 Story 才 fit all。

---

# 7. Story Lineage：世界系谱图

Lineage 回答：

> **这个世界从哪里来？又产生了哪些变体世界？**

~~~text
Original S0
├── Variant S1
│   ├── Variant S1-A
│   └── Variant S1-B
└── Variant S2
~~~

节点是 Story，不是 Node。

默认使用 lineage tree / DAG layout。交互：当前 Story 居中；向上追溯 Original；向下按需展开 descendants；点击 Variant 看来源剧情节点；打开 Story；查看 source node；允许时进入 Variant 创建流程。

产品不叫 Fork Graph，使用“世界系谱 / 衍生自 / 平行版本 / 开启另一个世界”。

---

# 8. Search：全局发现 + Story 内检索

v0.12 不需要 Elasticsearch，但“SQLite FTS5”本身不是完整中文搜索方案。

## 8.1 Global Search

/search?q=...

搜索：

- Story title/subtitle/description/tags；
- **有公开可见作品的作者** handle/display_name；
- Node title/choice_label/body。

不要把所有注册账号变成可搜索用户目录。Author result 只返回至少有一项当前公开可见内容的 PublicAuthor，永不包含 email、verification/account state。

v0.12 还没有 public profile 页面，所以 Author result 第一版不新增 `/profile/:user`。点击作者进入 `/search?author=<handle>` 的公开内容筛选视图；以后真正做作者主页再替换 destination。

结果分组：

~~~text
故事
路线 / 剧情节点
作者
标签
~~~

排序第一版：exact title/handle → prefix → text relevance → plays/hot 仅作 tie-breaker。不做个性化推荐。

## 8.2 Story-scoped Search

Reader / Map / Studio 中提供：

> 在《雨夜列车》中搜索……

用于找桥段、人物、Canon node，并能从结果直接“在地图中定位”。

## 8.3 中文搜索策略

SQLite FTS5 默认 `unicode61` 会把连续 Unicode letters/numbers 视为一个 token。中文正文没有空格，不能假设它天然支持用户期望的“站台/列车”子串搜索。

实现 Slice 开始先做 capability test：

~~~text
SQLite build 是否包含 FTS5？
是否支持 trigram tokenizer？
~~~

推荐第一版：

- title/handle exact/prefix：普通索引/LIKE；
- 正文/描述：FTS5 trigram（若运行时支持）；
- 2 个汉字查询：使用受限 LIKE fallback 或等价策略，因为 trigram full-text query 对 <3 Unicode 字符有边界；
- query 长度和 result limit 有硬上限；
- 用户输入不直接作为原始 FTS syntax 执行。

真实中文 fixture 必测：

~~~text
“她站在空荡荡的站台上”
站台 → 命中
空荡 → 命中
列车 → 不命中
~~~

如果部署 SQLite 不支持合适 tokenizer，先用小数据量的安全 LIKE fallback，也不要为了 v0.12 立刻部署独立搜索集群。

### 8.3.1 Slice 0 capability 结论（已实测）

`server/scripts/probe_search_support.py` 是这一步的可执行探测，跑在服务端实际使用的解释器上。

在本仓库当前运行时（SQLite 3.45.3，`ENABLE_FTS5`）实测结果：

~~~text
CREATE VIRTUAL TABLE ... USING fts5(body, tokenize='trigram')   成功
MATCH '不知何时'   → 命中
MATCH '站台'       → 0 命中
MATCH '空荡'       → 0 命中
~~~

即：**trigram tokenizer 存在，但对 2 个汉字的查询不命中**（trigram index 以 3 字符为窗口）。这正好验证了上一条“2 个汉字查询需要 LIKE fallback”的判断，而且是实测而不是推测。

因此 Search 实现必须先满足：

- `len(query) < 3`（按 Unicode 字符数，不是字节）走受限 LIKE fallback，并有结果上限；
- `len(query) >= 3` 才交给 FTS5 trigram；
- 两条路径都必须复用同一 visibility/moderation policy；
- “站台 → 命中”这条 fixture 只能由 LIKE 路径满足，不能被写成 FTS5 断言。

在另一个 SQLite build 上部署前，重新跑一次这个探测，而不是假设结论不变。

## 8.4 索引同步

FTS 是派生索引，不是 source of truth。

无论使用 external-content FTS 还是 service-managed index，都必须定义：

- Story/Node insert；
- metadata/body update；
- moderation hidden/redacted；
- account anonymisation；
- delete draft；
- migration backfill；

如何同步索引。

提供：

~~~bash
python -m scripts.rebuild_search_index
~~~

并做 rebuild consistency test。

---

# 9. Search 与 Graph 联动

Node 搜索结果提供：

~~~text
打开剧情
在故事地图中定位
~~~

Story 结果提供：

~~~text
开始阅读
查看世界系谱
~~~

Variant 结果显示来源 Story 和 source node。

Search、Map、Lineage、Reader 必须是一套互相跳转的系统，而不是四个孤岛页面。

---

# 10. 前端架构

推荐逐步收敛：

~~~text
src/
  app/
    AppShell.vue

  views/
    LibraryView.vue
    SearchView.vue
    StoryLandingView.vue
    PlayerView.vue
    StoryMapView.vue
    StoryLineageView.vue

    StudioHomeView.vue
    StudioNewStoryView.vue
    StudioDeriveStoryView.vue
    StudioStoryView.vue

  components/
    player/
      NarrativePlayer.vue
      InteractiveControls.vue
      ImmersiveControls.vue
      NarrativeScene.vue
      ChoicePanel.vue
      PlayerMenu.vue
      ReadingProgress.vue

    graph/
      StoryMapGraph.vue
      StoryLineageGraph.vue
      GraphToolbar.vue
      GraphNodeCard.vue
      GraphLegend.vue

    search/
      GlobalSearchBox.vue
      SearchResultGroup.vue
      SearchResultItem.vue
      StoryScopedSearch.vue

  composables/
    useNarrativePlayer.ts
    usePlaybackPolicy.ts
    useReadingProgress.ts
    useStoryMap.ts
    useStoryLineage.ts
    useSearch.ts

  adapters/
    apiStorySource.ts
    playerApi.ts
    graphApi.ts
    searchApi.ts

  domain/
    narrative/
    playback/
    graph/
    search/

  storage/
    readingProgressStorage.ts
    readerPreferencesStorage.ts
~~~

继续 composables，不为了“正规”引入大型全局状态库。

当前 `StoryDataSource` 已经同时承担读、写、like、events；Search/Map/Studio 到来时不要继续把所有方法塞进一个 god interface。按 Slice 渐进拆成 `StoryReadPort / StoryWritePort / StoryExplorePort / SearchPort / InteractionPort`，不做一次性重写。

图谱实现优先选成熟 Vue 图可视化库，不自己写 pan/zoom/layout。实施 Slice 开始时再按 Vue3、性能、自定义 node、lazy expansion、accessibility 和维护状态选型，不在规划阶段锁死依赖。

---

# 11. 后端架构

继续 FastAPI 单体：

~~~text
FastAPI
  routers/
    stories.py
    reader.py
    search.py
    creator.py
    interactions.py

  services/
    stories.py
    reader.py
    search.py
    creator.py

  repository.py

SQLite
  core tables
  FTS5 indexes
~~~

不把 search、graph、analytics 拆微服务。

---

# 12. Reader API

v0.11 已规划聚合 endpoint；v0.12 将它作为 Narrative Player 主读取接口：

~~~http
GET /api/v1/stories/{story_id}/reader/{node_id}?ranking=hot&mode=interactive
~~~

返回 story、node、choices、node lineage、playback、permissions。

playback 至少包含服务端解析后的 `next_node_id / has_more / ambiguity`；permissions 至少包含 can_continue / can_derive。前端不依赖底层究竟是 parent_id、临时 default successor 字段还是未来 Transition。

Immersive 使用同一 endpoint 的 mode=immersive，可以省略不必要的 community ranking 数据。

---

# 13. Story Map API

~~~http
GET /api/v1/stories/{story_id}/map?center={node_id}&depth=2&kind=all
~~~

返回 story、nodes、edges、truncated、expandable_node_ids。

要求：服务端 visibility filter；personal 不泄漏；private draft 不泄漏；metrics 批量；无 N+1。

layout 在前端执行，后端只返回 graph data。

---

# 14. Story Lineage API

~~~http
GET /api/v1/stories/{story_id}/lineage?descendant_depth=2
~~~

返回 current、origin、ancestors、descendants、edges、truncated。

注意它与现有 GET /api/v1/nodes/{node_id}/lineage 是不同概念。Schema 命名必须区分 NodeLineage 与 StoryLineage。

---

# 15. Search API

全局：

~~~http
GET /api/v1/search?q=站台&type=all&limit=20
~~~

Story 内：

~~~http
GET /api/v1/stories/{story_id}/search?q=站台&limit=20
~~~

响应按 stories/nodes/authors/tags 分组。

约束：query trim；limit 硬上限；rate limit；snippet 长度限制；FTS syntax 不直接穿透；所有结果再次执行 visibility filter。

---

# 16. 数据模型增量

除 Creator/Variant 文档规划的 Story provenance 外，本规划只建议少量增量。

## 16.1 Canon successor：先定义领域语义，再决定存储

Narrative Player 需要的是：

~~~text
resolve_default_successor(story_id, node_id)
→ unique next node
→ none
→ ambiguous
~~~

而不是要求 UI 直接读取某个数据库字段。

实施 Slice 0 先审计现有 Canon：

- 若每个非 ending Canon node 最多一个 Canon child：直接推导，不加字段；
- 若存在多个 Canon child：再增加最小显式 default-successor 存储。

如果 v0.12 需要临时落在 Node 上，可以使用 nullable `default_next_node_id`，但它必须只由 NarrativeService 解释，并满足：

- 同 Story；
- 直接 child；
- Canon；
- owner 才能设置；
- 不形成非法 topology。

未来 first-class Transition 出现时，把 default 迁移到 Transition，而 Player API 继续只暴露解析后的 `next_node_id`，避免前端跟数据库一起迁移。

## 16.2 Search FTS

FTS 是可重建索引。核心 Story / Node 表仍是事实源。

---

# 17. 阅读进度

扩展为：

~~~ts
type ReadingProgress = {
  storyId: string
  nodeId: string
  currentPath: string[]
  visitedNodeIds: string[]
  mode: 'interactive' | 'immersive'
  playbackPolicy: 'canon' | 'path-to-node'
  targetNodeId?: string
  updatedAt: string
}
~~~

匿名继续 local-first。visitedNodeIds 用于 Map 的“已读”状态；currentPath 仍表示当前可回退路径。visited 集合去重并设置合理上限，避免长期无限增长。

v0.12 不强制服务器同步阅读历史，避免提前增加隐私和账号复杂度。

---

# 18. 埋点：区分阅读模式

新增 client-observed 事件：

~~~text
reader_mode_enter
immersive_continue
map_open
map_node_open
lineage_open
lineage_story_open
search_submit
search_result_open
variant_cta_from_map
~~~

属性只记录必要枚举/id，如 mode、search_scope、result_type。

同时继续区分 server-authoritative facts，例如 `branch_publish / story_publish / variant_story_created`，这些不能由客户端 events endpoint 自报。

当这些事件开始承担漏斗/实验依据时，增加 client-generated `event_id` + 唯一约束/幂等语义，避免网络重试重复计数。

> ⚠️ 两笔曾被漏掉的迁移成本，一笔仍未解决：
>
> 1. `event_id` 是**真的新列 + 新唯一索引**，实现前必须先定方案。（v0.11 §16.2 说的"不必为 `from_node_id`
>    立即加数据库字段"只针对那一个字段，不构成"events 表不加列"的总括主张，别误读成冲突已解决。）
> 2. ~~本节新增的 9 个事件类型会撞上 `events.event_type` 的 CHECK 约束~~ — **已解决**：该 CHECK 由
>    migration 4 移除，枚举收归 `server/app/event_types.py` 单一持有。本节新增事件类型现在是
>    在 `ClientEventType`（或 `ServerEventType`）里加一项，**不触发迁移**；服务端专属类型会自动被
>    `test_a_client_cannot_report_any_server_only_event_type` 覆盖，无需补测试。
>
> 约束细节、决定性论据与重建的三个细节见 `text-platform-v0.11.md` §17.1.1。

更保守的第一版不把完整搜索词写入长期 analytics；只记录 search_submit、query length、result count 等。

---

# 19. 核心指标

沉浸：

~~~text
story_open → immersive_enter → 3 nodes → 5 nodes → completion
~~~

互动：

~~~text
story_open → choice_select → second_choice → route_backtrack → completion
~~~

地图：

~~~text
map_open → map_node_open → return_to_reader
~~~

系谱：

~~~text
lineage_open → variant_story_open
~~~

搜索：

~~~text
search_submit → result_open → story_open / node_open
~~~

目的不是让所有指标都涨，而是验证不同消费模式是否对应真实需求。

---

# 20. 性能预算

Player：节点切换主要一个 reader aggregate request；无 choices N+1；正文优先渲染；metrics 可延迟。

Map：默认 neighborhood；>200 visible nodes 考虑 lazy expansion；layout 前端执行。

Search：SQLite FTS5 + limit；不做 embedding fuzzy search。FTS 真成为瓶颈后再评估独立搜索服务。

---

# 21. 可访问性与移动端

Immersive：可读字号/行宽、键盘、reduced motion、不强制动画、控件不能只能 hover 出现。

Graph 对手机不天然友好，移动端必须有列表 fallback：

~~~text
故事地图 [图] [路线列表]
世界系谱 [图] [衍生列表]
~~~

否则手机图谱会变成缩放小游戏。

---

# 22. 安全与权限

Graph / Search 是批量读取接口，最容易意外泄漏 private/personal 内容。

必须保证：private Story 仅 owner；draft 不进 global search；personal node 仅 author；personal descendants 不通过 graph 泄漏；不可见 Variant 不通过 lineage 泄漏；author summary 不含 email；search snippet 不含不可见正文。

权限规则复用 StoryService visibility semantics，不能在 SearchService 重写一套“差不多”的判断。

---

# 23. 测试计划

Narrative Player：interactive choices、immersive playback、Canon default 唯一、ambiguous Canon 不随机选、route 到未定义分叉时停下、progress 恢复、deep link 刷新。

Story Map：current node、edge、Canon/community、personal/private 不泄漏、lazy expansion、点击返回 Reader。

Story Lineage：Original depth=0、多代 Variant ancestor、origin、descendants、source node、不可见 Story 不泄漏。

Search：Story title、Node body、choice label、author、tag、Story scope、private/draft/personal 排除、Unicode/中文、特殊 FTS 字符不 500、rebuild 后一致。

Mobile/accessibility：Player keyboard、graph list fallback、focus、reduced motion、触摸不破坏导航。

---

# 24. 实施顺序

不要同时开四条大功能线。

## Slice 0 — 数据与部署审计

先回答：

- 是否存在一个 Canon node 多个 Canon child；
- 最大 Story node 数 / branch depth；
- 当前 Story 数；
- Variant schema 是否落地；
- production SQLite 是否支持 FTS5 + trigram；
- 当前 StaticFiles 对 `/story/... /search /studio/...` direct reload 的行为；
- 正式 Vue Router 上线时 CORS 是否需要 PATCH。

### 当前答案（已实测，2026-09 本地运行时）

可执行探测：

- `server/scripts/probe_search_support.py` —— SQLite / FTS5 / trigram 能力；
- `server/scripts/audit_narrative_shape.py --db <path>` —— 叙事形状与 schema 落地情况。

| 问题 | 结论 | 证据 |
| --- | --- | --- |
| Canon node 多 Canon child | 本地与种子数据为 0 | `audit_narrative_shape.py` 的 `canon_forks` |
| 最大 Story node 数 | `last-train` 3 个节点（种子数据） | 同上 `largest_story` |
| 最大 branch depth | 1 | 同上 `max_branch_depth` |
| 当前 Story 数 | 2（种子数据） | 同上 `stories` |
| Variant schema | 由 Creator migration 落地（见 [creator-system-v0.11](creator-system-v0.11.md) §8） | 同上 `variant_schema_present` |
| FTS5 + trigram | FTS5 存在、trigram 存在，但 **2 个汉字查询不命中**，必须走 LIKE fallback | §8.3.1 |
| StaticFiles 对深链接 | 未知无扩展名前端路由回退 `index.html`；`/api`、`/health`、`/docs`、`/openapi.json` 不回退 | `server/tests/test_frontend_mount.py` |
| CORS 是否需要 PATCH | 需要；已加入 `allow_methods` | `server/app/main.py` |

结论：Immersive 的“连续播放”在当前数据上没有歧义（`canon_forks = 0`），但实现仍必须处理“多个 Canon child”的情况，因为它是数据允许的形态，而不是被约束禁止的。

## Slice 1 — Narrative Player shell

StoryLandingView、PlayerView、mode routing、useNarrativePlayer、reader aggregate API、reading progress v2、Interactive UI 迁移。

先保证现有核心玩法无回归。

## Slice 2 — Immersive Mode

ImmersiveControls、Canon playback、route playback、UI chrome hide/show、mode persistence、analytics。

做到“纯看故事的人完全可以忽略社区系统”。

## Slice 3 — Search

SQLite FTS5/trigram capability test + migration（或小数据量安全 fallback）、rebuild script、SearchService、global/story API、SearchView、StoryScopedSearch。

Search 工程风险比图谱低，先做。

## Slice 4 — Story Map

graph API、neighborhood loading、StoryMapGraph、filters、current/visited、mobile list fallback、Reader deep-link integration。

## Slice 5 — Story Lineage

前置：Creator/Variant Story provenance 已落地。实现 StoryLineage API、ancestor/descendant、LineageGraph、source node jump、Variant CTA、mobile fallback。

## Slice 6 — Studio Integration

Studio “地图” Tab、Canon tree/Map 双视图、Lineage、current Story search。不做图上直接编辑。

## Slice 7 — 真人测试

至少三类人：

~~~text
A. 只想连续看故事
B. 喜欢互动探索
C. 喜欢研究路线 / 创作
~~~

不要只找已经理解 BranchVerse 概念的人。

---

# 25. 真人测试任务

只告诉用户：“这是一个故事网站，你随便看看。”

观察：

1. 能否自己找到故事；
2. 是否理解开始阅读；
3. 是否主动选择沉浸/互动；
4. 沉浸用户是否连续读；
5. 互动用户是否理解 choice；
6. 是否主动打开 Map；
7. Map 是帮助理解还是制造困惑；
8. 是否能搜索到记得的剧情；
9. 是否理解“从这里续写”和“开启另一个世界”的区别；
10. 是否有人从 Lineage 主动进入 Variant。

---

# 26. Definition of Done

- [ ] 同一个 Story 支持 Interactive / Immersive；
- [ ] 两种模式共享同一 Story/Node source of truth；
- [ ] 沉浸模式不会不断展示点赞/社区/创作 UI；
- [ ] Canon 连续播放不存在随机选路；
- [ ] 可以连续沉浸阅读 Canon，并能连续阅读到指定 target node 的 ancestry path；
- [ ] Story Map 展示当前 Story 的 Node Graph；
- [ ] Map 可定位当前节点并跳转阅读；
- [ ] 移动端有路线列表 fallback；
- [ ] Story Lineage 展示 Original → Variant 多代关系；
- [ ] 可从 Lineage 回 source node；
- [ ] Global Search 可搜 Story / Node / Author / Tag；
- [ ] Story-scoped Search 可定位作品内容；
- [ ] Search 结果可跳 Reader / Map / Lineage；
- [ ] private / draft / personal 不泄漏；
- [ ] 中文“站台/空荡”等真实查询通过；
- [ ] FTS/搜索索引可重建；
- [ ] direct deep-link refresh / browser back-forward 在生产部署通过；
- [ ] 阅读模式和关键探索行为有 analytics；
- [ ] 至少一名测试用户只用沉浸模式也能完整消费一个故事；
- [ ] 至少一名测试用户通过 Map/Lineage 找到原本没看到的路线或 Variant。

---

# 27. 与长期路线的接口

文本阶段 NarrativeScene = body text。

视觉故事阶段 NarrativeScene 扩展 background、character sprites、dialogue、music、effects。

AI 互动视频阶段扩展 generated video、voice、music、narrative state。

影游阶段继续由 Narrative Player 承载 cinematic scene、interaction、inventory/state、timed choice、game transition。

Map 从文本节点图升级成场景/任务/剧情图；Lineage 继续表示作品世界衍生；Search 扩展到角色、场景、资产、世界设定。

因此现在真正应该稳定的是：

> **Narrative Graph + Story Derivation Graph + Narrative Player**

而不是某一种具体媒介。

---

# 28. 最终产品架构

~~~text
                            DISCOVERY
                     Library + Global Search
                              │
                              ▼
                         Story Landing
                              │
              ┌───────────────┼───────────────┐
              │               │               │
              ▼               ▼               ▼
         Immersive       Interactive       Explorer
          Player            Player        Map/Lineage
              │               │               │
              │          choice / backtrack   │
              │               │               │
              └───────────────┼───────────────┘
                              │
                        Narrative Graph
                              │
                ┌─────────────┴─────────────┐
                │                           │
              Canon                     Community
                │                           │
                └─────────────┬─────────────┘
                              │
                      Creative Actions
                    ┌─────────┴─────────┐
                    │                   │
              Continue Route       Start Variant
                    │                   │
                    └─────────┬─────────┘
                              │
                    Story Derivation Graph
                              │
                 Original ──► Variant ──► Variant
                              │
                              ▼
                            Studio
~~~

---

# 29. 最终原则

1. **内容只有一份，消费方式可以很多。**
2. **沉浸用户不应该被迫参与互动。**
3. **互动用户可以随时进入结构探索。**
4. **图谱用于理解和导航，第一版不承担主编辑器职责。**
5. **搜索先解决“找得到”，不要提前解决“猜你喜欢”。**
6. **Story Map 与 Story Lineage 是两张不同的图。**
7. **普通 Member 可以续写，也可以衍生 Variant；Creator 只额外拥有 Original creation 权限。**
8. **Narrative Player 是未来视觉小说、AI 视频和影游的前端核心抽象。**
9. **SQLite + FTS5 + FastAPI 单体足够当前验证，不升级基础设施。**
10. **所有新功能最终都回到一个问题：它是否让用户更愿意进入故事、留在故事、探索故事或扩展故事。**
