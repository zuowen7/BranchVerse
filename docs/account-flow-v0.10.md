# BranchVerse v0.10 账号体系重构规划

> Status: planned（§18 的 Slice 1／2／4／5／6 已实现，见下方进度；Slice 3／7 未开始）
>
> 实现进度（对照 §18）：
>
> - ✅ **Slice 1 — account state / capabilities**：`server/app/services/capabilities.py` 是唯一策略来源，发布端点与 `can_publish_route` 调用同一断言；`server/tests/test_capabilities.py`。
> - ✅ **Slice 2 — 登录 identifier**：`server/tests/test_login_identifier.py`。`handle` 字段保留为过渡别名，删除动作记在 Slice 7。
> - ✅ **Slice 4 — 注册两阶段 UI**：`AuthView` 取代 `authMode`；注册后停在「检查你的邮箱」，pendingAction 按 capability 消费（`useCommunity.tryResumePendingAction`）。
>   - 附带改动：访客现在可以先写草稿，发布时才要求账号。不放开这一条，§2.2 与 §22 的验收路径走不通（服务端仍然拒绝未登录发布）。
> - ✅ **Slice 5 — 跨标签同步与持久化**：`src/authSignals.ts`（BroadcastChannel＋storage event＋focus）、`src/draftStorage.ts`、`src/pendingActionStorage.ts`，两者都用 sessionStorage；恢复恰好一次由「同步消费 pendingAction」保证。
> - ⬜ **Slice 3 — 抽出 useAuth**：尚未拆，auth 行为仍在 `useCommunity` 内。
> - ✅ **Slice 6 — 忘记密码 / 重置**：`POST /api/v1/auth/request-password-reset`（始终 202、独立限流 action key）、`POST /api/v1/auth/reset-password`（purpose=reset、单次、TTL 默认 30min、成功后撤销该用户全部 session、不自动建 session），复用 `email_tokens` 无新增表；前端 `AuthView` 增加 `forgot-password` / `reset-password`，识别 `/reset-password?token=...` 与旧 `?reset=...` 两种形态。测试：`server/tests/test_password_reset.py`。
> - ⬜ **Slice 7 — 清理、文档、Railway 回归**：未开始。
>
> Scope: 账号注册、邮箱验证、登录、找回密码、跨标签页状态同步、待执行动作恢复。
>
> Out of scope: 故事图模型、路线血缘、ranking、publication outbox 的可靠性语义、AI 创作、推荐系统、PostgreSQL。

> Architecture note (2026-09-18): capability names in this document follow the audited Creator/Variant model. Creator status only grants creation of new Original Stories; Variant ownership and Canon management are resource-level permissions. See [architecture audit](architecture-audit-2026-09-18.md).

---

## 0. 结论

当前账号系统已经具备安全性和基本可用性，但用户流程仍保留明显的“原型拼接”痕迹：

- 注册成功后立即创建 session，界面显示“已登录”；
- 但未验证邮箱的账号又不能发布路线；
- 用户从发布动作进入注册，注册后前端会自动重试原发布；
- 服务端再以“邮箱未验证”拒绝；
- 邮箱确认通常在新标签页完成，而原标签页不知道验证已经成功；
- pendingAction 在注册/登录后被过早消费，导致“验证完成后继续原任务”无法自然成立；
- 登录凭证仍以 handle 为核心，邮箱只是附加验证字段，后续“忘记密码”与邮箱登录会越来越别扭。

这不是邮件发送问题，而是账号状态机和交互模型需要重构。

v0.10 的目标不是重新发明认证，而是把 BranchVerse 的账号体验改成一个用户无需理解内部状态就能完成的普通网站流程：

~~~text
阅读 / 创作
    ↓
需要身份
    ↓
登录 ───────────────────────────────→ active
    │
    └─ 没有账号
          ↓
        注册
          ↓
  verification-pending
          ↓
      邮箱确认
          ↓
        active
          ↓
恢复用户刚才被打断的操作
~~~

核心原则：

