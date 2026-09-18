# BranchVerse Architecture Evolution Principles

> Status: **normative**
>
> Purpose: 规定 BranchVerse 在继续扩展 Creator、Variant、Immersive、Search、Graph、AI 和多模态时，哪些边界必须稳定，哪些实现可以替换，以及什么时候才值得引入更重的基础设施。
>
> This document is about **extension seams, not future-feature implementation**.

---

# 0. Architecture thesis

BranchVerse 当前保持 **modular monolith**：

~~~text
Vue application
      │
      ▼
FastAPI application
      │
 ┌────┼─────────────────────────────────────┐
 │    │        │         │        │         │
Auth Story  Narrative  Explore  Search  Interaction
 │    │        │         │        │         │
 └────┴────────┴─────────┴────────┴─────────┘
      │
 Repository / infrastructure ports
      │
    SQLite
~~~

未来功能优先“加模块/实现 provider”，而不是修改所有旧模块。

核心原则：

> **稳定领域语义；允许 UI、数据库、搜索、AI、媒体实现逐步替换。**

---

# 1. 长期稳定的领域核心

这些概念值得长期保留：

## Identity / Policy

- Account；
- account state；
- capability；
- ownership；
- visibility；
- moderation。

## Story

- Story identity；
- owner；
- lifecycle；
- Story-level derivation provenance；
- branch / derivation policies。

## Narrative

当前：

- Node；
- single-parent ancestry；
- kind；
- author；
- immutable publication provenance。

未来可扩：

- Transition；
- state/effects；
- scene/media blocks。

## Interaction

- reading events；
- reactions；
- publication facts；
- idempotency。

## Discovery

- Library；
- Search；
- Map；
- Lineage；
- ranking。

这些是 domain semantics，不应该由某个 Vue component、SQLite SQL 或 AI provider 决定。

---

# 2. 当前 topology：Tree first, Graph later

工程上必须精确描述当前能力。

v0.x：

~~~text
Story
└─ rooted Node tree
   └─ every node has at most one parent
~~~

产品可以称“叙事图”，但 persistence 目前不是 general DAG。

只有出现以下真实需求才引入 Transition：

- merge/rejoin；
- same scene reachable from multiple paths；
- conditions；
- state effects；
- inventory；
- timed choice；
- edge-specific media/analytics。

目标迁移路径：

~~~text
today:
parent_id + child.choice_label

future:
Transition(from, to, label, order, condition, effects)
~~~

因此新代码不得到处假设“choice 永远属于 child”。Choice 读取应逐渐集中在 NarrativeService / DTO conversion。

---

# 3. Frontend：Narrative Player + Renderer seam

Player 负责：

- narrative position；
- playback mode；
- navigation；
- progress；
- controls。

Renderer 负责：

- 这一段内容怎么呈现。

~~~text
NarrativePlayer
      │
      ▼
NarrativeScene
      │
 ┌────┼──────────┬──────────┐
Text Dialogue   Image      Video
~~~

v0.12 只实现 TextRenderer。

不要现在：

- 创建多模态数据库；
- 加视频 pipeline；
- 给 Node 塞通用 JSON renderer config。

但 Player component 不应该直接遍地读取 node.body；先通过一个轻量 NarrativeScene view model。

---

# 4. Frontend ports：避免 StoryDataSource 变成 God interface

当前 StoryDataSource 已同时包含 read、publish、like、events。

继续扩展 Search/Map/Studio 后不能无限加方法。

逐步拆成小 port：

~~~text
StoryReadPort
StoryWritePort
StoryExplorePort
SearchPort
InteractionPort
AuthPort
~~~

规则：

- 不为了抽象而一次性重写现有 adapter；
- 当某个新 Slice 第一次需要新能力时再拆；
- local/API adapter 可以实现多个 port；
- UI/composable 依赖最小接口。

---

# 5. Backend：Router → Service → Repository

边界保持：

~~~text
HTTP Router
→ validation / dependency injection / status code
→ Application Service
→ domain policy / transaction boundary
→ Repository
→ SQL
~~~

禁止：

