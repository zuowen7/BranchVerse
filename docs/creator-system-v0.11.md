# BranchVerse v0.11 Creator / Story World 子系统规划

> Status: **planned**
>
> Parent plan: [文本分支小说平台前后端产品化规划](text-platform-v0.11.md)
>
> Related: [v0.10 账号体系重构](account-flow-v0.10.md)
>
> Goal: 在不重写 Story / Node / provenance 的前提下，引入最小但完整的 Creator 子系统，让经过授权的创作者可以创建新的故事世界、维护官方 Canon、控制社区续写，并在发布前完成预览和检查。
>
> Product language: 当前阶段把一个顶层 **Story** 视为“故事世界 / 宇宙的最小单位”。暂时不新增 Universe 层；只有当一个世界观下确实需要多个相互独立作品时，才向上抽象 Universe。

---

# 0. 结论

BranchVerse 当前实际存在两类完全不同的创作行为：

~~~text
普通用户
→ 在已有 Story 的具体节点“从这里续写”
→ 创建 community route

Creator
→ 创建一个全新的 Story
→ 写官方开篇和 Canon
→ 决定社区是否可以从这个 Story 继续创作
~~~

正式产品不应继续让“是否登录”决定这两种能力。

v0.11 推荐角色模型：

~~~text
Guest
  └─ 阅读公开故事

Member
  ├─ 阅读
  ├─ 点赞
  └─ 从允许社区创作的 Story 中续写

Creator
  ├─ Member 全部能力
  ├─ 创建 Story
  ├─ 写自己 Story 的 Canon
  ├─ 编辑 Story 信息
  ├─ 预览未发布 Story
  ├─ 发布 / 归档自己的 Story
  └─ 控制社区续写开关

Admin
  ├─ Creator 资格授予 / 撤销
  └─ 平台级内容治理
~~~

Creator 第一阶段不是“职业认证”，而是一个内容创建权限。

不要引入实名认证、身份证、创作者等级、签约和收益体系。

---

# 1. 为什么不能继续让所有账号直接创建 Story

当前后端 POST /api/v1/stories 只要求：

~~~text
current_user
+ verified email
+ publish budget
~~~

因此从权限模型看，每一个有效账号都能创建顶层 Story。

公开以后容易出现：

- 空壳 Story；
- 只写标题不写开篇；
- 测试 Story；
- 批量占 slug；
- 垃圾内容污染 Library；
- 创作者和普通二创用户边界消失；
- 后续世界设定、Canon 管理、视觉资产权限无处挂载。

正式规则改为：

> **普通 Member 可以续写已有世界；只有 Creator 可以创建新的世界。**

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

# 3. Creator 资格模型

## 3.1 Creator 作为独立 Grant

不建议把 Creator 永久塞进基础账号 role 字段。

推荐新增：

~~~text
creator_grants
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

v0.10 已规划由服务端返回 capabilities。

Creator 子系统继续复用同一套能力模型。

建议：

### Guest

~~~text
can_like = false
can_publish = false
can_create_story = false
can_write_canon = false
~~~

### Active Member

~~~text
can_like = true
can_publish = true
can_create_story = false
can_write_canon = false
~~~

### Creator

~~~text
can_like = true
can_publish = true
can_create_story = true
can_write_canon = true
~~~

注意：

> can_write_canon 只代表具备 Creator 资格；真正写某个 Story 的 Canon 仍必须满足 story.owner_id == user.id。

服务端永远重新检查权限。

---

# 5. Story 生命周期：创建和发布必须分开

当前 stories 没有 publication status。

这会导致：

~~~text
Creator 刚创建 Story shell
→ visibility = public
→ root_node_id = null
→ Library 可能看到一本空书
~~~

v0.11 应新增：

~~~text
status = draft | published | archived
~~~

推荐 stories 增加字段：

~~~text
status TEXT NOT NULL
branch_policy TEXT NOT NULL
~~~

## 5.1 draft

- 只有 owner 可管理；
- 不进入公共 Library；
- Creator 可改标题、介绍、tags；
- 可以写 Canon；
- 可以预览。

## 5.2 published

- 根据 visibility 决定 public / unlisted；
- 可进入 Reader；
- 社区按 branch_policy 续写；
- 已经形成的 provenance 不因为上线状态改变。

发布必须显式：

~~~http
POST /api/v1/stories/{story_id}/publish
~~~

不能再“创建 Story 时顺便上线”。

## 5.3 archived

- 不进入 Library；
- 不接受新的社区续写；
- 不物理删除历史 node；
- 已有社区 descendants 保留。

---

# 6. Story 发布前置条件

服务端 publish 至少校验：

- owner 仍有 Creator grant；
- Story status = draft；
- title 合法；
- description 达到最低要求；
- root_node_id 存在；
- root node 为 canon；
- root node author_id = owner；
- narrative ancestry 合法；
- visibility 合法。

