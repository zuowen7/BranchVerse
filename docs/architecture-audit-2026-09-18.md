# BranchVerse 架构审计 — 2026-09-18

> Status: **normative review**
>
> Scope: 对当前已实现代码，以及 v0.10 Account Flow、v0.11 Text Platform、v0.11 Creator/Variant、v0.12 Reader Experience 规划做一致性审计。
>
> 结论：方向没有推倒重来的问题，但前几轮规划确实存在若干“概念成立、落到当前代码会出错”的缺口。下面这些问题在继续实现前必须先收敛。

---

# 0. 总结

当前长期核心仍然成立：

- Story / Node；
- Node narrative ancestry；
- Story derivation ancestry；
- server-authoritative provenance；
- Reader / Studio 分离；
- FastAPI modular monolith；
- SQLite 继续用于当前阶段；
- AI / multimodal 后置。

但规划文档需要修正的关键点有：

1. Account Flow 的 capability 名称已经与 Creator/Variant 模型冲突；
2. Creator grant 不应该决定既有 Original Story owner 是否还能维护自己的 Canon；
3. 当前没有真正的 Route entity，v0.12 不能设计 routeId playback；
4. 当前 Node 模型是“单父节点树”，不是一般意义的 Graph/DAG；
5. Variant 从 community node 衍生时，作者授权/署名语义没有定义；
6. Story status、visibility、moderation 三套状态没有形成统一访问矩阵；
7. v0.11 说“可 hide node”，但数据库没有 moderation state；
8. Vue Router history URL 与当前 StaticFiles 部署不兼容，深链接刷新会 404；
9. SQLite FTS5 默认 unicode61 不适合作为中文正文子串检索方案；
10. Map 需要 visited history，但当前 reading progress 只保存当前 path；
11. 新 analytics 缺 event_id / authority 语义，未来会混淆客户端事件与服务端事实；
12. Creator/Variant migration 草案没有完全适配当前 SQLite migration 机制；
13. 新 Story 不应该继续让浏览器提供永久 id；
14. account deletion 在加入 draft Story 后必须重新定义；
15. AGENTS.md 仍在指导 Agent 按“静态 JSON/localStorage MVP”工作，已经与仓库现状冲突；
16. 本地旧产品与 server-backed 正式产品的维护责任没有彻底切开；
17. 未来多模态、搜索服务、Postgres、AI provider 的扩展点应该保留，但不能提前实现；
18. 规划把“继续用当前 events 表”当成零成本，但 `event_type` 的 CHECK 约束在 SQLite 里改不动，新增约 20 个事件类型需要 12 步表重建；更要紧的是它坐在发布事务内部，过期一条就等于发布失败——**已解决**，见 §2.11；
19. v0.11 与 v0.12 对 Reader 深链接规定了两种路径形态，先落地的那个会变成永久 redirect 契约；
20. v0.10 §8.1 明写验证链接“不必改成单独路由”，v0.11 §3.1 却改成了 `/verify-email`、`/reset-password`，两边都没承认这个取代关系，也没规定已发出邮件的过渡窗口。

---

# 1. P0：实现前必须修正

## 1.1 Capability contract 已冲突

v0.10 仍把 active account 写成：

~~~text
can_create_story = true
~~~

但后续正式模型已经变成：

~~~text
can_publish_route
can_derive_story
can_create_original_story
~~~

正确语义：

- active Member：可以 publish community route、derive Variant；
- Creator：额外可以 create Original；
- Story owner 是否能写 Canon，是 resource ownership/policy，不是纯账号 capability。

所有文档和未来 UserOut 应统一使用后一套。

## 1.2 Creator grant 只控制“创建新的 Original”

旧 Creator 文档有一处把 Original Canon 写入也绑定 active Creator grant。

这会产生错误：

~~~text
Creator 创建 Original
→ grant 被撤销
→ 他仍然是 owner
→ 却突然不能维护自己的已存在作品
~~~

正式规则改为：

> CreatorGrant 只允许创建新的 Original Story。

