# BranchVerse v0.11 Creator / Story World 子系统规划

> Status: **partly implemented**（后端 Slice 1–3 与前端 Slice 4 的最小闭环已落地，见 §30）
>
> 实现进度（对照 §30）：
>
> - 🟡 **Slice 1 — Capability split**：`can_create_original_story` 由 `creator_grants` 决定，`POST /stories` 只对活跃 Creator 开放（否则 `403 CREATOR_REQUIRED`），`can_derive_story` 与发布能力分离。
> - 🟡 **Slice 2 — Story lifecycle**：`stories.status` / `branch_policy` / `derivation_policy` / `moderation_state` / `derivation_kind` / `forked_from_*` / `origin_story_id` / `derivation_depth` 与 `nodes.moderation_state` / `derivation_permission` 由新 migration 落地，现有 Story 回填为 `published`；新建 Story 是 `draft`。
> - 🟡 **Slice 3 — Story derivation + Studio API**：`POST /stories/{id}/derive`、`PATCH /stories/{id}`、`POST /stories/{id}/publish|archive`、`PATCH /stories/{id}/branch-policy|derivation-policy`、`GET /studio/stories`、`GET /stories/{id}/lineage`、`GET /creator/me`。
> - 🟡 **Slice 4 — Studio 前端**：`/studio`（`src/StudioView.vue`）有登录、非 Creator 说明、创建草稿与发布；Library 只在 `can_create_original_story` 为真时显示「创作中心」入口。**未完成**：Canon tree / metadata 编辑 / Preview / Publish checklist。
> - ⬜ **Slice 5 / 6**：Creator application 与 Creator analytics 未开始（第一阶段仍用 CLI 邀请）。
>
> Parent plan: [文本分支小说平台前后端产品化规划](text-platform-v0.11.md)
>
> Related: [v0.10 账号体系重构](account-flow-v0.10.md)
>
> Goal: 在不重写 Node provenance 的前提下，引入 Story Owner / Creator 子系统：普通注册用户可以在已有 Story 内续写，也可以从允许衍生的任意路线开启独立 Variant Story；Creator 则额外拥有“从零创建 Original Story”的资格。每个新 Story 都维护自己的 Canon，并永久保留 Story 级来源关系。
>
> Architecture audit note (2026-09-18): 本文按 [architecture audit](architecture-audit-2026-09-18.md) 与 [architecture evolution principles](architecture-evolution.md) 修正；实现时以修正后的 capability、ownership、remix rights、lifecycle/moderation 和 SQLite migration 约束为准。
>
> Product language: 当前阶段把一个顶层 **Story** 视为“故事世界 / 宇宙的最小单位”。暂时不新增 Universe 层；只有当一个世界观下确实需要多个相互独立作品时，才向上抽象 Universe。

---

# 0. 结论

BranchVerse 需要同时支持两层分叉：

~~~text
第一层：Story 内部分支

Story
  └── Node
       ├── Canon route
       ├── Community route A
       └── Community route B

第二层：Story 本身衍生

Original Story
  ├── Variant Story A
  │      ├── own Canon
  │      ├── own Community routes
  │      └── Variant Story A-1
  └── Variant Story B
~~~

因此账号能力不能再简单分成“Creator 能建 Story、Member 不能建 Story”。

正式模型是：

~~~text
Guest
  └─ 阅读公开故事 / 分支

Member
  ├─ 阅读、选择、点赞
  ├─ 在允许的 Story 内创建并发布 community route
  ├─ 从别人 community route 继续写
  ├─ 从允许衍生的 Story / Node 开启 Variant Story
  └─ 成为自己 Variant Story 的 owner，维护它的 Canon

Creator
  ├─ Member 全部能力
  ├─ 从零创建 Original Story
  └─ 成为该 Original Story 的 owner

Admin
  ├─ Creator 资格授予 / 撤销
  └─ 平台级内容治理
~~~

核心原则：

> **所有 active Member 都能创作；Creator 的额外特权只是“从无到有创建原创世界”。**

另一条同样重要的原则：

> **Story Owner 不等于 Creator。**

一个普通 Member 从现有世界衍生出 Variant Story 后，就是那个 Variant Story 的 owner，有权维护其 Canon；他不需要先申请 Creator。

Creator 第一阶段不是职业认证，只是 Original Story creation grant。

---

# 1. 顶层 Story 有两种创建来源

当前 POST /api/v1/stories 对所有 verified user 开放，语义过于宽泛。

正式产品把“创建 Story”拆成两个不同操作。

## 1.1 Original Story：从零创建

~~~text
Creator
→ 创建全新的世界
→ derivation_kind = original
~~~

只有 active Creator 可以做。

这样控制：

- 空壳世界；
- 批量测试 Story；
- 垃圾 Story；
- slug 抢占；
- 首页被低质量顶层世界污染。

## 1.2 Variant Story：从已有路线衍生

~~~text
Active Member
→ 在 Reader 中选择某个允许衍生的 node
→ “从这里开启另一个世界”
→ 创建独立 Variant Story
~~~

这不要求 Creator grant。

因为它不是凭空制造一个顶层世界，而是 BranchVerse 核心玩法的一部分：把一个叙事可能性提升成独立世界继续发展。

因此正确规则是：

> **普通 Member 不能凭空创建 Original Story，但可以从已有世界衍生 Variant Story。**

---

# 2. Story 与 Universe 的边界

## 2.1 v0.11 不新增 Universe 表

当前保持：

~~~text
Story ≈ 一个独立故事世界 / IP 原型
  └── Node graph
       ├── Canon
       └── Community continuations
~~~

Story 已经拥有：

- title；
- subtitle；
- description；
- tags；
- owner；
- root node；
- visibility；
- narrative graph；
- community routes。

这足够承载第一阶段所谓“创建一个宇宙”。

## 2.2 什么时候才抽象 Universe

只有真实需求变成：

~~~text
Universe: 雨夜世界
  ├── Story: 最后一班列车
  ├── Story: 十年前的站台
  ├── Story: 雨停以后
  └── Story: 乘务员外传
