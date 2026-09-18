# 工程规范（BranchVerse）

这份文档存在的唯一理由：**让质量由机制保证，而不是由某个人的记性保证。**

仓库里已经有很多好东西——限流优先于密码运算、在线备份的原子迁移、从不外泄 `id="app"` 之外的隐私字段。这些写下来是为了让下一个改动的人不必重新发明它们，也让 code review 有一条共同的尺子，而不是各凭感觉。

---

## 1. 质量门禁

### 本地三件事（提交前必跑）

```bash
npm run lint            # ESLint：正确性规则（未使用变量、Vue 模板错误、危险写法）
npm run test:coverage   # Vitest + 覆盖率阈值
npm run build           # vue-tsc 类型检查 + 生产构建

cd server
ruff check app tests    # Python 静态分析
PYTHONPATH=. pytest -q  # 后端测试
```

一次跑完用 `npm run precheck`（见下节）。

> Prettier 只负责格式，不进 CI 强制。原因：`npm ci` 之前的历史代码未按 Prettier 风格统一，一次性全量 `--check` 会让整个仓库变红、淹没真正的问题。**策略是渐进采纳**——`lint-staged` 在提交时格式化你碰到的文件，格式随改动自然收敛，几个月后即可换成 CI 强制。

### 提交前的自动拦截

钩子**已在本机安装**，但**每个开发者各自装一次**——它改写的是你自己 checkout 里的 `.git/hooks`，不该由仓库的 `npm ci` 替你决定：

```bash
npm install            # 装好依赖（含 lint-staged）
npx simple-git-hooks   # 把钩子写进本机 .git/hooks
```

启用后 `git commit` 会自动跑：

- `.ts` / `.vue` → `eslint --fix`
- `server/**/*.py` → `ruff check --fix`

**就这两条。钩子只纠错，不重排。**

> 原始配置里还有 `prettier --write` 和 `ruff format`，**已移除**，理由是实测的：`ruff format` 会重写 `app` 与 `tests` 共 **1688 行**，`prettier` 想动 **64 个文件**。两者重排的都是这个仓库**故意选定的风格**——SQL 层的宽行、折行的错误信息、从上往下读的 promise 链。开启它们意味着**下一个碰这些文件的人，会在一次无关提交里附带上整个文件的格式重写**。那就是被挡在 CI 外面的"一次性大重排"，只是换了个入口从提交钩子进来。
>
> 想要格式化时显式跑 `npm run format`。**格式是个决定，不该是提交时的副作用。**

**钩子跑的是"改得动"的规则**（未使用绑定、坏 import、死变量），不是全套检查——测试和覆盖率在 CI，它们太慢不适合放在提交路径上。

> **`package.json` 里没有 `prepare` 钩子**，所以 `npm ci` 不会自动装它。原始文档写作"由 `prepare` 钩子自动完成"是不成立的；那种写法还会让每次 CI 安装都去改 runner 的 `.git/hooks`，属于副作用。

**绕过钩子（`git commit --no-verify`）只允许在一种场景下发生：你正在把一次性探险推给 CI 之前。CI 不会因为你心软而放行。**

需要临时跳过时，`SKIP_SIMPLE_GIT_HOOKS=1 git commit ...` 比 `--no-verify` 更明确——它跳过的是这一个钩子，而不是所有钩子。

### CI 的五个 job，各自代表一种"不许做的事"

| Job | 失败意味着 |
| --- | --- |
| `web` | lint 有未修的问题 / 测试没过 / **覆盖率跌破阈值** / 类型检查或构建失败 |
| `api` | `ruff` 判定有 bug 模式 / 后端断言失败 |
| `audit` | **依赖存在 high 及以上漏洞**（npm + pip 双通道） |
| `lock` | `requirements.txt` 与 `requirements.in` 不一致（锁必须是 resolver 的输出） |
| `image` | 容器起不来 / 健康检查失败 / 前端壳没被正确挂载 |

`audit` 和 `lock` 是最容易被当成"噪音"删掉的两个 job。它们恰恰是最不能删的：**依赖漏洞和锁漂移都不会在本地复现，只在别人的机器上爆炸。**

---

## 2. 提交规范

### Commit message

用精简版 Conventional Commits，`scope` 取下面数之一：

```
feat(stories): 支持从任意节点创建社区路线
fix(auth): 未查到的账号不再快速返回（消除时序侧信道）
test(outbox): 补重试被标记为 blocked 的用例
docs(security): 说明 events 端点的匿名写需要限流
chore(ci): 给 api job 加 ruff 门禁
```

scope：`auth` `stories` `interactions` `outbox` `domain` `ui` `deploy` `ci` `docs`。

一条规则：**subject 写"做了什么"，body 写"为什么"。** 前者 diff 里有，后者 diff 里没有。

### PR 描述模板

```markdown
## 动机
（要解决什么问题；没有这个改动会怎样）

## 变更
（做了什么；列出不满足于读 diff 的关键点）

## 验证
- [ ] 新增/更新了守护测试，并且**证明它会失败**（先把断言改错跑一次）
- [ ] npm run lint / test:coverage / build 通过
- [ ] server: ruff + pytest 通过

## 回滚
（出问题怎么退：开关？迁移？数据要不要清理？）
```

---

## 3. 代码审查 checklist

按严重度分级。**P0 必须改才能合并；P1 应当改，不改要在 PR 里写明理由；P2 是建议。**

### P0 · 会造成事故