既有 Story 的管理权来自 owner_id。真正需要禁止 owner 写入时，应使用独立的 account suspension / moderation control，而不是滥用 CreatorGrant。

## 1.3 当前没有 Route entity

当前服务端 provenance 规则中，每次 community publish 都创建一个新 node，并令：

~~~text
branch_root_node_id = node 自己
~~~

因此现在的“route”更多是产品语言，不是持久化实体。

v0.12 的：

~~~ts
{ kind: 'route', routeId: string }
~~~

目前无法实现。

v0.12 应改成：

~~~ts
type PlaybackPolicy =
  | { kind: 'canon' }
  | { kind: 'path-to-node'; targetNodeId: string }
~~~

因为当前树结构下，从 root 到 targetNode 有唯一 ancestry path。

只有未来真的出现“一条命名路线包含多个 transition / scene”的需求时，再引入 Route entity。

## 1.4 当前 Narrative Graph 实际是 Narrative Tree

nodes.parent_id 只有一个 parent，且 parent-child 同 Story。

因此当前模型支持：

~~~text
A
├─ B
└─ C
~~~

但不支持：

~~~text
A → B ┐
      ├→ D
A → C ┘
~~~

也不支持同一个 Scene 被多个 transition 复用。

文档可以继续把 Narrative Graph 作为产品总称，但工程文档必须写清：

> v0.x persisted topology is a rooted tree.

未来真正需要：

- route merge；
- condition/effect；
- inventory/state；
- timed choice；
- multiple edges to one scene；

时，再抽 first-class Transition/Edge。

现在不要为了“未来影游”提前改表。

## 1.5 Variant remix rights 缺失

Variant 可以从 community node 衍生时，source node 的文字可能不是 Story owner 写的。

所以：

~~~text
Story.derivation_policy = open
~~~

本身不足以回答：

> community author 是否同意自己的贡献成为另一个独立 Story 的来源？

v0.11 必须增加最小规则：

- 发布 community route 前明确提示当前 Story 是否允许 in-platform derivation；
- 用户发布即同意该贡献在 BranchVerse 内按 provenance + attribution 被继续衍生；
- derive 时同时检查 Story policy 与 source content eligibility；
- 直接 source author 永久保留 attribution；
- Story policy 的关闭只阻止未来 derivation，不破坏已经产生的 Variant；
- 平台外授权、商业授权、模型训练授权不由这个开关推导。

在没有完成这套规则前，最保守实现可以只允许从 Canon node derive Variant。

## 1.6 SPA deep link 目前会出问题

规划要使用：

~~~text
/story/:storyId/read/:nodeId
/search
/studio/...
~~~

但生产环境当前用 FastAPI StaticFiles(directory, html=True) 挂载 /。

它不会自动把任意未知路径回退到 index.html。

所以直接刷新：

~~~text
/story/xxx/read/yyy
~~~

会 404。

正式 Router slice 必须同时实现：

- Vue Router；
- production SPA fallback；
- API / health / docs 不得被 fallback 吞掉；
- deep-link reload integration test；
- browser back/forward test。

## 1.7 中文搜索不能只写“SQLite FTS5”

FTS5 默认 unicode61 把连续 Unicode letter/number run 当一个 token。中文正文没有空格时，默认行为并不等价于“中文关键词子串搜索”。

第一版应明确：

- 优先验证 SQLite build 是否支持 trigram tokenizer；
- 中文正文使用 trigram/substring-oriented strategy；
- 2 个汉字查询要有 fallback，因为 trigram full-text token 至少 3 个 Unicode 字符；
- title/handle exact/prefix 仍走普通索引；
- 不把原始 FTS query syntax 直接透传。

必须用真实中文 fixture 测：

~~~text
“她站在空荡荡的站台上”
查询：站台
查询：空荡
查询：列车
~~~

---

# 2. P1：同一里程碑应修正

## 2.1 Story status × visibility × moderation 必须分层

三个概念不能混：

~~~text
status
→ draft / published / archived
→ 作者生命周期

visibility
→ public / unlisted / private
→ 谁能看