~~~

才增加：

~~~text
Universe
  └── Story
       └── Node
~~~

届时 Universe 承载：

- 世界观；
- 共享角色；
- 共享设定；
- 时间线；
- IP owner；
- 跨作品资产。

在没有多个独立 Story 共享一个世界观之前，提前加 Universe 只会制造空抽象。

---

## 2.3 Story Derivation Graph：Story 自己也有 provenance

Node 已经有 ancestry；现在 Story 也需要 ancestry。

建议每个 Story 增加：

~~~text
derivation_kind
forked_from_story_id
forked_from_node_id
origin_story_id
derivation_depth
~~~

示例：

~~~text
S0《雨夜列车》
kind = original
origin_story_id = S0
depth = 0

        ↓ 从 node-27 开启另一个世界

S1《没有驶来的列车》
kind = variant
forked_from_story_id = S0
forked_from_node_id = node-27
origin_story_id = S0
depth = 1

        ↓ 从 S1/node-83 再衍生

S2《永夜站台》
kind = variant
forked_from_story_id = S1
forked_from_node_id = node-83
origin_story_id = S0
depth = 2
~~~

这形成第二张图：

~~~text
Node Graph
+
Story Derivation Graph
~~~

Variant Story 必须永久保留来源，不允许通过普通编辑改写 provenance。

### 不复制整棵 Story

“开启另一个世界”不是复制原 Story 所有 nodes。

第一版语义：

~~~text
source Story / source Node
        ↓
创建 Variant Story shell
        ↓
记录 immutable derivation reference
        ↓
Variant owner 从该剧情状态写自己的新 Canon
~~~

历史上下文通过 lineage 引用原世界；Variant 只存自己新产生的内容。

这可以避免大量正文复制和后续同步问题。

### 与 Node revision 的关系

v0.11 还没有完整 revision system，因此：

> 已经被 Variant Story 引用的公开 source node，不允许破坏性修改或删除。

未来引入 Node Revision 后，Variant 可进一步固定到 forked_from_revision_id。

---

# 3. Creator 资格模型

## 3.1 Creator 作为独立 Grant

不建议把 Creator 永久塞进基础账号 role 字段。

推荐新增：

~~~text
creator_grants
  id
  user_id
  granted_at
  granted_by
  revoked_at
  note
~~~

规则：

~~~text
is_creator = 存在未 revoked 的 creator grant
~~~

优点：

- 能撤销；
- 能追踪授予来源；
- 不污染基础账号状态；
- 以后可自然扩展邀请制、申请制。

## 3.2 Creator Application

公开申请阶段建议新增：

~~~text
creator_applications
  id
  user_id
  project_title
  pitch
  sample
  status
  review_note
  created_at
  reviewed_at
  reviewed_by
~~~

status：

~~~text
pending
approved
rejected
withdrawn
~~~

约束：

- 一个用户同时最多一个 pending application；
- approved 后产生 creator_grant；
- rejected 不删除历史；
- 用户以后可重新申请，新建新的 application row。

## 3.3 第一阶段不必立刻开放公开申请

建议分两步。

### Closed beta

~~~text
Creator 资格
→ CLI / admin script 人工授予
~~~

例如：

~~~bash
python -m scripts.grant_creator <handle>
python -m scripts.revoke_creator <handle>
~~~

先邀请 2–5 个创作者。

### Public beta

再开放：

~~~text
/creator/apply
~~~

这样不会为了第一批测试先做完整审核后台。

---

# 4. Account Capabilities 扩展

不要继续使用含糊的 can_create_story 表达两个不同能力。

推荐服务端 capabilities：

~~~text
can_like
can_publish_route
can_derive_story
can_create_original_story
~~~

### Guest

~~~text
can_like = false
can_publish_route = false
can_derive_story = false
can_create_original_story = false
~~~

### Active Member

~~~text
can_like = true
can_publish_route = true
can_derive_story = true
can_create_original_story = false
~~~

### Creator

~~~text
can_like = true
can_publish_route = true
can_derive_story = true
can_create_original_story = true
~~~

Canon 写入能力不应是一个纯账号 capability。

真正规则是：

~~~text
user owns Story
AND Story lifecycle permits writing
AND account is active/not suspended
AND Story is not moderation-blocked
~~~

也就是说，普通 Member 可以维护自己衍生出来的 Variant Canon。

---

# 5. Story 生命周期、可见性与治理状态必须分开

当前 stories 没有 publication status。Creator 刚创建 Story shell 时如果直接沿用 visibility=public，会出现空 Story 被公开发现的问题。

v0.11 引入三个正交概念：

~~~text
status
→ draft | published | archived

visibility
→ public | unlisted | private

moderation_state
→ active | hidden | redacted
~~~

其中 status 是作者生命周期，visibility 决定受众，moderation_state 是平台治理 gate。三者不能互相代替。

stories 逻辑字段：

~~~text
status
branch_policy
derivation_policy
moderation_state

derivation_kind
forked_from_story_id
forked_from_node_id
origin_story_id
derivation_depth
~~~

## 5.1 draft

- 只有 owner 可管理/读取；
- visibility 不会让 draft 对外公开；
- 不进入 Library/Search/Lineage public discovery；
- owner 可以写 Canon、预览、改 metadata；
- 不接受其他用户 community route / Variant derivation。

## 5.2 published

- public：可进入 Library/Search；
- unlisted：不进入 discovery，但拥有直接链接且通过 access policy 的用户可读；
- private：只有 owner 可读；
- branch_policy / derivation_policy 只在 published 且 access policy 允许时生效。

发布必须显式：

~~~http
POST /api/v1/stories/{story_id}/publish
~~~

不能“创建 Story 时顺便上线”。

## 5.3 archived

- 不进入 Library/Search；
- 不接受新的 community route / Variant；
- 不物理删除历史 node；
- 已有 descendants / Variant provenance 保留；
- public/unlisted 的历史 Story 可保留只读入口；private 仍只有 owner 可读。