机器码建议：

~~~text
STORY_NO_ROOT
STORY_ROOT_NOT_CANON
STORY_NOT_OWNER
STORY_ALREADY_PUBLISHED
CREATOR_REQUIRED
~~~

前端映射为人类可读文案。

---

# 7. 社区续写策略

Creator 应该能决定自己的世界是否接受社区续写。

v0.11 只实现两态：

~~~text
branch_policy = open | closed
~~~

## open

Active Member 可以从公开节点创建 community route。

## closed

只有 owner 继续写 Canon。

普通用户仍可阅读，但不再看到“从这里续写”。

关闭后：

> **已有社区路线继续存在，只禁止新的续写。**

## 为什么现在不做 review

未来可以扩展：

~~~text
open
review
closed
~~~

但 review 会引入：

- pending community route；
- Creator 审核队列；
- 通过 / 拒绝；
- pending 内容可见性；
- 通知；
- descendants 处理。

这是另一套状态机，v0.11 暂不做。

---

# 8. 数据库变更

## 8.1 creator_grants

~~~sql
CREATE TABLE creator_grants (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    granted_at TEXT NOT NULL,
    granted_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    revoked_at TEXT,
    note TEXT NOT NULL DEFAULT ''
);
~~~

第一阶段只有 CLI 时：

- granted_by 可为 NULL；
- note 可记录 invite / manual。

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
~~~

如果 v0.11 先邀请制，这张表可以延后。

## 8.3 stories 新字段

~~~sql
ALTER TABLE stories ADD COLUMN status TEXT NOT NULL DEFAULT 'draft';
ALTER TABLE stories ADD COLUMN branch_policy TEXT NOT NULL DEFAULT 'open';
~~~

但是现有在线数据迁移时：

~~~text
已有 stories
→ status = published

新创建 stories
→ status = draft
~~~

迁移不能把当前已有 Story 全部变成草稿。

---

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
  list_creator_stories
  update_story_metadata
  update_story_status
  update_branch_policy
~~~

CreatorRepository 是否独立文件按体量决定，不为了名字强拆。

## Service

新增 CreatorService，负责：

- application 状态规则；
- grant / revoke；
- Creator capability；
- 防止重复 pending application。

StoryService 增加：

- create draft story；
- update story；
- publish story；
- archive story；
- branch policy enforcement。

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
GET   /api/v1/creator/stories
POST  /api/v1/stories
PATCH /api/v1/stories/{story_id}
POST  /api/v1/stories/{story_id}/publish
POST  /api/v1/stories/{story_id}/archive
PATCH /api/v1/stories/{story_id}/branch-policy
~~~

现有：

~~~http
POST /api/v1/stories/{story_id}/nodes
~~~

继续统一用于 Creator 写 canon 和 Member 写 community。

---

# 10. create_story 权限改造

当前：

~~~text
verified user
→ POST /stories
→ create
~~~

改成：

~~~text
active verified user
+ can_create_story
+ active creator_grant
→ create draft Story
~~~

失败：

~~~text
403 CREATOR_REQUIRED
~~~

前端隐藏按钮不是权限控制，后端必须拒绝直接构造的请求。

---

# 11. create_node 权限矩阵

## kind = canon

要求：

~~~text
active account
AND creator grant
AND story.owner_id == actor_id
AND story.status != archived
~~~

draft Story 允许 owner 写 Canon。

## kind = community

要求：

~~~text
active account
AND story.status == published
AND story.branch_policy == open
~~~

不要求 Creator。

closed 时返回：

~~~text
403 COMMUNITY_BRANCHING_CLOSED
~~~

## kind = personal

维持现状，v0.11 不开放服务端 personal route publishing。

---

# 12. 前端信息架构

普通 Reader 主导航保持简单：

~~~text
BranchVerse     发现故事                         登录 / 头像
~~~

## Member 头像菜单

~~~text
我的账号
申请成为创作者
退出
~~~

公开申请未开放时，“申请成为创作者”可以隐藏。

## Creator 头像菜单

~~~text
创作中心
我的账号
退出
~~~

不要把 Studio 功能塞进 Reader 首页。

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
can_create_story = true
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

只对 Creator 开放。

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

第一阶段只展示 Creator 自己的 Story。

不要做复杂 analytics dashboard。

---

# 16. 创建新 Story：两步即可

路由：

~~~text
/studio/new
~~~

## Step 1：创建 Story Shell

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

允许读者从你的故事继续创作吗？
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

第一版只有：

~~~text
允许社区续写
[开 / 关]
~~~

说明：

> 开启后，已验证用户可以从公开剧情节点创建自己的社区路线。关闭不会删除已经存在的社区路线，只停止新的续写。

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