moderation_state
→ active / hidden / redacted
→ 平台治理
~~~

建议访问规则：

| status | visibility | 普通读者 | owner |
| --- | --- | --- | --- |
| draft | any | 否 | 是 |
| published | public | 是 | 是 |
| published | unlisted | 有直接链接可读，不进发现页 | 是 |
| published | private | 否 | 是 |
| archived | public/unlisted | 可保留历史只读入口 | 是 |
| archived | private | 否 | 是 |

moderation_state 在上面再做最终 gate。

hidden/redacted 不允许被 Search/Library/新 branch/新 Variant 使用，但 node/story id 与 provenance anchor 保留。

## 2.2 Moderation 不能只写“admin hide node”

需要至少一个可落地字段/语义。

第一版不需要后台，但需要：

~~~text
nodes.moderation_state
stories.moderation_state
~~~

以及 CLI/admin script。

删除中间 node 会破坏别人 descendants，所以治理动作优先：

~~~text
active → hidden / redacted
~~~

而不是物理 DELETE。

后代可以保留，但正常导航遇到被治理 anchor 时显示“来源内容不可用”占位，而不是泄漏正文。

## 2.3 Story provenance 需要应用层不变量

Variant 必须满足：

- source node belongs to source story；
- source story published/eligible；
- origin_story_id 正确继承；
- derivation_depth = parent depth + 1；
- original depth = 0；
- provenance fields 创建后不可普通编辑；
- 不允许 Story derivation cycle。

这些不是单靠当前 FK 能保证的，需要 StoryService + migration integrity test。

## 2.4 SQLite migration 草案要适配现有 migration framework

当前数据库 migration 是 transaction + PRAGMA foreign_keys=ON。

因此：

- ADD COLUMN + REFERENCES 只能以 NULL default 增加；
- origin_story_id 在 upgraded DB 中不能简单通过 ADD COLUMN 同时做 NOT NULL；
- fresh/upgraded schema 还要满足仓库现有“schema identity”测试。

建议 v0.11 migration：

- enum-like 字段用 CHECK + safe default；
- origin_story_id 先 nullable FK，migration backfill；
- application invariant 要求所有正常 Story 非 NULL；
- integrity test 检查无 NULL；
- 不为了一个 NOT NULL 约束现在重写整张 stories 表。

## 2.5 Story id 应服务端生成

当前 StoryCreate.id 来自客户端，是早期 demo 语义。

开放 Creator 后不应让浏览器决定永久主键，否则会出现：

- id collision；
- slug squatting；
- 标题改名与 id 混淆；
- 客户端与存储耦合。

正式 API：

~~~text
POST /stories
POST /stories/{source}/derive
~~~

由服务端生成 immutable story id。

以后若需要漂亮 URL，单独增加 mutable/unique slug；不要拿 title 当主键。

Seed/internal import 可以保留 explicit id 的内部接口。

## 2.6 Account deletion 必须适配 draft lifecycle

当前删除逻辑会保留并 tombstone 所有 owned stories。

加入 draft 后，这不再总是合理。

正式规则：

- published Story / published Node：保留 graph anchor，匿名化作者；
- draft Story / unpublished draft content：默认应删除，而不是永久保留私人草稿；
- 若 draft 已被其他持久化对象引用，则先做完整依赖检查；
- creator_grants / applications / sessions / tokens 删除；
- Search index 同步删除或重建；
- Privacy 文档同步更新。

## 2.7 Map 的 visited 状态当前不存在

现有 reading progress 只有当前 path。

用户：

~~~text
A → B
回到 A
A → C
~~~

之后 B 会从 path 消失，但 Map 仍应该知道 B 已读。

ReadingProgress v2 需要：

~~~text
currentPath
visitedNodeIds
~~~

visitedNodeIds 可 local-first、去重并设合理上限。

## 2.8 Analytics 需要 event authority + idempotency

未来事件分两类：

客户端行为：

- story_open；
- choice_select；
- map_open；
- search_result_open。

服务端事实：

- branch_publish；
- story_publish；
- variant_story_created。