## 5.4 moderation_state

第一版至少：

~~~text
active
hidden
redacted
~~~

- hidden：不进入正常 Reader/Search/Map/新创作入口，但保留 graph identity；
- redacted：保留 node/story anchor 与 provenance，正文/简介按治理策略替换为不可用占位；
- 平台治理不能靠物理删除中间 graph node。

最终 access decision 统一由服务端 policy 决定：

~~~text
lifecycle
+ visibility
+ moderation
+ actor
+ ownership
+ Story policy
~~~

---

# 6. Story 发布前置条件

Original 和 Variant 都走显式 publish，但权限来源不同。

共同条件：

- actor 是 Story owner；
- Story status = draft；
- title / description 合法；
- root_node_id 存在；
- root 为该 Story 自己的 canon；
- root author_id = owner；
- narrative ancestry 合法；
- visibility 合法。

Original Story 发布不再次要求 active Creator grant。

CreatorGrant 只在“创建新的 Original Story shell”时检查。Story 一旦创建，后续 Canon/发布/归档管理权来自 owner_id；若账号被平台 suspend，则由独立 account/moderation policy 拒绝写入。

Variant Story 额外要求：

~~~text
derivation_kind = variant
forked_from_story_id 存在
forked_from_node_id 存在
source provenance 仍然有效
owner 是创建该 Variant 的 Member
~~~

普通 Member 不需要 Creator grant 就能发布自己的 Variant Story。

机器码建议：

~~~text
STORY_NO_ROOT
STORY_ROOT_NOT_CANON
STORY_NOT_OWNER
STORY_ALREADY_PUBLISHED
CREATOR_REQUIRED
DERIVATION_NOT_ALLOWED
DERIVATION_SOURCE_INVALID
~~~

---

# 7. 两种 Remix Policy

Story Owner 需要分别控制两种完全不同的创作行为。

## 7.1 branch_policy

回答：

> 别人能不能留在我的 Story 里面继续写？

~~~text
open
closed
~~~

open：

- Active Member 可以创建 community route；
- 可以继续从其他人的 community route 往下写。

closed：

- 仍可阅读已有 community routes；
- 不允许新增 community route。

## 7.2 derivation_policy

回答：

> 别人能不能把这里的剧情带出去，开启一个独立 Variant Story？

~~~text
open
closed
~~~

open：

- 只对 `status=published + visibility=public + moderation_state=active` 的 Story 生效；
- Reader 出现“开启另一个世界”；
- Active Member 可以 derive Variant Story。

closed：

- 不显示衍生入口；
- API 直接拒绝 derive。

这两个开关必须独立。

### 避免 visibility escalation

v0.11 不允许从 unlisted/private Story 创建公开 Variant。最简单的首版规则是：

> **Variant derivation 只对 public Story 开放。**

这样不会因为某个用户拿到 unlisted 链接，衍生一个 public Variant，反向泄漏原 Story 的存在、标题或来源剧情。

以后若确实需要私有世界之间的派生，再单独设计 visibility inheritance/ceiling。

已经发布的 Variant 不会因为 source Story 后来 archived/hidden/改成 private 而被级联删除。此时公开 lineage 只保留必要的 provenance anchor，并把不可再公开的 source metadata/content 渲染为“来源内容不可用”，避免把 visibility 变化变成对下游作品的破坏性操作。

例如：

~~~text
branch_policy = open
derivation_policy = closed

→ 欢迎大家在本世界续写
→ 但不允许把它衍生成独立世界
~~~

也可以：

~~~text
branch_policy = closed
derivation_policy = open

→ 不接受本世界 UGC
→ 但允许别人基于某个节点开启独立变体
~~~

## 7.3 为什么现在不做 review / licensed

未来可以扩展：

~~~text
open
review
closed
licensed
~~~

但 review / licensed 会引入审核、通知、授权记录和更复杂的版权语义。

v0.11 只实现 open / closed。

## 7.4 Community contribution 与 Variant 衍生授权

Story owner 的 derivation_policy 不能单独代表 community author 的授权。

如果允许从 community node 创建 Variant，发布 community route 时必须明确告诉作者：

> 当前 Story 允许站内衍生。发布后，这条贡献可以在 BranchVerse 内被其他用户作为 Variant Story 的来源；系统会永久保留直接来源和作者署名。

第一版规则：

- Canon source：Story.derivation_policy=open 即可，因为 Canon author 必须是 Story owner；
- Community source：除 Story.derivation_policy=open 外，source node 还必须记录作者明确允许站内独立衍生；
- 推荐 Node 字段：`derivation_permission = story_only | in_platform`；
- 既有 community nodes migration 默认 `story_only`，不能把旧内容静默变成已授权衍生；
- 新 community publish 时 UI 明确展示并记录作者选择；
- derive API 同时检查 Story.derivation_policy 与 source content eligibility；
- source node 的直接 author 永久保留 attribution；
- source ancestry 继续通过 provenance 可追溯；
- derivation_policy 从 open 改为 closed 只阻止未来 Variant，不破坏已经创建的 Variant；
- 站内 remix permission 不自动授予平台外商业改编权；
- 站内 remix permission 不自动授予 AI model training 权。

如果这套授权 UI/记录在首个 Variant slice 来不及实现，最保守降级是：

> v0.11 先只允许从 Canon node 创建 Variant；community-node derivation 等授权语义落地后再打开。

---

# 8. 数据库变更

## 8.1 creator_grants

~~~sql
CREATE TABLE creator_grants (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_at TEXT NOT NULL,
    granted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    revoked_at TEXT,
    note TEXT NOT NULL DEFAULT ''
);

CREATE UNIQUE INDEX one_active_creator_grant_per_user
ON creator_grants(user_id)
WHERE revoked_at IS NULL;
~~~

第一阶段只有 CLI 时：

- granted_by 可为 NULL；
- note 可记录 invite / manual；
- revoke 不覆盖旧 grant 历史；
- 重新授予时新增 row，partial unique index 保证同时最多一个 active grant。

## 8.2 creator_applications