- Router 直接拼业务 SQL；
- Vue 决定权限；
- Repository 决定产品 policy；
- SearchService 复制一套 visibility 规则。

Authorization 应集中成可复用 policy/service，并在每次资源访问时重新判断。

---

# 6. Policy model：Capability + Resource attributes

不要硬编码：

~~~text
if role == 'creator'
~~~

优先：

~~~text
account capability
+
resource ownership
+
resource lifecycle
+
visibility
+
moderation state
+
story policy
~~~

例如：

~~~text
create Original
= can_create_original_story

write Canon
= actor owns Story
  AND Story writable
  AND actor/account not suspended

derive Variant
= can_derive_story
  AND source Story derivation_policy=open
  AND source content derivation-eligible
~~~

CreatorGrant 只是 capability source，不是万能角色。

---

# 7. Story lifecycle、visibility、moderation 正交

三个轴必须分开：

~~~text
Lifecycle:
draft / published / archived

Visibility:
public / unlisted / private

Moderation:
active / hidden / redacted
~~~

任何 Library、Reader、Search、Map、Lineage、Derive API 都调用同一套 access policy。

不要每个模块自己猜。

---

# 8. Provenance is append-only metadata

普通编辑不能改变：

- Node creation source；
- branch depth；
- Story derivation source；
- origin Story；
- derivation depth。

未来 revision system 到来后：

~~~text
Node
└─ NodeRevision[]
~~~

Variant 可 pin 到 source revision。

在那之前，published source content 普通用户不可破坏性改写；平台治理使用 hidden/redacted，而不是删除 graph identity。

---

# 9. Search provider seam

应用层只认识：

~~~text
SearchPort.search(query, scope, filters)
~~~

v0.12：

~~~text
SQLite FTS5/trigram
~~~

未来才可能：

~~~text
Meilisearch
Typesense
Elasticsearch
hybrid vector search
~~~

迁移触发条件是实际 relevance/performance/scale 问题，不是“项目变大了”。

---

# 10. Database seam

当前 SQLite 继续成立。

迁 Postgres 的触发条件：

- 需要多 API instance；
- 独立 worker 同时高频写；
- writer contention 已经可测；
- 数据量/查询让 SQLite 成为实际瓶颈；
- operational requirement 需要 client/server DB。

迁移前：

~~~text
Service → Repository
~~~

不能泄漏 SQLite-specific row/SQL 到 Vue 或 domain types。

---

# 11. Domain events：为 analytics / recommendation / future training 留出口

业务事实先产生稳定事件语义：

~~~text
choice_selected
route_published
variant_created
story_published
story_completed
~~~

区分：

- client-observed behavior；
- server-authoritative fact。

未来：

~~~text
Analytics consumer
Recommendation consumer
Creator dashboard
Dataset export
~~~

都消费稳定事件，而不是重新修改核心写路径。

当前仍可存 SQLite events table，不引入 Kafka/queue。

---

# 12. AI is a provider, not the domain

未来 AI：

~~~text
GenerationPort
├─ hosted model
├─ local model
└─ own narrative model
~~~

输入/输出 DTO 与 provider 解耦。

AI 草稿最终必须变成普通 domain draft，再经过：

- owner edit；
- validation；
- publish policy；
- provenance。

不要产生“AI 专用 Story/Node 类型”。

---

# 13. Training data is a separate product boundary

未来训练自研 narrative model 时：

~~~text
production DB
≠ training dataset
~~~

必须经过独立 export pipeline：

- rights/consent filter；
- moderation filter；
- PII policy；
- provenance；
- dataset version；
- reproducible manifest。

Community remix permission 不自动等价为 AI training permission。

Analytics permission 也不自动等价为 training permission。

---

# 14. Media seam

真正加入图片/音频/视频后：

~~~text
MediaService
→ MediaStore
→ object storage
~~~

DB 存：

- asset id；
- owner；
- media type；
- metadata；
- storage key；
- moderation state。

大二进制不进入 SQLite。

任何 upload 功能上线时再补：

- allowlist；
- size limit；
- content validation；
- safe filename/storage key；
- authorization；
- moderation/report path。