客户端不能伪造服务端事实。

建议事件增加 event_id，并对需要精确漏斗的 client event 做唯一约束/幂等；至少明确同一事件重试不能重复计数。

Analytics 仍不是训练数据。

## 2.9 Search authors 只能搜索公开贡献者

不能把所有注册账号变成可搜索用户目录。

“作者搜索”只返回至少拥有一项当前可见公开内容的 PublicAuthor。

UserOut 与 PublicAuthor 必须继续分开，PublicAuthor 永不含 email/account state。

## 2.10 CORS 要跟上 PATCH

Creator 规划新增 PATCH endpoints，但当前 CORS allow_methods 没有 PATCH。

同源生产不受影响，但仓库明确支持显式跨 origin 配置，所以实现 Studio API 时必须补 PATCH 并测试。

## 2.11 events 表的 CHECK 约束不是零成本

v0.11 §17.1 写的是“继续使用 SQLite 的 events 表即可”，v0.12 又新增 9 个事件类型。但当前 schema 是：

~~~sql
event_type TEXT NOT NULL CHECK (event_type IN ('play', 'complete', 'branch_open', 'branch_publish'))
~~~

SQLite 无法 ALTER 一条 CHECK 约束。v0.11 + v0.12 合计约 20 个新事件类型，意味着 **12 步表重建**
（建新表 → 拷数据 → drop → rename），与本报告 §2.4 是同一类约束，也正是 `AGENTS.md` §7 警告的
“不要写跑不起来的迁移伪代码”。

但比迁移成本更要紧的是**失败半径**：`StoryService.create_node` 在发布事务**内部**写它的
`branch_publish` 事件，而 `test_publish_event_failure_rolls_back_node_and_retry_key` 证明 events 插入
被拒时节点会一起回滚。所以一条忘了更新的 CHECK 不是“少一条埋点”，而是**发布路径整体失败**。

*已解决*：采用方案 A。migration 4（`_event_type_check_removed`）重建 events 表去掉 CHECK，SCHEMA 同步，
枚举收归新模块 `server/app/event_types.py` 单一持有；方案 B 被否，因为它把产品里改动最频繁的枚举变成
每次改动都要付一次表重建的税，而漏付的代价落在发布路径上。重建有三个刻意的细节：

- **不需要 `PRAGMA foreign_keys=OFF`**：没有任何表对 `events` 建外键，它永远只是子表。这一点必须核实，
  因为现有迁移框架在 `BEGIN IMMEDIATE` **之前**就执行了 `PRAGMA foreign_keys = ON`，而该 pragma 在事务内
  是 no-op —— 框架无法为单条迁移临时关闭它。
- **恢复 `sqlite_sequence`**：AUTOINCREMENT 的意义是承诺 id 永不复用，而普通重建会把它悄悄降级成
  `max(存活 id)`，删过行就更低。v0.12 §18 计划把 `event_id` 交给客户端做去重，复用 id 会是真问题。
- **两个索引随表重建**：索引属于表，drop 表就一起没了。

DB 层的拦截没有消失，而是移到了这张表唯一的 INSERT：`InteractionsRepository.insert_event` 遇到未知类型
直接抛错。对拼写错误这比 CHECK 更早也更准——它在写下错别字的那次运行里失败，而不是在生产环境抛
IntegrityError，更不是被存进去然后在所有读它的聚合里静默缺席。

*本节此前的一处误判，一并更正*：这里和 v0.11 §17.1.1 原先把 `EventType` 缺 `branch_publish` 称为
“既存脱节”（引 `code-audit-2026-09.md` §2.4-4）。**那不是脱节，是机制**：`EventType` 是客户端可写的集合，
排除 `branch_publish` 正是阻止匿名请求自报发布成功、给自己加热 `hot_score` 的手段。真正的缺陷是另外三条
——两个集合没有名字因而意图不可见、`services/stories.py` 用裸字符串写入、没有测试钉住“服务端专属”这个
列表——三条都已修，其中列表那条按 `SERVER_EVENT_TYPES` 参数化，将来新增第二个服务端类型自动被覆盖。