- [ ] 用户输入有没有进 **单引号以外的 SQL**？（本仓库一律参数化绑定，包括 `json_each(?)` 传列表）
- [ ] 有没有把未经校验的数据写进别人能读的地方？（`personal` 路线不能经祖先链泄漏）
- [ ] 写端点有没有限流？密钥正确吗？（含"忘记配置时是否静默放行"）
- [ ] 认证/授权判断是在**服务端**做的吗？前端 `v-if` 不是权限。
- [ ] `while` / 递归有没有环保护？（`ancestors` 用 `UNION` 而非 `UNION ALL` 就是这个原因）
- [ ] 迁移是否备份 + 原子？是否能重入？

### P1 · 会在三个月后咬人

- [ ] 失败路径有没有被照顾？（邮件挂了不能回滚真账号；遥测 429 不能打断阅读）
- [ ] 错误信息会不会**泄露是否存在某账号/某资源**？（本仓库一律恒定文案 + `Retry-After`）
- [ ] 新增不变量有没有守护测试？（见第 4 节）
- [ ] 有 `as` 断言 / `# type: ignore` / `@ts-ignore`？写清为什么，别让它变成永久居民。
- [ ] 边界：空数组、None/undefined、长度为 0 的字符串、时区（全 UTC，`now_iso()`）。

### P2 · 可读性与一致性

- [ ] 命名能否让下一个人在不看实现的情况下猜出语义？
- [ ] 注释是不是在解释"为什么"而不是复述"做了什么"？
- [ ] 有没有和现有写法冲突的第二套写法？（两种注入方式、两套时间函数）

**审查者的一半工夫应该花在读测试上：** diff 里的测试若无法证明行為改变，等于没有测试。

---

## 4. 测试标准

### 三条硬规则

1. **新规则自带守护测试。** 一个只有今天被遵守的规则，等于没有规则。
   仓库里的样板：`src/architecture.test.ts`（domain 层不得反向依赖 adapters）、`src/storageGuard.test.ts`（不可解析的 localStorage 要保留而不是覆盖）。
2. **守护测试必须配"反证测试"。** 每个 guard 都有一条断言用来证明"它检查的东西确实非空"——否则 guard 会因为检查虚无而永远绿着。这是本仓库做得最好的地方，不要丢。
3. **测试名 = 动作 + 结果**，用陈述句描述规则，不用 `test1` / `should_work`：
   `test_a_spoofed_forwarded_header_cannot_evade_an_untrusted_proxy`、
   `test_budget_recovers_only_once_the_oldest_attempt_leaves_the_window`。

### 依赖注入优先于打桩框架

看 `useCommunity(dependencies)`、`SlidingWindowLimiter(clock=...)`、`ResendMailer(post=...)`：**需要控制什么，就把什么作为参数注入。** 比全局 mock 更容易读，也不会在测试之间留下状态。

### 覆盖率纪律

阈值写在 `vite.config.ts`（当前 statements/lines/functions ≥ 65%，branches ≥ 75%），规则是**只准升不准降**。

> 这几个数字是**实测**出来的，不是拍脑袋：首次 `npm run test:coverage` 报告 74.24 / 79.51 / 69.23 / 74.24，阈值取在实测值正下方，所以它在**回归**时失败，而不是在加进去的那天就失败。
>
> 一个从未跑过的阈值只会让 CI 莫名其妙变红，然后被人 `--no-verify` 掉；**门禁一旦失去信任，比没有门禁更糟。**

别为了数字写"跑一遍什么也不断言"的测试：那会把真实缺口变成虚假安全感。**新增的行为代码，覆盖率至少要兜得住它自己的失败分支。**

---

## 5. 架构边界（单向依赖，逆行即为 bug）

```
前端                                     后端
components  →  composables  →  adapters   routers  →  services  →  repository  →  database
                    ↓            ↓            ↓          ↓
                 domain（纯函数，零副作用）   schemas    route_rules
                    ↓
                 types
```

- `src/domain/**` **只能** import `../types` 和自己的兄弟（由 `architecture.test.ts` 强制执行）。它不认识 localStorage、fetch、Date.now()。可纯测是它存在的理由。
- `routers` 不写业务规则，只做 **HTTP → service 的翻译 + 限流 + 依赖注入**；`services` 不认识 Request/Response。
- `repository` 只做数据存取，policy（加密、时间戳、计分）在 `services`。
- 时间戳：后端一律 `datetime.now(timezone.utc).isoformat()`，不要出现裸 `datetime.now()`。

---

## 6. 安全红线

这些是用真金白银换来的，违反前先读完 `docs/security-hardening.md`：

1. **限流必须早于昂贵运算**——先算 budget，再算 Argon2。
2. **`X-Forwarded-For` 只信最后一跳**，且只在 `BRANCHVERSE_TRUST_PROXY=1` 时信；不是地址的 header 一律退回 socket peer。
3. **匿名可写的端点必须限流**（这是 `POST /api/v1/events` 曾经的真实缺口：可刷播放量、可撑爆表）。
4. **回答不透露存在性**——注册/重发验证码的差异只留在日志里。
5. **会话令牌入库前过 HMAC**（`_token_hash`），泄漏数据库不等于泄漏会话。
6. **危险配置在启动时崩，不在运行时忍**（`validate_settings`），Swagger 与 HTTPS + 默认密钥互斥。

---

## 7. Definition of Done

一个改动"完成"的判定标准：

- [ ] 行为正确，**且有一条会失败的测试锁住它**
- [ ] lint / 类型 / 测试 / 构建全绿（本地与 CI 一致）
- [ ] 改动了被外部依赖的东西时更新了文档（README 的配置段、docs 下的相关 md）
- [ ] 不需要别人私下通知就知道怎么回滚