1. 注册完成不等于账号激活。
2. 邮箱验证是注册流程的一部分，而不是注册后的附加提醒。
3. 用户被认证流程打断前在做什么，验证完成后就回到那里。
4. 账号状态必须显式建模，不能继续依赖多个布尔值组合推断。
5. 邮箱成为长期账号恢复渠道；handle 继续作为公开社区身份。
6. 保留现有账号和现有 session 的向后兼容，不重置用户数据。
7. 不修改故事、路线和 publication outbox 的既有语义。

---

# 1. 当前流程与问题

## 1.1 当前注册链

当前实现大致为：

~~~text
用户点击“发布路线”
    ↓
未登录
    ↓
pendingAction = publish
    ↓
打开登录/注册弹窗
    ↓
用户切到注册
    ↓
填写 handle + email + password
    ↓
POST /auth/register
    ↓
服务端创建 user + account + session
    ↓
设置 branchverse_session cookie
    ↓
发送验证邮件
    ↓
前端 user != null
    ↓
afterSignIn()
    ↓
消费 pendingAction
    ↓
自动调用 publishBranch()
    ↓
服务端发现 email_verified_at IS NULL
    ↓
拒绝发布
~~~

技术上每个局部都有理由，但整体体验不合理。

用户看到的是：

~~~text
“注册并登录成功”
        ↓
“你不能发布”
        ↓
“请验证邮箱”
~~~

这与绝大多数网站用户预期不一致。

## 1.2 当前状态不是两态，而前端仍按两态思考

现在前端主要依赖：

- user 是否存在；
- user.emailVerified；
- authOpen；
- authMode；
- verifyNotice；
- pendingAction；
- composerOpen。

这些值组合后已经出现多个难以解释的状态。例如：

~~~text
user != null
emailVerified = false
authOpen = false
composerOpen = true
pendingAction = null
~~~

含义是：“用户已经登录，编辑器仍开着，但原发布动作已经被消费，而账号实际上还没有发布资格。”

继续增加 password reset、change email、重新验证以后，组合状态会进一步爆炸。

## 1.3 邮件链接天然跨标签页

邮箱客户端通常会：

- 在新浏览器标签页打开验证链接；
- 或者在系统浏览器中打开；
- 甚至在另一台设备打开。

当前验证接口允许无 session 验证，这是正确的。

问题在于原标签页：

- 不知道验证成功；
- 不刷新 /auth/me；
- 不知道是否应该恢复 composer；
- 不知道是否要继续 pending publication。

于是用户很容易遇到：

> 邮件里已经显示“验证成功”，回原页面却仍然提示“请验证邮箱”。

## 1.4 handle 既是公开身份又是唯一登录凭证

当前模型：

~~~text
handle   -> 登录标识 + @公开身份
email    -> 验证地址
password -> 凭证
~~~

短期可用，但长期问题明显：

- 用户更习惯邮箱登录；
- 忘记密码天然依赖邮箱；
- 用户可能记得邮箱，不记得 handle；
- 账号恢复流程不得不绕回 handle；
- 邮箱已经是唯一且已验证的账号属性，却不能用于登录。

v0.10 不需要删掉 handle 登录，而应升级为：

~~~text
identifier = email OR handle
password   = password
~~~

这样兼容现有用户，也建立未来一致性。

---

# 2. v0.10 产品目标

## 2.1 正常登录

~~~text
输入 邮箱或用户名 + 密码
→ 登录成功
→ 回到之前页面
~~~

如果登录是因为用户刚才点了“点赞”“创作”“发布”，登录后恢复原动作。

## 2.2 从发布流程注册

~~~text
写完路线
→ 点击发布
→ 未登录
→ 打开账号弹窗
→ 选择注册
→ 填邮箱、用户名、密码
→ 注册成功
→ 显示“检查邮箱”
→ 原草稿保持不动
→ 点击邮件确认链接
→ 账号变 active
→ 原页面收到状态变化
→ 自动恢复发布
→ 路线发布成功
~~~

用户不应该第二次点击“发布”。

## 2.3 注册后暂时不验证

~~~text
注册
→ verification-pending
→ 可以继续公开阅读
→ 可以退出页面
→ 再次回来 / 再次登录
→ 仍然看到“请确认邮箱”
→ 可以重新发送确认邮件
~~~