*仍未收口*：

- `test_a_fresh_database_and_an_upgraded_one_end_up_identical` 比较的是 `PRAGMA table_info` 的列与
  `PRAGMA index_list` 的索引，**两者都看不到 CHECK**，所以它兜不住这条约束的漂移。
  `tests/test_event_types.py` 另行对 fresh 与 upgraded 两条路径断言 DDL 无 CHECK，并以“迁移前 fixture 的
  DDL 里确实有 CHECK”作反证，防止断言空转。
- 前端还有两份客户端枚举副本：`src/domain/dataSource.ts:27` 与 `src/communityApi.ts:211`。两份都正确地
  不含 `branch_publish`，所以不是安全问题，但跨栈新增一个事件类型目前要改三处，合理的收口位置是
  `src/types.ts`（依赖链最底层）。留给 v0.11 Phase 5。

另外 v0.12 §18 要求的 client `event_id` + 唯一约束是**真的新列 + 新索引**，不属于“继续用现有表”能
覆盖的范围。

## 2.12 Reader 深链接路径形态必须一次定死

v0.11 §3.1 规定 `/story/:storyId/:nodeId`，v0.12 §2 改成 `/story/:storyId/read/:nodeId` 并要求从前者
redirect。

关键事实：**当前产品没有 Vue Router，裸形态从未对外暴露过。**

所以正确解法不是“先裸后改再重定向”，而是让 v0.11 直接采用 `/read/:nodeId`。否则 v0.11 上线后被分享
的 URL 会把那条 redirect 变成永久兼容契约——一个凭空造出来的负担。

*已修正*：v0.11 §3.1 / §5.3 / Phase 1 已改为 `/read/:nodeId`，creator-v0.11 §16 同步；v0.12 §2 已改为
说明“为什么没有重定向”，避免后来者看到路径形态变化就重新补一条。

## 2.13 验证/重置链接形态被取代，但没人承认

v0.10 §8.1 明确写了：

~~~text
/?mode=community&verify=<token>
不必改成单独路由。
~~~

v0.11 §3.1 却规定：

~~~text
/verify-email?token=...
/reset-password?token=...
~~~

两份文档都没提到这是一次取代。v0.10 的决定本身没错——它不引入 Vue Router，账号操作全走 modal
（`AuthView`）。错的是没写清适用边界，于是"不必改成单独路由"读起来像永久契约。

**注意这里的结论与 §2.12 相反。** §2.12 的旧路径从未对外暴露，所以正确做法是直接用新形态、不留兼容；
而验证/重置链接**已经写进真实发出的邮件里**，所以必须留一段兼容期，否则部署瞬间用户手里的有效链接会 404。

兼容期长度等于配置的 token TTL（`BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES`，代码默认 `24 * 60` 分钟；
reset 规划值 30 分钟），**不能写死 24h**——运维调高 TTL 后，写死的兼容期会短于 token 实际寿命。
过了窗口即可移除，属有期限兼容而非永久契约。

*已修正*：v0.10 §8.1 / §10.5 已标注范围边界与被取代关系；v0.11 §3.1 已写明取代关系、过渡窗口
与"为什么这里需要兼容而 §2.12 不需要"。

---

# 3. P2：为未来保留边界，但现在不要实现

## 3.1 Narrative Player 不等于数据库 Scene 模型

现在仍以 Node.body 为事实源。

前端可以先引入：

~~~text
Node DTO
→ NarrativeScene view model
→ TextRenderer
~~~

未来再增加：

~~~text
ImageRenderer
DialogueRenderer
AudioRenderer
VideoRenderer
~~~

不要现在给 nodes 塞一个巨大 JSON media_payload。

## 3.2 Transition/Edge 是未来迁移点

当出现真正的影游需求再增加：

~~~text
Transition
├─ from_node
├─ to_node
├─ label
├─ order
├─ condition
├─ effects
└─ default
~~~

届时 current parent_id / choice_label 可以迁移成 transition rows。