> Creator grant 决定“能否创建新的 Story”；owner_id 决定“能否管理这个 Story”。

如果 Creator 资格被撤销：

- 已发布 Story 不自动删除；
- 不再能创建新 Story；
- 已有 Story 保持可读；
- 暂停新增 Canon；
- 普通 community 能力按 Member 规则保留。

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
canon_node_created
story_publish
branch_policy_changed
~~~

不要记录编辑器每次按键。

第一阶段关注：

- 有多少获批 Creator 真正创建 Story；
- create Story 后有多少写出 root；
- draft → published 转化；
- published Story 是否有人读；
- 是否产生 community branch。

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

## Creator Story list

~~~http
GET /api/v1/creator/stories
~~~

返回自己拥有的 draft / published / archived Story。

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
can_create_story == false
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

- Member 不能创建 Story；
- Creator 可以；
- revoked Creator 不能创建新 Story；
- grant 不影响普通阅读。

## Application

- active verified Member 可申请；
- guest 不可；
- unverified 不可；
- duplicate pending application 拒绝；
- approved 产生 grant；
- rejected 不产生 grant。

## Story lifecycle

- create -> draft；
- draft 不进入 public catalog；
- owner 可读取 draft；
- 其他用户不可读取 draft；
- 无 root 不能 publish；
- 合法 draft 可 publish；
- published public Story 进入 catalog；
- archive 后退出 discovery；
- archive 不删除 nodes。

## Canon permission

- owner Creator 可创建 canon；
- 其他 Creator 不可写别人的 Canon；
- Member 不可创建 canon；
- revoked Creator 不可新增 canon。

## Community policy

- published + open -> Active Member 可创建 community node；
- published + closed -> 拒绝；
- draft -> community 发布拒绝；
- archived -> community 发布拒绝；
- open -> closed 不删除已有 community routes。

## Migration

- fresh database 结构正确；
- upgraded 当前数据库把既有 stories 标为 published；
- node ids / provenance / users 不变；
- migration backup 通过；
- schema parity 测试继续绿色。

---

# 30. 实施 Slice

## Slice 1 — Creator grant capability

- creator_grants；
- Repository lookup；
- capabilities.can_create_story；
- CLI grant/revoke；
- tests。

行为变化：

> POST /stories 开始要求 Creator。

第一批 Creator 用 CLI 邀请。

## Slice 2 — Story lifecycle

- stories.status；
- stories.branch_policy；
- migration；
- existing stories -> published；
- new Story -> draft；
- public catalog 只列 published；
- publish endpoint；
- lifecycle tests。

## Slice 3 — Studio API

- creator story list；
- metadata PATCH；
- publish/archive；
- branch policy；
- Canon permission 收紧。

## Slice 4 — Studio 前端

- /studio；
- /studio/new；
- /studio/story/:id；
- Story shell；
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

- [ ] 普通 Member 无法创建 Story；
- [ ] Creator grant 可通过 CLI 安全授予 / 撤销；
- [ ] Creator capability 由服务端返回；
- [ ] Creator 可以进入 /studio；
- [ ] Creator 可以创建 draft Story；
- [ ] draft 不进入公共 Library；
- [ ] Creator 可以写官方开篇 / Canon；
- [ ] 其他用户不能修改该 Story 的 Canon；
- [ ] Story 无 root 时不能发布；
- [ ] 发布后进入公开阅读闭环；
- [ ] Creator 可以 open / close 社区续写；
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
     Guest / Member                       Creator
             │                                │
   read / choose / continue          create Story / Canon
             │                                │
             └───────────────┬────────────────┘
                             │
                         Story Graph
                             │
          ┌──────────────────┴──────────────────┐
          │                                     │
        Canon                               Community
    owned by Creator                    authored by Members
          │                                     │
          └──────────────────┬──────────────────┘
                             │
                      provenance graph
                             │
                         analytics
~~~

权限层：

~~~text
Account
  ├── account_state / capabilities
  └── CreatorGrant (optional)

CreatorGrant
  └── permits creation of new Story

Story.owner_id
  └── controls that Story

Story.status
  └── draft / published / archived

Story.branch_policy
  └── open / closed

Node.kind
  └── canon / community / personal
~~~

未来真正需要“一个世界包含多部作品”时，在 Story 上方增加 Universe；Story Graph 以下无需推倒。

---

## 最终产品原则

> **普通用户扩展故事；Creator 创建世界。**

Creator 的价值不是特殊徽章，而是获得“创建新的叙事根节点和维护官方 Canon”的责任与能力。

BranchVerse 这一阶段要证明的不是“能不能做一个复杂创作者后台”，而是：

> **一个 Creator 创建的世界，是否真的会吸引其他人进入、选择，并留下自己的分支。**