公开申请开放时再建：

~~~sql
CREATE TABLE creator_applications (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_title TEXT NOT NULL,
    pitch TEXT NOT NULL,
    sample TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn')),
    review_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX one_pending_creator_application_per_user
ON creator_applications(user_id)
WHERE status = 'pending';
~~~

如果 v0.11 先邀请制，这张表可以延后。

## 8.3 stories 新字段

当前 Database migration 在 transaction 中运行且 foreign_keys=ON，因此 migration SQL 必须遵守 SQLite ALTER TABLE 限制。

建议：

~~~sql
ALTER TABLE stories ADD COLUMN status TEXT NOT NULL DEFAULT 'draft'
  CHECK (status IN ('draft', 'published', 'archived'));
ALTER TABLE stories ADD COLUMN branch_policy TEXT NOT NULL DEFAULT 'open'
  CHECK (branch_policy IN ('open', 'closed'));
ALTER TABLE stories ADD COLUMN derivation_policy TEXT NOT NULL DEFAULT 'open'
  CHECK (derivation_policy IN ('open', 'closed'));
ALTER TABLE stories ADD COLUMN moderation_state TEXT NOT NULL DEFAULT 'active'
  CHECK (moderation_state IN ('active', 'hidden', 'redacted'));

ALTER TABLE stories ADD COLUMN derivation_kind TEXT NOT NULL DEFAULT 'original'
  CHECK (derivation_kind IN ('original', 'variant'));
ALTER TABLE stories ADD COLUMN forked_from_story_id TEXT REFERENCES stories(id) ON DELETE RESTRICT;
ALTER TABLE stories ADD COLUMN forked_from_node_id TEXT REFERENCES nodes(id) ON DELETE RESTRICT;
ALTER TABLE stories ADD COLUMN origin_story_id TEXT REFERENCES stories(id) ON DELETE RESTRICT;
ALTER TABLE stories ADD COLUMN derivation_depth INTEGER NOT NULL DEFAULT 0
  CHECK (derivation_depth >= 0);
~~~

`origin_story_id` 在 upgraded schema 中保持 storage-level nullable，是为了不为一个 NOT NULL 约束重建整张被 nodes 引用的 stories 表。应用层与 migration integrity test 要求所有正常 Story 最终都有 origin_story_id。

migration backfill：

~~~text
所有现有 Story:
  status = published
  moderation_state = active
  derivation_kind = original
  origin_story_id = self.id
  derivation_depth = 0
~~~

fresh Story：

~~~text
Original:
  id = server-generated immutable id
  status = draft
  derivation_kind = original
  forked_from_story_id = null
  forked_from_node_id = null
  origin_story_id = self.id
  derivation_depth = 0

Variant:
  id = server-generated immutable id
  status = draft
  derivation_kind = variant
  forked_from_story_id = source Story
  forked_from_node_id = source Node
  origin_story_id = source.origin_story_id
  derivation_depth = source.derivation_depth + 1
~~~

Service 必须额外验证：

- source node belongs to source Story；
- derivation fields 创建后不可普通 PATCH；
- origin/depth 继承正确；
- 不形成 Story derivation cycle；
- source Story/content 当前允许 derive。

Node ids / 现有 provenance 不变。

## 8.4 nodes 的治理与衍生授权字段

为了让“隐藏内容”和“从 community route 开新世界”真正可实现，Node 需要两个独立概念：

~~~sql
ALTER TABLE nodes ADD COLUMN moderation_state TEXT NOT NULL DEFAULT 'active'
  CHECK (moderation_state IN ('active', 'hidden', 'redacted'));

ALTER TABLE nodes ADD COLUMN derivation_permission TEXT NOT NULL DEFAULT 'story_only'
  CHECK (derivation_permission IN ('story_only', 'in_platform'));
~~~

语义：

~~~text
moderation_state
→ 平台是否允许正常展示/继续创作

derivation_permission
→ community author 是否允许该 node 成为独立 Variant Story 的 source
~~~

Canon node 的独立衍生授权由 Story owner 的 `derivation_policy` 决定，不需要 community consent 字段。

既有 community nodes 默认 `story_only`，避免对历史内容做追溯式授权。

# 9. 后端分层

继续沿用 routers / services / repository。

## Repository

负责 SQL：

~~~text
AccountRepository
  has_creator_grant
  grant_creator
  revoke_creator

CreatorRepository
  create_application
  get_latest_application
  list_pending_applications
  update_application_status

StoryRepository
  list_owned_stories
  update_story_metadata
  update_story_status
  update_branch_policy
  update_derivation_policy
  insert_original_story
  insert_variant_story
  get_story_lineage
~~~

CreatorRepository 是否独立文件按体量决定，不为了名字强拆。

## Service

新增 CreatorService，负责：

- application 状态规则；
- grant / revoke；
- Creator capability；
- 防止重复 pending application。

StoryService 增加：

- create original draft；
- derive variant draft；
- update owned story；
- publish story；
- archive story；
- branch policy enforcement；
- derivation policy enforcement；
- Story lineage validation。

“是不是 Creator”是业务规则，不写进 Repository。

## Router

建议：

~~~text
/api/v1/creator/*
~~~

以及现有 stories API。

Creator API：

~~~http
GET  /api/v1/creator/me
POST /api/v1/creator/applications
GET  /api/v1/creator/applications/me
~~~

Story authoring：

~~~http
GET   /api/v1/studio/stories
POST  /api/v1/stories
POST  /api/v1/stories/{story_id}/derive
PATCH /api/v1/stories/{story_id}
POST  /api/v1/stories/{story_id}/publish
POST  /api/v1/stories/{story_id}/archive
PATCH /api/v1/stories/{story_id}/branch-policy
PATCH /api/v1/stories/{story_id}/derivation-policy
GET   /api/v1/stories/{story_id}/lineage
~~~

CORS compatibility:

当前 `main.py` 的 credentialed CORS allow_methods 没有 `PATCH`。如果继续支持显式跨-origin 前端，Studio mutation slice 必须把 PATCH 加入 allowlist 并补集成测试；同源生产不能掩盖这个兼容问题。

语义：

~~~text
POST /stories
→ Creator only，创建 Original draft

POST /stories/{story_id}/derive
→ Active Member，基于 source node 创建 Variant draft
~~~

现有：

~~~http
POST /api/v1/stories/{story_id}/nodes
~~~

继续统一用于 Creator 写 canon 和 Member 写 community。

---

# 10. Story 创建 API 必须拆成 Original 与 Variant

## 10.1 Original

~~~http
POST /api/v1/stories
~~~

要求：

~~~text
active verified account
AND can_create_original_story
AND active Creator grant
~~~

创建：

~~~text
derivation_kind = original
status = draft
~~~

失败：

~~~text
403 CREATOR_REQUIRED
~~~

## 10.2 Variant

~~~http
POST /api/v1/stories/{source_story_id}/derive
~~~

请求至少包含：

~~~json
{
  "source_node_id": "node-...",
  "title": "没有驶来的列车",
  "subtitle": "...",
  "description": "...",
  "tags": []
}
~~~

要求：

~~~text
active verified Member
AND can_derive_story
AND source Story.status = published
AND source Story.visibility = public
AND source Story.moderation_state = active
AND source Story.derivation_policy = open
AND source node moderation_state = active
AND source node belongs to source Story
AND source content derivation eligibility passes
~~~

创建后：

~~~text
owner_id = actor
status = draft
derivation_kind = variant
forked_from_story_id = source_story_id
forked_from_node_id = source_node_id
origin_story_id = source.origin_story_id
derivation_depth = source.derivation_depth + 1
~~~

前端和后端都不能把“derive”误实现成复制所有 source nodes。

---

# 11. create_node 权限矩阵

## kind = canon

共同要求：

~~~text
actor == story.owner_id
AND story.status != archived
AND account is active/not suspended
AND story.moderation_state = active
~~~

Original 与 Variant 在“维护既有 Story Canon”这件事上都不再次要求 CreatorGrant。

CreatorGrant 只在创建新的 Original Story 时检查。

这正是“Member 可以把一个分支发展成自己的新世界”的关键。

## kind = community

要求：

~~~text
active account
AND story.status == published
AND story.branch_policy == open
~~~

不要求 Creator，也不要求 Story owner。

用户可以：

- 从 Canon 续写；
- 从别人的 community route 继续写；
- 发布自己的 community route。

closed 时：

~~~text
403 COMMUNITY_BRANCHING_CLOSED
~~~

## kind = personal

维持现状，v0.11 不开放服务端 personal route publishing。

---

# 12. 前端信息架构

Reader 和 Studio 仍然分开，但 Studio 的访问者应定义为：

> **Story Owner，而不是 Creator。**

Creator 拥有 Original Story；普通 Member 也可能拥有自己衍生的 Variant Story。

## Reader

普通用户在 Story / Node 页面拥有两个不同创作动作：

~~~text
[从这里续写]
→ 留在当前 Story
→ 创建 community route

[开启另一个世界]
→ 创建独立 Variant Story
→ 当前用户成为新 Story owner
~~~

第二个按钮只有在：

~~~text
active account
AND derivation_policy = open
~~~

时出现。

产品 UI 不使用 fork 一词。

## Member 头像菜单

没有拥有 Story：

~~~text
我的账号
申请成为创作者
退出
~~~

已经拥有 Variant Story：

~~~text
我的故事
我的账号
申请成为创作者
退出
~~~

## Creator 头像菜单

~~~text
创作中心
我的账号
退出
~~~

“创作中心 / 我的故事”可以最终指向同一个 /studio，只是 CTA 不同：

- Creator 看得到“+ 创建原创故事”；
- 普通 Variant owner 看不到；
- 两者都能管理自己拥有的 Story。

---

# 13. 创作者申请页

路由：

~~~text
/creator/apply
~~~

目的不是审核“够不够专业”，而是过滤：

- 测试账号；
- 机器人；
- 完全没有创作意图的人。

界面：

~~~text
申请成为创作者

创建新的故事世界后，
其他读者可以沿着你的官方故事继续探索和续写。

你准备创建什么？
[故事 / 世界名称]

用一句话介绍它
[____________________________]

简单说说这个故事
[____________________________]
[____________________________]

可选：贴一小段开篇或创作计划
[____________________________]

[提交申请]
~~~

不要要求：

- 真实姓名；
- 身份证；
- 简历；
- 粉丝量；
- 外部平台主页。

---

# 14. 申请状态 UI

## pending

~~~text
创作者申请已提交

我们正在查看你的故事构想。
通过后这里会出现「创作中心」。

[返回故事]
~~~

## approved

capabilities 刷新后：

~~~text
can_create_original_story = true
~~~

导航自动出现“创作中心”。

## rejected

~~~text
这次申请暂未通过。
你可以完善构想后再次申请。
~~~

可选展示简短 review_note。

---

# 15. 创作中心首页

路由：

~~~text
/studio
~~~

对拥有至少一个 Story 的 owner 开放；Creator 即使还没有 Story，也可以进入并创建 Original Story。

界面：

~~~text
创作中心

你的故事世界                         [+ 创建新故事]

┌─────────────────────────────┐
│ 雨夜列车                     │
│ 已发布 · 12 节点 · 31 条社区续写 │
│ 1,284 次阅读                  │
│ [继续创作] [预览]             │
└─────────────────────────────┘

┌─────────────────────────────┐
│ 无声城市                     │
│ 草稿 · 4 节点                 │
│ [继续创作]                    │
└─────────────────────────────┘
~~~

第一阶段只展示当前用户自己拥有的 Story，包括 Original 和 Variant。

不要做复杂 analytics dashboard。

---

# 16. Original 与 Variant 的创建入口

Creator 从零创建 Original：

~~~text
/studio/new
~~~

Member 从 Reader 衍生 Variant：

~~~text
/story/:storyId/read/:nodeId
→ [开启另一个世界]
→ /studio/derive?story=...&node=...
~~~

两种入口最终都创建 draft Story，然后进入同一个 Story Studio。

## Original Step 1：创建 Story Shell

~~~text
创建新的故事世界

名称
[雨夜列车]

一句话介绍
[错过最后一班列车后，她遇见了另一个自己。]

故事简介
[................................]

类型
[悬疑] [情感] [+ ...]

允许读者在你的世界里继续创作吗？
● 允许
○ 暂不允许

允许别人从你的剧情开启独立变体世界吗？
● 允许
○ 暂不允许

[创建并写开篇]
~~~

创建后：

~~~text
status = draft
root_node_id = null
~~~

不进入 Library。

## Step 2：写官方开篇

创建成功后直接进入 Studio：

~~~text
《雨夜列车》  草稿

官方开篇

标题
[最后一班列车]

正文
[................................]

接下来会发生什么？
[新增官方选择]

[保存草稿]    [预览]
~~~

不要要求 Creator 一次写完整个故事。

---

## Variant：从当前剧情开启另一个世界

Reader 中点击：

~~~text
[开启另一个世界]
~~~

进入：

~~~text
基于「她没有登上列车」开启另一个世界

新故事名称
[没有驶来的列车]

一句话介绍
[如果那晚所有列车都停止运行……]

故事简介
[................................]

这个新世界是否允许其他人续写？
● 允许
○ 暂不允许

是否允许它继续产生新的变体世界？
● 允许
○ 暂不允许

[创建变体并开始写]
~~~

页面必须显示来源：

~~~text
衍生自《雨夜列车》
起点：「她没有登上列车」
原作者 @xxx
~~~

创建后进入同一个 /studio/story/:storyId。

---

# 17. Story Studio / 创作工作台

路由：

~~~text
/studio/story/:storyId
~~~

推荐布局：

~~~text
← 创作中心     《雨夜列车》      草稿 / 已发布

[内容] [故事信息] [社区设置]

--------------------------------

官方路线

开篇
  ↓
她留在站台
  ├─ 追上陌生人
  └─ 等下一班车

[+ 添加官方剧情]

--------------------------------

[预览故事]               [发布故事]
~~~

不要一开始就把 graph 编辑器做成复杂画布。

第一版用树状结构：

- 看 parent-child；
- 点击 node 编辑；
- 新增官方选择；
- Preview。

现有 visual graph 留作辅助“故事地图”，不作为主编辑器。

---

# 18. Studio 三个 Tab

## 内容

- Canon tree；
- 新建 canon node；
- 编辑允许编辑的 Canon；
- Preview。

## 故事信息

- title；
- subtitle；
- description；
- tags；
- visibility。

## 社区设置

第一版有两个独立开关：

~~~text
允许社区续写
[开 / 关]

允许衍生新世界
[开 / 关]
~~~

说明：

> “社区续写”控制别人在当前 Story 内写 community route；“衍生新世界”控制别人能否从这里创建独立 Variant Story。

关闭任何开关都不删除已经存在的历史内容，只阻止新的创建。

---

## 18.1 Draft 并发保护

即使第一阶段只有单 Owner，同一个人也可能同时开两个浏览器 Tab。

Story metadata / draft Canon 编辑不能无条件 last-write-wins 覆盖。

第一版不需要协同编辑，但 PATCH/保存草稿应携带轻量 optimistic concurrency 条件，例如：

~~~text
expected_updated_at
~~~

或 HTTP ETag / If-Match。

如果服务端发现资源已经被另一个保存更新：

~~~text
409 DRAFT_STALE
~~~

前端提示重新载入/复制当前草稿，而不是静默覆盖。

这为以后 story_memberships / collaborative editing 保留了正确迁移方向，同时当前实现成本很低。

---

# 19. Story 发布体验

Creator 点击发布后，前端先展示：

~~~text
发布前检查

✓ 已填写标题
✓ 已填写简介
✓ 已有官方开篇
✓ 官方开篇可访问
✓ 社区续写：开放

[确认发布]
~~~

服务端仍然重新验证。

成功：

~~~text
故事已发布

[查看公开页面]
[继续创作]
~~~

---

# 20. 发布后继续写 Canon

published 后 Creator 仍可新增 Canon node。

但第一版不鼓励自由修改已经公开且形成 descendants 的正文。

建议：

### 允许

- 修改 Story title / description / tags；
- 新增 Canon node；
- 新增官方选择。

### 暂不提供自由修改

- 已经公开且已有 descendants 的 node body；
- 破坏性的 choice_label 修改；
- 删除公开 node。

真正的 versioned edits 后续再做。

---

# 21. Story Owner 与 Creator Grant 是两回事

核心规则：

> Creator grant 决定“能否从零创建 Original Story”；owner_id 决定“能否管理这个 Story”。

如果 Creator 资格被撤销：

- 已发布 Story 不自动删除；
- 不再能从零创建新的 Original Story；
- 已有 Story 保持可读；
- 仍可作为 owner 维护自己已经拥有的 Story Canon；
- 普通 community / Variant 能力按 Member 规则保留。

如果平台需要禁止某个 owner 继续写入，使用独立的 account suspension / moderation control，而不是 CreatorGrant。

管理员以后可单独迁移 owner 或恢复 grant。

---

# 22. 暂时只允许单 Owner

继续保持：

~~~text
stories.owner_id
~~~

不要现在做：

- 多作者 owner；
- editor role；
- producer；
- team workspace。

如果真的出现两个 Creator 合作维护同一世界，再增加 story_memberships。

---

# 23. 公开页面如何体现 Creator

Story 页面可以显示：

~~~text
《雨夜列车》

世界创建者 @槐序

官方故事 · 31 条社区续写
~~~

Creator 是内容来源，不是身份等级炫耀。

不要做金 V、Creator 等级、复杂徽章和排行榜。

---

# 24. Creator 数据埋点

Creator 侧只埋真正能回答产品问题的事件：

~~~text
creator_application_submit
story_draft_created
variant_story_created
canon_node_created
story_publish
branch_policy_changed
derivation_policy_changed
~~~

不要记录编辑器每次按键。

第一阶段关注：

- 有多少获批 Creator 真正创建 Story；
- create Story 后有多少写出 root；
- draft → published 转化；
- published Story 是否有人读；
- 是否产生 community branch；
- 哪些 node 最容易被提升成 Variant Story；
- Variant Story 是否继续产生下一代 Variant。

Creator 漏斗：

~~~text
grant / approved
    ↓
story_draft_created
    ↓
root canon created
    ↓
story_publish
    ↓
first reader
    ↓
first community branch
~~~

其中 first community branch 是很重要的价值时刻：

> Creator 创建的世界第一次被别人真正扩展。

---

# 25. API 摘要

## Creator identity

~~~http
GET /api/v1/creator/me
~~~

如果 v0.10 UserOut capabilities 已足够，普通页面不必额外请求；Studio / application detail 再用。

## Application

~~~http
POST /api/v1/creator/applications
GET  /api/v1/creator/applications/me
~~~

申请要求：

- active account；
- verified email；
- 没有 active Creator grant；
- 没有 pending application。

## Owned Story list

~~~http
GET /api/v1/studio/stories
~~~

返回当前账号拥有的 draft / published / archived Story，不要求账号本身是 Creator。

## Story mutation

~~~http
POST  /api/v1/stories
PATCH /api/v1/stories/{story_id}
POST  /api/v1/stories/{story_id}/publish
POST  /api/v1/stories/{story_id}/archive
PATCH /api/v1/stories/{story_id}/branch-policy
~~~

全部校验 owner / Creator 权限。

---

# 26. 前端目录建议

在正式产品结构上新增：

~~~text
src/
  views/
    CreatorApplyView.vue
    StudioHomeView.vue
    StudioStoryView.vue
    StudioNewStoryView.vue

  components/
    creator/
      CreatorApplicationForm.vue
      CreatorApplicationStatus.vue
      StoryStudioHeader.vue
      StoryMetadataForm.vue
      CanonTree.vue
      CanonNodeEditor.vue
      StoryPublishChecklist.vue
      CommunityPolicyForm.vue

  composables/
    useCreator.ts
    useStudioStory.ts

  adapters/
    creatorApi.ts
~~~

不要把 Creator Studio 逻辑重新塞回 Reader 的 useCommunity。

Reader 和 Studio 是两个不同产品表面。

共享的是：

- auth；
- story/domain types；
- narrative rules；
- API adapter 基础设施。

---

# 27. 后端目录建议

保持单体：

~~~text
server/app/
  routers/
    auth.py
    stories.py
    interactions.py
    creator.py

  services/
    auth.py
    verification.py
    stories.py
    interactions.py
    creator.py

  repository.py
~~~

CreatorRepository 很小时继续放 repository.py。

不要为了一个子系统提前把 repository 拆成十几个文件。

---

# 28. UI 权限与服务端权限边界

前端：

~~~text
can_create_original_story == false
→ 不显示“创建新故事”
~~~

后端：

~~~text
POST /stories
→ 永远重新检查 Creator grant
~~~

任何直接构造 HTTP 请求的 Member 必须收到：

~~~text
403 CREATOR_REQUIRED
~~~

---

# 29. 测试计划

## Creator grant

- Member 不能从零创建 Original Story；
- Creator 可以创建 Original Story；
- revoked Creator 不能创建新的 Original Story；
- grant 不影响普通阅读。

## Application

- active verified Member 可申请；
- guest 不可；
- unverified 不可；
- duplicate pending application 拒绝；
- approved 产生 grant；
- rejected 不产生 grant。

## Story derivation

- Active Member 可以从 derivation_policy=open 的公开 node 创建 Variant；
- Member 不需要 Creator grant；
- Variant owner 能写自己的 Canon；
- Variant 永久记录 source Story / source Node；
- Variant origin_story_id 正确继承；
- derivation_depth 正确 +1；
- derivation_policy=closed 时拒绝；
- source node 不可见时拒绝；
- source content 不具备 derivation eligibility 时拒绝；
- community source 必须 `derivation_permission=in_platform` 并满足 attribution 规则；
- 不复制 source Story 的全部 nodes；
- Story lineage 可从多级 Variant 追溯到 Original；
- Original/Variant create 重试使用同一 Idempotency-Key 不产生重复 Story；
- 同 key 不同 payload 拒绝；
- Story creation/derive 受 account-scoped write limiter。

## Story lifecycle

- create -> draft；
- draft 不进入 public catalog；
- owner 可读取 draft；
- 其他用户不可读取 draft；
- 无 root 不能 publish；
- 合法 draft 可 publish；
- published public Story 进入 catalog；
- archive 后退出 discovery；
- archive 不删除 nodes；
- status / visibility / moderation_state 组合遵循统一 access matrix；
- hidden/redacted 不破坏 provenance anchor。

## Canon permission

- Original owner 可维护自己既有 Story 的 canon；
- Variant owner（即使只是 Member）可维护自己的 Variant canon；
- 其他 Creator 不可写别人的 Canon；
- 非 owner Member 不可写 Canon；
- revoked Creator 仍可维护自己既有 Story，但不能再创建新的 Original。

## Community policy

- published + open -> Active Member 可创建 community node；
- published + closed -> 拒绝；
- draft -> community 发布拒绝；
- archived -> community 发布拒绝；
- open -> closed 不删除已有 community routes；
- draft/metadata stale write 不静默覆盖；
- 既有 community node 未明确 in_platform 授权时不能成为 Variant source；
- 新 community publish 的 derivation consent 被持久化。

## Migration

- fresh database 结构正确；
- upgraded 当前数据库把既有 stories 标为 published + original，并令 origin_story_id 指向自身；
- node ids / provenance / users 不变；
- migration backup 通过；
- schema parity 测试继续绿色；
- origin_story_id backfill 后无正常 Story 为 NULL；
- source Story / source Node / origin / depth invariants 全量校验通过。

---

# 30. 实施 Slice

## Slice 1 — Capability split

- creator_grants；
- can_publish_route；
- can_derive_story；
- can_create_original_story；
- CLI grant/revoke；
- tests。

行为变化：

~~~text
POST /stories
→ Creator only

POST /stories/{story}/derive
→ Active Member
~~~

第一批 Original Creator 用 CLI 邀请。

## Slice 2 — Story lifecycle

- stories.status；
- stories.branch_policy；
- stories.derivation_policy；
- Story-level provenance fields；
- migration；
- existing stories -> published；
- new Story -> draft；
- public catalog 只列 published；
- publish endpoint；
- lifecycle tests。

## Slice 3 — Story derivation + Studio API

- derive Variant endpoint；
- Story lineage endpoint；
- owned story list；
- metadata PATCH；
- publish/archive；
- branch + derivation policy；
- Original / Variant Canon permission。

## Slice 4 — Studio 前端

- /studio；
- /studio/new；
- /studio/story/:id；
- /studio/derive；
- Original / Variant Story shell；
- Canon tree；
- metadata；
- Preview；
- Publish checklist。

## Slice 5 — Creator application

第一批邀请制验证通过后再实现：

- creator_applications；
- /creator/apply；
- application status；
- admin CLI approve/reject。

不要在 Slice 1 就把审核后台做完。

## Slice 6 — Creator analytics + Creator 测试

邀请 2–5 个外部 Creator：

> 只告诉他们“你可以创建一个自己的故事世界”，观察是否能独立完成创建、开篇、预览和发布。

记录：

- story_draft_created；
- canon_node_created；
- story_publish；
- first reader；
- first community branch。

---

# 31. 第一阶段明确不做

- Universe 表；
- 多 Story 世界管理；
- 团队协作；
- 多 owner；
- 创作者等级；
- 实名认证；
- 签约；
- 收益分成；
- 付费内容；
- 粉丝系统；
- Creator 排行榜；
- 完整 Admin Web 后台；
- community branch 审核队列；
- revision history；
- AI 世界设定；
- AI 角色管理；
- AI 自动生成整部小说。

这些功能都应由真实 Creator 使用数据触发，而不是由蓝图触发。

---

# 32. Definition of Done

第一阶段完成标准：

- [ ] 普通 Member 无法从零创建 Original Story；
- [ ] Active Member 可以从允许衍生的路线创建 Variant Story；
- [ ] Member 创建 Variant 后成为该 Story owner；
- [ ] Variant Story 可以拥有独立 Canon 和 community routes；
- [ ] Story lineage 可以跨多代 Variant 追溯到 Original；
- [ ] Creator grant 可通过 CLI 安全授予 / 撤销；
- [ ] Creator capability 由服务端返回；
- [ ] Creator 可以进入 /studio；
- [ ] Creator 可以创建 draft Story；
- [ ] draft 不进入公共 Library；
- [ ] Creator 可以写官方开篇 / Canon；
- [ ] 其他用户不能修改该 Story 的 Canon；
- [ ] Story 无 root 时不能发布；
- [ ] 发布后进入公开阅读闭环；
- [ ] Story owner 可以 open / close 社区续写；
- [ ] Story owner 可以 open / close Variant 衍生；
- [ ] closed 只阻止新增，不删除历史社区路线；
- [ ] archived Story 不接受新内容；
- [ ] 现有 Story migration 后保持 published；
- [ ] narrative/provenance contract 不变；
- [ ] 第一批 2–5 个外部 Creator 能独立发布一个 Story；
- [ ] 至少一个外部 Creator 的 Story 收到真实 community continuation。

如果最后一条长期没有发生，优先研究 Creator / Reader 玩法，而不是继续增加 Creator 后台功能。

---

# 33. 最终架构

~~~text
                              BranchVerse
                                  │
                  ┌───────────────┴────────────────┐
                  │                                │
               Reader                           Studio
                  │                                │
          Guest / Member                    Story Owner
                  │                                │
       read / choose / branch          maintain owned Story Canon
                  │                                │
                  └──────────────┬─────────────────┘
                                 │
                           Story Graph Layer
                                 │
               ┌─────────────────┴─────────────────┐
               │                                   │
        Original Story                       Variant Story
        Creator-created                   Member/Creator-derived
               │                                   │
               └────────────── Story lineage ──────┘
                                 │
                           Node Graph Layer
                                 │
                   ┌─────────────┴─────────────┐
                   │                           │
                 Canon                     Community
              owner-managed              Member-authored
                   │                           │
                   └──────── provenance ───────┘
                                 │
                             analytics
~~~

权限层：

~~~text
Account
  ├── can_publish_route
  ├── can_derive_story
  └── can_create_original_story

CreatorGrant
  └── permits creation of Original Story only

Story.owner_id
  └── controls that Story, whether Original or Variant

Story derivation provenance
  ├── derivation_kind
  ├── forked_from_story_id
  ├── forked_from_node_id
  ├── origin_story_id
  └── derivation_depth

Story.status
  └── draft / published / archived

Story.branch_policy
  └── open / closed

Story.derivation_policy
  └── open / closed

Node.kind
  └── canon / community / personal
~~~

最终系统不是只有一棵分支树，而是两层图叠加：

~~~text
Story Derivation Graph
        +
Node Narrative Graph
~~~

未来真正出现“一个共享世界观下有多部平级作品”的需求时，再在 Story 上方增加 Universe；下面两层无需推倒。

---

## 最终产品原则

> **普通用户既能扩展故事，也能把一条可能性发展成自己的变体世界；Creator 额外负责点燃全新的原创世界。**

Creator 的价值不是特殊徽章，而是获得“从零创建 Original Story”的资格。任何 Story owner——包括普通 Member 创建的 Variant owner——都可以维护自己世界的 Canon。

BranchVerse 这一阶段要证明的不是“能不能做一个复杂创作者后台”，而是：

> **一个世界能否吸引别人进入、选择、续写；其中某些分支又能否进一步成长成新的世界。**