v0.12 的 default playback 设计不要把未来 transition 语义扩散到很多 UI 组件。

## 3.3 Search provider 保留接口，不提前部署服务

当前：

~~~text
SearchService → SQLite FTS5/trigram
~~~

未来：

~~~text
SearchService → Meilisearch / Typesense / Elasticsearch / vector hybrid
~~~

调用方不变。

## 3.4 Repository 保留数据库替换边界

当前：

~~~text
Service → Repository → SQLite
~~~

未来满足以下真实条件之一再迁 Postgres：

- 多实例；
- 独立 worker；
- 明显 write contention；
- SQLite operational limits 成为实际故障来源。

不要按“项目看起来正规”迁移。

## 3.5 AI provider 与训练数据必须分开

未来：

~~~text
GenerationPort
→ Qwen / OpenAI / local / own model
~~~

AI 输出最终仍转换成标准 Story/Node/Scene domain data。

同时：

> UGC、analytics、remix permission 都不能自动等价为“允许训练模型”。

训练数据导出必须是独立的数据产品与权利/同意流程。

## 3.6 Media storage 以后单独抽象

真正加入图片/音频/视频时：

~~~text
MediaService
→ object storage provider
~~~

数据库只存 asset metadata/reference。

不要把大二进制塞 SQLite，也不要现在提前部署对象存储。

---

# 4. Immersive Mode 的修正

前一版“每个 node 点继续”仍然会打断纯阅读用户。

正确第一版应是：

> **连续滚动一条确定路径。**

~~~text
node 1 prose
────────
node 2 prose
────────
node 3 prose
~~~

确定 successor 时自动预取/追加下一段，不出现 choice UI。

只有：

- 路径结束；
- successor 不确定；
- 用户主动打开 controls；

才打断。

URL 不应该每滚过一个 node 都 push 一条 history。自动进度用 replace/current progress；用户主动跳 Map/Search/choice 时才形成新的导航历史。

---

# 5. Graph UI 的修正

“像 Obsidian”指交互能力，不代表默认 force-directed layout。

叙事是有方向的。

默认：

- Story Map：layered / hierarchical directed layout；
- Story Lineage：tree / DAG lineage layout；
- pan / zoom / fit / focus；
- mobile list fallback。

Force graph 可以以后作为探索视图，不作为第一版主视图。

---

# 6. 文档治理问题

## AGENTS.md

当前仍告诉 Agent：

- 静态 JSON / localStorage 优先；
- backend 后置；
- 只做最小 MVP。

这与当前 FastAPI/SQLite/community backend 和后续规划直接冲突。

AGENTS.md 必须升级成当前仓库的执行规则，否则未来 Codex 会被错误上下文带偏。

## 历史文档

以下文档应明确标注 historical/non-normative：

- docs/mvp.md；
- docs/platform-v0.3.md；
- docs/backend-v0.4.md；
- docs/architecture-v0.6.md。

它们保留历史价值，但不能和 2026-09 的当前计划抢“真相来源”。

---

# 7. 当前规范优先级

实现时按以下优先级解释冲突：

1. 当前代码 + tests（描述已经实现的事实）；
2. docs/architecture-evolution.md（长期边界与演进规则）；
3. v0.10/v0.11/v0.12 当前规划；
4. docs/architecture.md（当前 implemented architecture）；
5. README；
6. historical docs。

规划不能假装已经实现；当前代码也不能因为历史实现方式阻止经过审计的新设计。

---

# 8. 最终判断

前几轮不是“全错”。

真正的问题是：

> **产品概念推进得比数据模型、权限模型、部署模型快了一步。**

这是可以修的，而且现在修成本很低。

目前最不应该做的是马上开始同时实现 Creator、Variant、Immersive、Graph、Search。

正确顺序：

~~~text
先统一 architecture contracts
→ 修正文档冲突
→ v0.10 Auth
→ v0.11 Reader/Creator foundation
→ v0.12 Immersive/Search/Graph
→ 真人测试
~~~

在这之前不新增 Universe、Transition、Postgres、搜索集群、AI orchestration 或多模态存储。