建议：允许未验证账号点赞，禁止创建故事和发布路线。

理由：

- 点赞是低风险、低成本互动；
- 创作和发布会产生持久 UGC，应要求已验证账号；
- 这延续“play first, create second”的产品原则。

## 2.4 验证链接在另一标签页打开

~~~text
Tab A: 等待邮箱验证
Tab B: 打开验证链接
Tab B: 验证成功
Tab B: 广播 email-verified
Tab A: 收到通知
Tab A: GET /auth/me
Tab A: accountState -> active
Tab A: 恢复 pending action
~~~

优先使用 BroadcastChannel，localStorage storage event 作为 fallback。

## 2.5 验证链接在另一设备打开

无法跨设备直接恢复原页面，这是正常限制。

设备 B：

~~~text
验证成功
→ 显示“邮箱已确认，可以返回 BranchVerse 登录”
~~~

设备 A：

~~~text
用户回到原页面
→ window focus 时刷新 /auth/me
→ 发现 active
→ 恢复 pending action
~~~

因此除跨标签页消息外，还需要：

- window focus 时 refresh auth；
- verification-pending 页面提供“我已完成验证”按钮；
- 不做高频永久轮询。

## 2.6 忘记密码

~~~text
登录页
→ 忘记密码
→ 输入邮箱
→ 始终返回“如果账号存在，我们已发送邮件”
→ 邮件点击 reset token
→ 输入新密码
→ token 单次使用
→ 原 session 全部失效
→ 新密码登录
~~~

现有 email_tokens.purpose 已为 reset 预留，因此无需新建第二套 token 表。

---

# 3. 明确账号状态机

前端新增单一账号状态：

~~~ts
type AccountState =
  | 'guest'
  | 'verification-pending'
  | 'active'
~~~

规则：

~~~text
user == null
    => guest

user != null && email exists && emailVerified == false
    => verification-pending

user != null && 已满足服务端激活条件
    => active
~~~

不要让前端自己猜 deployment 是否要求验证。

推荐 /auth/me 和注册/登录接口直接返回：

~~~json
{
  "id": "...",
  "handle": "...",
  "email": "...",
  "email_verified": false,
  "account_state": "verification-pending",
  "capabilities": {
    "can_like": true,
    "can_publish_route": false,
    "can_derive_story": false,
    "can_create_original_story": false
  }
}
~~~

推荐最终选择：服务端直接返回 capabilities。

原因：

- 哪些行为受验证限制是服务端策略；
- 以后 roles、moderation、ban 加入后，单个 emailVerified 已不能表达权限；
- 前端只负责展示服务端能力，不重复业务规则。

---

# 4. 目标账号模型

数据库继续保留：

- users.handle；
- users.email；
- users.email_verified_at；
- accounts.password_hash；
- sessions；
- email_tokens。

不需要为了 v0.10 大规模改 schema。

## 4.1 登录 identifier

新的请求：

~~~json
POST /api/v1/auth/login

{
  "identifier": "someone@example.com",
  "password": "..."
}
~~~

identifier 可以是 handle 或 email。

服务端不要依靠“字符串里是否有 @”作为唯一判断。

推荐：

1. 先按规范化 email 查；
2. 若未找到，再按 handle 查；
3. 不论哪种失败，统一执行 dummy Argon2；
4. 统一返回 401 invalid identifier or password。

## 4.2 handle 的职责

handle 保持：

- 公开 @handle；
- 社区显示身份；
- 可作为登录 identifier。

但产品文案上不再称为“登录用户名”。

注册页：

> 用户名：这是别人看到的 @名称，也可以用来登录。

登录页：

> 邮箱或用户名

---

# 5. 注册流程重构

## 5.1 注册 API 语义

当前 POST /auth/register 会：

- 创建账号；
- 创建 session；
- 发验证邮件；
- 返回 user。

这可以保留，但前端不能把它解释成“active 登录完成”。

推荐 response 增加 account_state 和 capabilities。

session 保留。

为什么不取消 provisional session：

- 可以让用户直接看到自己的账号；
- resend 不必重新识别账号；
- 验证成功后原标签页只需刷新 /auth/me；
- pending action 可以自然等待；
- 不需要创建第二套“注册临时 token”机制。