现在不部署对象存储。

---

# 15. API evolution

当前 /api/v1 继续使用。

原则：

- 优先 additive change；
- 新字段尽量 optional/backward-compatible；
- 已分享 Reader URL 保持 canonical/redirect；
- breaking representation change 才考虑新 version；
- aggregate endpoints 返回 object envelope，便于以后加 pagination/metadata。

现有 array endpoint 不为了形式立刻重写；需要 pagination 时增加兼容的新 surface。

---

# 16. SPA routing contract

正式 Vue Router 上线时，前后端共同负责 deep links：

~~~text
Browser URL
→ production server
→ API route if /api/*
→ health if /health
→ otherwise HTML navigation gets index.html
→ Vue Router resolves view
~~~

必须测试：

- direct open；
- refresh；
- back；
- forward；
- copied URL；
- 404 Story/Node；
- API 404 不返回 HTML。

---

# 17. Historical local-first product

本地旧产品继续保留：

- regression fixture；
- architecture reference；
- demo/lab。

但正式 server-backed product 上线后：

> **不要求 legacy local app 与正式产品 feature parity。**

否则每加 Search/Variant/Immersive 都维护两套产品。

长期应把旧入口明确放到 lab/legacy，而不是继续与正式入口并列为两个主产品。

---

# 18. Extension triggers

## Universe

只有出现：

> 一个共享世界观下面存在多部独立、平级 Story，并需要共享角色/设定/资产。

才增加 Universe。

## Transition

只有需要 merge/state/effect/multi-parent 才增加。

## Postgres

只有 SQLite 出现真实 operational constraint 才迁。

## Search service

只有 FTS relevance/scale 不够才迁。

## Queue/worker

只有出现必须异步处理的长任务（例如媒体转码/大模型生成）才增加。

## Object storage

只有真正持久化媒体资产才增加。

## Realtime/WebSocket

只有协同编辑/实时房间成为已验证需求才增加。

---

# 19. Maintainability rules for every new Slice

每个功能 PR 都回答：

1. 这是 domain capability 还是 UI convenience？
2. 权限由哪个 server policy 决定？
3. 是否破坏 provenance？
4. 是否增加新的 source of truth？
5. 是否能通过现有 Service/Repository 边界实现？
6. 是否需要 migration？fresh/upgraded schema 是否一致？
7. private/draft/personal/moderated 内容会不会泄漏？
8. deep link / reload / back 是否成立？
9. telemetry failure 是否会阻塞主流程？
10. 删除账号/内容治理后是否仍成立？
11. 是否真的需要新依赖/新服务？
12. 未来替换 provider 时调用方是否需要重写？

如果第 11 项答案只是“以后可能用到”，则不加。

---

# 20. Target architecture

~~~text
                         BranchVerse Web
                               │
              ┌────────────────┼────────────────┐
              │                │                │
          Discovery      Narrative Player      Studio
              │                │                │
              └────────────────┼────────────────┘
                               │
                        Application Ports
                               │
      ┌──────────┬─────────────┼─────────────┬──────────┐
      │          │             │             │          │
   Identity    Story       Narrative      Explore   Interaction
      │          │             │             │          │
      └──────────┴─────────────┼─────────────┴──────────┘
                               │
                       Service / Policy Layer
                               │
                      Repository / Providers
                               │
           ┌───────────────────┼───────────────────┐
           │                   │                   │
        SQLite             Search impl        Future AI/Media
          now              FTS/trigram          providers
~~~

核心不因 provider 改变而改变。

---

# 21. Anti-overengineering rule

“可扩展”不等于提前实现。

BranchVerse 当前最重要的扩展性来自：

- 清晰边界；
- 稳定 provenance；
- server-authoritative policy；
- migration tests；
- small interfaces；
- additive APIs；
- provider seams。

而不是：

- 微服务；
- Kafka；
- Redis；
- Kubernetes；
- GraphQL；
- 向量数据库；
- event sourcing；
- CQRS；
- 通用插件框架。

这些都等真实需求出现后再引入。
