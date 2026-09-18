# BranchVerse v0.12 Reader Experience：沉浸阅读、故事地图、世界系谱与搜索

> Status: **planned**
>
> Depends on: v0.10 Account Flow、v0.11 Text Platform、v0.11 Creator / Story World。
>
> Goal: 在同一套 Story / Node / provenance 数据之上，为不同类型读者提供 **沉浸阅读、互动阅读、结构探索、世界系谱、搜索发现** 五种互相连通的消费能力，并让前端架构未来平滑演进到视觉小说、AI 互动视频和影游。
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
  | { kind: 'route'; routeId: string }
~~~

未来才增加 recommended / ai_director / personalized。v0.12 不实现 AI 自动选路。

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

兼容现有深链接 /story/:storyId/:nodeId，暂时 redirect 到 /story/:storyId/read/:nodeId，不一次性破坏已分享 URL。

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

## 5.1 UI

~~~text
                         雨夜列车

                         第三章

                 雨越来越大。

            她看见列车缓缓驶入站台……

                         ↓

                 她最终登上了列车。

                         ↓

                   [继续阅读]
~~~

默认隐藏点赞、社区作者卡、route ranking、续写、Variant、Map、Lineage 和技术 provenance。顶部/底部控制在操作时出现，静止阅读时淡出。

## 5.2 遇到分叉

### Canon Policy

current node → 查找默认 canon child → 继续；无 child 则结局。

关键约束：如果现有数据允许多个 Canon child，仅靠 kind=canon 不足以定义“一条连续官方路线”。

实施前先审计数据。若存在多 Canon child，需要显式 default path，优先考虑 Node.default_next_node_id；不能偷偷按数据库顺序选。

### Route Policy

用户从社区路线点“沉浸阅读这条路线”，Player 获得明确 route path 连续播放。

若路径走到新的未指定分叉点，第一版暂停并显示低干扰选择页；不要擅自替用户选择社区路线。

## 5.3 阅读节奏

第一版不自动滚动/翻页。

支持点击、Space、方向键继续；移动端轻触；Esc 退出；当前进度持久化。

视觉小说阶段再加入 Auto、Skip、Backlog、语音、文字速度。

---

# 6. Story Map：当前 Story 内的叙事图

Story Map 回答：

> **这个故事内部有哪些路线？我现在在哪？**

图模型：Node = narrative node；Edge = parent → child choice。

节点至少包含 id、title、kind、ending、author、depth、isCurrent、isVisited。边包含 from、to、label。

## 6.1 Reader 图谱交互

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

交互：当前 Story 居中；向上追溯 Original；向下按需展开 descendants；点击 Variant 看来源剧情节点；打开 Story；查看 source node；允许时进入 Variant 创建流程。

产品不叫 Fork Graph，使用“世界系谱 / 衍生自 / 平行版本 / 开启另一个世界”。

---

# 8. Search：全局发现 + Story 内检索

v0.12 不需要 Elasticsearch。

## 8.1 Global Search

/search?q=...

搜索 Story title/subtitle/description/tags、public author handle/display_name、Node title/choice_label/body。

结果分组：故事、路线/剧情节点、创作者、标签。

排序第一版：exact title/handle → prefix → FTS relevance → plays/hot 仅作 tie-breaker。不做个性化推荐。

## 8.2 Story-scoped Search

Reader / Map / Studio 中提供“在《雨夜列车》中搜索……”。

用于找桥段、人物、Canon node，并能从结果直接“在地图中定位”。

## 8.3 SQLite FTS5

第一版使用 SQLite FTS5，建议 story_search_fts + node_search_fts。

private draft、personal node、email、账号 secret、未发布 Story 不进入公开结果。

FTS 是可重建派生数据，不是 source of truth。提供 scripts/rebuild_search_index.py。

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

playback 至少包含 default_next_node_id / has_more；permissions 至少包含 can_continue / can_derive。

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

## 16.1 default_next_node_id

为了让官方 Canon 有确定连续播放路径，可考虑 nodes.default_next_node_id。

规则：同 Story 直接 child、owner 才能设置、child 必须 canon、不能形成环、删除相关 node 前处理引用。

如果数据审计证明“每个 Canon node 最多一个 Canon child”始终成立，可以先推导，不立即加字段。

## 16.2 Search FTS

FTS 是可重建索引。核心 Story / Node 表仍是事实源。

---

# 17. 阅读进度

扩展为：

~~~ts
type ReadingProgress = {
  storyId: string
  nodeId: string
  path: string[]
  mode: 'interactive' | 'immersive'
  playbackPolicy: 'canon' | 'route'
  routeId?: string
  updatedAt: string
}
~~~

匿名继续 local-first。v0.12 不强制服务器同步阅读历史，避免提前增加隐私和账号复杂度。

---

# 18. 埋点：区分阅读模式

新增事件：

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

## Slice 0 — 数据审计

先回答：是否存在一个 Canon node 多个 Canon child；最大 Story node 数；最大 branch depth；当前 Story 数；Variant schema 是否落地。

## Slice 1 — Narrative Player shell

StoryLandingView、PlayerView、mode routing、useNarrativePlayer、reader aggregate API、reading progress v2、Interactive UI 迁移。

先保证现有核心玩法无回归。

## Slice 2 — Immersive Mode

ImmersiveControls、Canon playback、route playback、UI chrome hide/show、mode persistence、analytics。

做到“纯看故事的人完全可以忽略社区系统”。

## Slice 3 — Search

SQLite FTS5 migration、rebuild script、SearchService、global/story API、SearchView、StoryScopedSearch。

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
- [ ] 可以沉浸阅读指定路线；
- [ ] Story Map 展示当前 Story 的 Node Graph；
- [ ] Map 可定位当前节点并跳转阅读；
- [ ] 移动端有路线列表 fallback；
- [ ] Story Lineage 展示 Original → Variant 多代关系；
- [ ] 可从 Lineage 回 source node；
- [ ] Global Search 可搜 Story / Node / Author / Tag；
- [ ] Story-scoped Search 可定位作品内容；
- [ ] Search 结果可跳 Reader / Map / Lineage；
- [ ] private / draft / personal 不泄漏；
- [ ] FTS 索引可重建；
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