因此：

> session 可以在注册时创建，但 UI 不应把“session 存在”等同于“注册流程结束”。

## 5.2 注册前端分两阶段

### 阶段 1：填写账号

~~~text
邮箱
用户名
密码

[创建账号]
~~~

GeeTest/Honeypot 继续工作。

成功后不关闭弹窗，而是切换：

~~~text
authView = 'verify-email'
~~~

### 阶段 2：等待确认

~~~text
检查你的邮箱

确认链接已发送到：
leo@example.com

点击邮件里的链接完成注册。
验证完成后，我们会继续发布你刚才写的路线。

[重新发送]
[我已完成验证]
[返回登录]
~~~

这里：

- composer 保持；
- draft 保持；
- pendingAction 保持；
- publication key 还不要生成，直到真正开始 publish；
- auth modal 不自动关闭。

---

# 6. Pending Action 重构

当前 PendingAction 概念本身正确，问题是消费时机。

新规则：

> Pending action 只能在账号拥有执行该动作的 capability 时消费。

伪代码：

~~~ts
async function tryResumePendingAction() {
  const action = pendingAction.value
  if (!action || !user.value) return

  if (action.type === 'like' && capabilities.canLike) {
    pendingAction.value = null
    await performLike(action)
    return
  }

  if (action.type === 'compose' && capabilities.canPublish) {
    pendingAction.value = null
    openComposer(action)
    return
  }

  if (action.type === 'publish' && capabilities.canPublish) {
    pendingAction.value = null
    await publishBranch()
  }
}
~~~

禁止：

~~~text
登录/注册成功
→ 无条件 pendingAction = null
~~~

正确：

~~~text
账号状态变化
→ 检查 capability
→ 能执行才消费
→ 不能执行继续保留
~~~

---

# 7. Draft 与 Pending Action 持久化

## 7.1 Composer draft

为避免验证跳转或刷新丢稿，建议把 draft 持久化到 sessionStorage 或 localStorage：

~~~text
branchverse:composer:draft:v1
~~~

至少保存：

- storyId；
- parent node id；
- title；
- choiceLabel；
- body；
- ending；
- updatedAt。

## 7.2 pending action

推荐存 sessionStorage：

~~~text
branchverse:pending-action:v1
~~~

原因：

- pending action 是当前浏览器上下文的意图；
- 不适合无限期跨浏览器保存；
- sessionStorage 能跨刷新，但窗口关闭即结束。

## 7.3 publication outbox 不改

不要把“尚未有资格发布的 draft”塞进 outbox。

边界：

~~~text
draft
  = 用户尚未成功发起服务器 publication

outbox
  = 用户已经有发布资格，并已发起 publication，但网络/服务暂时失败
~~~

这条边界必须保留。

---

# 8. 邮箱验证与跨标签页同步

## 8.1 验证链接

继续保留：

~~~text
/?mode=community&verify=<token>
~~~

不必改成单独路由。

> **这条只在 v0.10 范围内成立**，理由是 v0.10 不引入 Vue Router（账号操作全部走 modal，见 §10 的
> `AuthView`）。它已被 `text-platform-v0.11.md` §3.1 取代——v0.11 引入 Router 后改用
> `/verify-email?token=...`。不要把它当永久契约来设计。
>
> 因此 v0.11 上线时必须处理**过渡窗口**：部署前发出的验证邮件仍带旧形态链接，窗口长度等于配置的
> token TTL（`BRANCHVERSE_VERIFY_TOKEN_TTL_MINUTES`，默认 24h），旧 query 形态在窗口内需继续可用
> （接受并转跳到新路由即可）。

## 8.2 验证成功后的行为

验证页：

1. POST /auth/verify；
2. 显示明确成功状态；
3. BroadcastChannel 广播 email-verified；
4. localStorage 写一次 auth event 作为 fallback；
5. 如果当前 tab 本身就是原 session，则 refresh /auth/me；
6. accountState 变 active 后调用 tryResumePendingAction。

## 8.3 原标签页监听

~~~text
BroadcastChannel message
OR storage event
OR window focus
    ↓
GET /auth/me
    ↓
capabilities 更新
    ↓
tryResumePendingAction()
~~~

window focus 必须存在，因为邮件客户端打开链接的方式不可控。

## 8.4 不要高频轮询

v0.10 首版只做：

- BroadcastChannel；
- storage event；
- focus refresh；
- “我已完成验证”按钮。

足够可靠。

---

# 9. 找回密码

## 9.1 请求 reset

~~~http
POST /api/v1/auth/request-password-reset

{
  "email": "..."
}
~~~

无论账号是否存在均返回 202 Accepted。

与 verification resend 共用限流基础设施，但使用独立 action key：

~~~text
password-reset:<client-ip>
~~~

## 9.2 提交新密码

~~~http
POST /api/v1/auth/reset-password

{
  "token": "...",
  "password": "new password"
}
~~~

服务端：

- token purpose 必须为 reset；
- token 未过期；
- token 未使用；
- token 对应当前 email；
- 更新 Argon2 hash；
- consume token；
- 删除该用户全部旧 sessions。

推荐 reset 成功后不要自动创建 session，让用户回登录页重新登录。

## 9.3 token 表复用

现有 email_tokens 直接增加 purpose=reset 的使用，不新增 password_reset_tokens 表。

verify/reset 必须 purpose 隔离：

- verify endpoint 只接受 purpose=verify；
- reset endpoint 只接受 purpose=reset。

---

# 10. 前端 UI 结构重构

当前 auth modal 同时承担 login/register。

建议保留一个 modal，但内部改成显式 view：

~~~ts
type AuthView =
  | 'login'
  | 'register'
  | 'verify-email'
  | 'forgot-password'
  | 'reset-password'
~~~

不要继续只靠 authMode: login | register。

## 10.1 Login

~~~text
登录 BranchVerse

邮箱或用户名
[                    ]

密码
[                    ]

[登录]

忘记密码？
没有账号？创建一个
~~~

## 10.2 Register

~~~text
创建账号

邮箱
用户名
密码

[创建账号]

已有账号？登录
~~~

## 10.3 Verify Email

~~~text
检查你的邮箱

我们已向 leo@example.com 发送确认链接。

确认后会继续你刚才的操作。

[重新发送]
[我已完成验证]

返回登录
~~~

如果 pending action 是 publish，文案明确写：

> 确认后会继续发布你刚才写的路线。

## 10.4 Forgot Password

~~~text
找回密码

输入注册邮箱
[                    ]

[发送重置链接]
~~~

提交后无论是否存在：

> 如果这个邮箱注册过 BranchVerse，我们会向它发送一封重置邮件。

## 10.5 Reset Password

由 query 参数 reset=<token> 进入：

> 与 §8.1 同理，这是 v0.10 无 Router 前提下的形态，v0.11 §3.1 改为 `/reset-password?token=...`。
> reset token TTL 只有 30 分钟，过渡窗口远小于验证链接，但 v0.11 仍需明确承接旧 query 形态。

~~~text
设置新密码

新密码
确认新密码

[更新密码]
~~~

成功：

~~~text
密码已更新。
[去登录]
~~~

---

# 11. 服务端 capability 模型

建议新增统一函数：

~~~python
def capabilities_for(user, settings) -> dict:
    ...
~~~

至少返回：

~~~json
{
  "can_like": true,
  "can_publish_route": true,
  "can_derive_story": true,
  "can_create_original_story": false
}
~~~

建议规则：

### guest

~~~text
can_like = false
can_publish_route = false
can_derive_story = false
can_create_original_story = false
~~~

### verification-pending

~~~text
can_like = true
can_publish_route = false
can_derive_story = false
can_create_original_story = false
~~~

### active Member

~~~text
can_like = true
can_publish_route = true
can_derive_story = true
can_create_original_story = false
~~~

### active Creator

~~~text
can_like = true
can_publish_route = true
can_derive_story = true
can_create_original_story = true
~~~

CreatorGrant 只影响最后一项。Canon 管理仍是资源级 ownership/policy 判断。

未来 moderation/suspension 可继续收紧 capabilities，而无需让前端自行推断。

---

# 12. API 变更清单

## 保留

- POST /api/v1/auth/register
- POST /api/v1/auth/logout
- GET /api/v1/auth/me
- POST /api/v1/auth/request-verify-token
- POST /api/v1/auth/verify

## 修改

### login

旧：

~~~json
{
  "handle": "...",
  "password": "..."
}
~~~

新：

~~~json
{
  "identifier": "...",
  "password": "..."
}
~~~

过渡期可暂时同时接受 handle，但不建议长期双字段。

## 新增

- POST /api/v1/auth/request-password-reset
- POST /api/v1/auth/reset-password

## UserOut 新增

推荐：

~~~json
{
  "account_state": "active",
  "capabilities": {
    "can_like": true,
    "can_publish_route": true,
    "can_derive_story": true,
    "can_create_original_story": false
  }
}
~~~

前端不得自行用 emailVerified 推断 publish permission。

---

# 13. 数据库与兼容

## 13.1 优先保持零迁移

如果现有结构已经包含：

- email；
- email_verified_at；
- email_tokens.purpose；

则 v0.10 第一目标是不新增数据库字段。

只需要 repository 增加 email/identifier 查询和 session revoke。

## 13.2 legacy 账号

历史账号可能 email IS NULL。

生产环境推荐：

- 可以继续登录；
- 可以继续阅读；
- 可以继续点赞；
- 第一次尝试发布时要求补邮箱；
- 补邮箱后进入 verification-pending；
- 验证后 active。

如果当前线上尚无真实 legacy 用户，可把 set-email 作为 compatibility follow-up，不必阻塞首版。

禁止给 legacy 用户伪造邮箱。

---

# 14. 安全约束

现有能力全部保留：

- Argon2；
- dummy hash timing equalisation；
- HttpOnly session；
- Secure cookie；
- SameSite；
- auth rate limit；
- email resend rate limit；
- GeeTest/provider seam；
- honeypot；
- unsafe config startup refusal；
- token at-rest hashing。

新增约束：

## 14.1 登录枚举防护

邮箱/handle 两种 identifier：

- 错误均返回同一 401；
- 不暴露“邮箱不存在”；
- miss 仍执行 dummy Argon2。

## 14.2 password reset 枚举防护

request reset 始终 202。

## 14.3 reset 后撤销 session

密码重置成功后删除该用户所有旧 session。

## 14.4 token 生命周期

建议：

- verify：24h；
- reset：30 分钟。

## 14.5 token 单次使用

verify/reset 均必须原子 consume。

并发两次只能一个成功。

---

# 15. 前端代码结构建议

不要继续把所有 auth 行为堆进 useCommunity.ts。

建议新增：

~~~text
src/composables/
  useAuth.ts
  useAuthSync.ts
  useCommunity.ts
~~~

职责：

## useAuth

负责：

- user；
- accountState；
- capabilities；
- authView；
- login；
- register；
- verify；
- resend；
- forgot/reset；
- refreshMe；
- logout。

## useCommunity

负责：

- story；
- reader；
- composer；
- likes；
- pendingAction；
- publication。

它只问：

~~~ts
auth.can('publish')
~~~

而不是自己解释邮箱状态。

---

# 16. 后端结构建议

现有：

~~~text
services/auth.py
services/verification.py
routers/auth.py
~~~

继续沿用。

新增 password reset 可以：

- 复用 VerificationService 的 token 基础设施；
- AuthService 增加 identifier login 和 password update；
- router 新增 reset endpoints；
- Repository 增加 lookup 和 revoke sessions。

不建议为了抽象而大范围重命名。

---

# 17. 测试计划

## 17.1 后端

必须新增：

### registration state

- register with required email -> user exists；
- session exists；
- account_state = verification-pending；
- can_publish_route = false；
- can_like = true。

### verification

- valid token -> active；
- token single-use；
- expired token；
- wrong purpose；
- token for old email；
- resend does not enumerate。

### login identifier

- login by handle；
- login by email；
- wrong email/password identical response；
- unknown handle runs dummy hash；
- unknown email runs dummy hash；
- email case normalisation。

### password reset

- request always 202；
- valid reset changes password；
- old password fails；
- new password works；
- reset token single-use；
- expired reset token；
- verify token cannot reset；
- reset token cannot verify；
- all old sessions revoked。

### capability enforcement

- verification-pending cannot publish；
- verification-pending cannot create story；
- active can；
- like policy matches chosen rule。

## 17.2 前端

必须覆盖：

### 注册状态转换

~~~text
register
→ authView=verify-email
→ pendingAction still exists
→ composer draft still exists
~~~

### 验证后恢复

~~~text
email-verified event
→ refreshMe
→ capability becomes canPublish
→ pending publish executes once
~~~

### 不重复发布

~~~text
BroadcastChannel + focus 同时触发
→ publish 仍只执行一次
~~~

需要 resume mutex 或原子消费 action。

### 页面刷新

~~~text
verification-pending
→ refresh
→ draft restored
→ pending action restored
~~~

### cancel

推荐：

> 关闭 auth 弹窗 = 放弃自动恢复本次动作，但保留 draft。

## 17.3 手工 E2E

Case 1：

~~~text
访客写路线
→ 发布
→ 注册
→ 邮件验证（新 tab）
→ 原 tab 自动继续发布
~~~

Case 2：

~~~text
注册
→ 关闭页面
→ 邮件验证
→ 再回来登录
→ 正常 active
~~~

Case 3：

~~~text
忘记密码
→ 邮件
→ 改密码
→ 所有旧 session 失效
~~~

Case 4：

QQ 邮箱、163、Gmail 至少各跑一次：

- 收信；
- 垃圾箱情况；
- link 打开；
- mobile browser。

---

# 18. 实施顺序

不要一次大爆炸提交。建议拆成 7 个 slice。

## Slice 1 — account state / capabilities

服务端：

- UserOut 增加 account_state；
- capabilities；
- 单元测试。

前端仍按旧 UI，但读取新字段。

目标：先建立新模型，不改用户行为。

## Slice 2 — 登录 identifier

- LoginIn: identifier；
- repo email lookup；
- handle/email login；
- timing tests；
- 前端文案改成“邮箱或用户名”。

目标：独立可发布。

## Slice 3 — auth composable 拆分

从 useCommunity.ts 提取 useAuth。

保持行为不变。

目标：先降低后续改造风险。

## Slice 4 — 注册两阶段 UI

~~~text
register
→ verification-pending
→ verify-email view
~~~

关键变化：

- 注册后不自动消费 publish action；
- auth modal 不关闭；
- pendingAction 保留。

## Slice 5 — 跨标签页同步与 draft 恢复

- BroadcastChannel；
- storage fallback；
- window focus refresh；
- sessionStorage pending action；
- draft persistence；
- exactly-once resume test。

这一步完成后，“注册 → 邮件 → 回原任务”闭环正式成立。

## Slice 6 — password reset

已实现。复用 `email_tokens`，没有新增表，也没有破坏性 migration。

- request endpoint：`POST /api/v1/auth/request-password-reset`，无论地址是否存在都返回 202，只对存在的地址发信；限流 action key 独立于 verification resend。
- reset endpoint：`POST /api/v1/auth/reset-password`，校验 purpose=reset、未使用、未过期、对应当前 email，更新 Argon2 hash、原子 consume token、删除该用户全部 session，且不自动创建 session。
- email template：`mailer.send_password_reset`，链接为 `/?mode=community&reset-password=<token>`（v0.10 形态）；`/reset-password?token=...` 与旧 `?reset=...` 由前端 `routerPaths.tokenFrom` 一并承接。
- frontend forgot/reset views：`AuthView` 的 `forgot-password` / `reset-password` 两个分支，登录页有「忘记密码？」入口。
- revoke sessions：`AccountRepository.revoke_sessions`。
- TTL：`BRANCHVERSE_RESET_TOKEN_TTL_MINUTES`，默认 30 分钟。
- 测试：`server/tests/test_password_reset.py`（枚举防护、单次使用、过期、换邮箱失效、撤销全部 session、purpose 隔离、邮件故障不影响账号）。

## Slice 7 — 清理旧逻辑 / 文档 / Railway 回归

清理：

- afterSignIn 旧的无条件 pendingAction 消费；
- 旧 authMode 逻辑；
- 重复 emailVerified 推断；
- `LoginIn` 上 `handle` → `identifier` 的过渡别名（§12「修改」的兼容期到此结束）。

更新：

- README；
- deploy checklist；
- email proposal 标记 superseded；
- architecture doc；
- API docs tests。

Railway 手工回归：

- register；
- mail；
- verify；
- resume publish；
- reset password；
- redeploy data still present。

---

# 19. 明确不做的东西

为了避免 scope creep，v0.10 不顺手加入：

- OAuth；
- Google/微信登录；
- 手机号；
- MFA；
- 用户主页；
- follow；
- roles/admin UI；
- moderation UI；
- PostgreSQL；
- Redis；
- magic link login；
- passkey；
- account merge；
- 完整 change-email；
- AI。

这些都不是解决当前注册流程问题所需。

---

# 20. 回滚策略

## 数据

v0.10 尽量不增加 schema，因此回滚风险较低。

password reset 复用现有 token 表，也不需要破坏性 migration。

## API

login 从 handle 改 identifier 是唯一明显 contract change。

为平滑部署，可以短暂兼容旧 handle 字段，但服务端内部统一成 identifier。

兼容期结束后删除旧字段。

## 前端

如果新 auth UI 出问题：

- story browsing 不受影响；
- backend register/login endpoints 仍在；
- 可以单独回滚前端版本。

因此重构提交要避免同时改 narrative/domain 层。

---

# 21. Definition of Done

v0.10 只有在下面全部成立时才算完成：

- [ ] 用户可以使用邮箱或 handle 登录；
- [ ] 注册后进入明确的“等待邮箱确认”阶段，而不是假装流程已完成；
- [ ] 未验证账号不会触发一次必然失败的自动发布；
- [ ] pending publish 在邮箱验证前不会被消费；
- [ ] 验证在新标签页完成后，原标签页能自动刷新账号状态；
- [ ] 验证后原发布动作最多执行一次；
- [ ] composer draft 能跨验证/刷新保留；
- [ ] 提供“我已完成验证”的手动恢复按钮；
- [x] 支持 request password reset；
- [x] reset token 短期、单次、purpose 隔离；
- [x] reset 后旧 session 全部失效；
- [ ] 所有账号相关错误不新增枚举泄露；
- [ ] 现有 Argon2 / rate limit / bot check / honeypot / secure cookie 不退化；
- [ ] CI 全绿；
- [ ] Railway 上完成真实邮箱 E2E；
- [ ] Railway redeploy 后数据仍然存在。

---

# 22. 最重要的验收路径

最终用一个从未看过 BranchVerse 的测试用户验证：

~~~text
打开 Railway 网站
    ↓
进入一个故事
    ↓
读到某个节点
    ↓
写一个自己的分支
    ↓
点击发布
    ↓
创建账号
    ↓
去邮箱确认
    ↓
返回原页面
    ↓
路线自动发布成功
~~~

测试用户不应该需要知道：

- session；
- provisional account；
- email_verified_at；
- pendingAction；
- outbox；
- capability；
- verification token。

如果他只感受到：

> “网站让我验证邮箱，验证完就继续了。”

那么这次重构才算成功。

---

# 23. 给 Agent 的实现约束

1. 先测试后改语义。
2. 每个 slice 独立提交，避免一条提交同时动 auth、story、deployment。
3. 不修改 narrative contract fixture。
4. 不修改 publication idempotency 语义。
5. 不把未验证 draft 提前写入 outbox。
6. 不用多个新增 boolean 代替 account state。
7. 不在前端复制服务端 capability 规则。
8. 验证成功的跨标签页恢复必须 exactly-once。
9. 所有新增 token 必须 hash at rest、single-use、expiry、purpose-bound。
10. 文档与实现不一致时，以测试过的实现为准，并同步更新文档。

---

## 最终边界

v0.10 不是“做一个更复杂的用户系统”。

它只解决一个问题：

> 用户被账号流程打断以后，BranchVerse 能不能把他平滑地带回来，并继续他原本想做的事。

如果这条成立，邮箱验证就从一个阻塞用户的安全门，变成一个用户几乎感知不到的正常网站流程。
