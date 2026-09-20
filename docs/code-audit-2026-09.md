# 代码质量与安全审计报告 · 2026-09-18

审计范围：`src/**`（Vue 3 + TypeScript 前端）与 `server/app/**`、`server/tests/**`（FastAPI + SQLite 后端）。
方法：静态阅读 + 依赖漏洞扫描 + ruff 静态分析 + 全量回归测试。

---

## 0. 结论一句话

**代码质量明显高于同类原型项目**，真正的安全问题只有一个（已修）。缺的不是写代码的能力，是**把好写法变成机制的工具链**——这也是本次补上的部分。

---

## 1. 做得好的地方（不要动它们）

| 位置 | 为什么值得夸 |
| --- | --- |
| `services/auth.py` | Argon2 + 会话令牌入库前过 HMAC |
| `routers/auth.py` | **限流先于密码运算**（注释明确写了为什么所有尝试都计数，不只是失败） |
| `client_ip.py` | 只信任 `X-Forwarded-For` 的最后一跳；非法地址退回 socket peer 而非"尽力" |
| `config.py` | 危险配置在**启动时崩**（dev 密钥 + HTTPS、Swagger 暴露、`CORS=*`），而不是运行时忍着 |
| `database.py` | 原子迁移 + 在线备份 + 迁移历史连续性校验；`_create_index` 防同名不同定义的静默失败 |
| `architecture.test.ts` | 每个守护测试配一条"反证测试"，防止守卫因检查虚无而永远绿着 |
| `outbox.ts` / `outboxStorage.ts` | 不可解析的队列原样另存，不覆盖；这才是"不丢数据"的正确姿势 |

---

## 2. 安全审计

### 2.1 依赖漏洞（双通道）

**Python（pip-audit）**

| 包 | 版本 | 漏洞 | 结论 |
| --- | --- | --- | --- |
| **生产运行依赖全体**<br/>fastapi / starlette / pydantic / httpx / argon2-cffi / uvicorn / uvloop / websockets 等 | — | **0 个** | ✅ 无需处置 |
| pytest | 8.4.2 → **9.0.3** | `PYSEC-2026-1845` | **已修复并验证**（见下方说明） |
| pip | 26.1.2 | `PYSEC-2026-3721` | venv 自带工具，**不在 `requirements.txt` 内**，CI 的 `pip-audit -r` 不会命中 |

**pytest 升级是本次唯一动了锁的改动**，路径刻意走完整：
改 `requirements.in` → `uv pip compile` 重新生成 `requirements.txt` → 全新环境安装 → 跑全量。

> 为什么不直接改 `requirements.txt`：本仓库有 `lock` job 校验"锁必须能用 `requirements.in` 重新编译得到"。手改版本号会被这条 job 当场抓出来。

结果：当时基线的 **251 个测试**在 pytest 9.0.3 下全部通过，`requirements.in` / `requirements.txt` 保持可复现一致。（合并到当前 main 后最终落在 **9.1.1**，308 个测试全通过；理由见附录。）

**npm**：本机环境未能完成 `npm audit`（见附录），已在 CI 中固化为 `audit` job，对 high 及以上硬失败。

### 2.2 代码级安全

✅ 全部 SQL 参数化绑定（含 `json_each(?)` 传列表这种容易被写成字符串拼接的地方）。
✅ Vue 模板自动转义，仓库内无 `v-html` / `innerHTML`。
✅ 会话 cookie `HttpOnly + SameSite=lax + Secure 可配`。

### 2.3 🔴 P1（唯一真实缺口，已修复）

**`POST /api/v1/events` 匿名可写且无任何限流。**

```diff
  @router.post("/events", status_code=status.HTTP_202_ACCEPTED)
  def record_event(payload: EventIn, request: Request, user: dict | None = Depends(optional_user)) -> dict:
+     _enforce_events_budget(request)
      return request.app.state.interactions.record_event(payload, viewer_id(user))
```

**危害**：`play` 事件直接喂给 `story_play_counts` → `hot_score` → **热门排序可被外部刷量**；`events` 表无写入上限，**脚本可持续撑大 SQLite 文件**。
**为什么危险被放大**：前端 `recordVisit` 会把遥测失败静默 `catch`，所以这个缺陷不以报错形式现身；同一仓库的 auth 端点已严格限流，唯独这里没有——**内部标准不一致通常是遗漏而非设计**。

**修复**：复用现有 `SlidingWindowLimiter`，按客户端 IP 键控（匿名场景无 account 可用），配置复用现有的 `_check_throttle` 校验规则。默认 60 次/60 秒——够人类阅读，不够脚本刷榜。新增 `BRANCHVERSE_EVENTS_RATE_LIMIT_ATTEMPTS` / `..._WINDOW_SECONDS`。

**验证**：新增 `server/tests/test_events_rate_limit.py`（6 个用例，覆盖预算耗尽、无效 body 不耗预算、不干扰阅读与认证、伪造 header 不能绕过、开关禁用）；当时基线全量 **251 个测试通过**。
**为什么 429 不伤用户体验**：阅读 UI 把遥测当 best-effort，被限流的只是"多余的埋点"，故事照读。

### 2.4 🟡 P2 · 加固建议（未改，留给评审决策）

| # | 位置 | 问题 | 建议 |
| --- | --- | --- | --- |
| 1 | `services/auth.py:login` | 账号不存在时不跑 Argon2，返回明显更快 → **时序侧信道**可推断 handle 是否存在 | 对不存在的账号也做一次 dummy hash 校验。注：`register` 已返回 `REGISTER_HANDLE_TAKEN`，且登录限流 10/60s 大幅削弱利用价值，属可接受待权衡项 |
| 2 | `schemas.py:NodeCreate` | `id` / `parent_id` 只限长度 ≤100，**无字符集校验**（对比 `StoryCreate.id` 有 `pattern`）。该 id 会进入 API 路径、前端路由与 localStorage key | 补 `pattern` 或在服务端显式拒绝异常字符 |
| 3 | `main.py:89` | `if settings.seed_demo if seed is None else seed:` 三元表达式语义正确但极难读 | 拆成两行，让下一秒读代码的人不用停下来推运算符优先级 |
| 4 | `services/stories.py` | `insert_event(..., "branch_publish")` 不在 `schemas.EventType` 联合类型里（DB CHECK 中有）。**当前一致、不是 bug**，但这条"服务端专属事件类型"的约定没有落测试 | 提一个常量或一行注释，把隐含约定显性化 |

---

## 3. 静态分析与修复

### 3.1 Python（ruff 0.16.8）

初检 **41 项** → 配置校准 → **`All checks passed`**。

- 噪音规则（对本项目是误报）已写入 `server/ruff.toml` 的 `ignore` 并写明理由：
  - `B008`：FastAPI 的 `Query()` / `Depends()` 本来就是默认参数里的函数调用
  - `UP017`：全仓库统一 `timezone.utc`，改成 `datetime.UTC` 纯属噪音
  - `E501`：行宽由 review 把关，SQL 层故意写宽
- 真问题（18 项）自动修复：导入排序、废弃 import、未使用 import、冗余推导
- 2 项手动修正（都在测试里，语义无变化）：`dict(previous)`；把 `pytest.raises(Exception)` 精确化为 `FrozenInstanceError`——**这正是心智游戏的例子：宽泛断言会在属性名写错时依然通过，而这条测试存在的目的就是抓住那种错误。**

### 3.2 前端（ESLint 9/10 flat config）

**已验证的部分**

- `eslint.config.js` 通过 ESM 语法校验（`node --check`）
- `.prettierrc.json` 通过 JSON 解析校验
- `.github/workflows/build.yml` 通过 YAML 解析校验，五个 job（`web` / `api` / `audit` / `lock` / `image`）结构正确
- `package.json` 与 `package-lock.json` **已同步**：九个 devDependencies（`eslint` `typescript-eslint` `eslint-plugin-vue` `eslint-config-prettier` `@eslint/js` `prettier` `globals` `lint-staged` `simple-git-hooks` `@vitest/coverage-v8`）均同时写入两处
  > 这一步是必须的：`package.json` 里只写 script 不写依赖，`npm ci` 之后 `npm run lint` 会因找不到 eslint 直接失败——一个看着像门禁、实际让整条 CI 变红的坑。

**未在本机执行的部分（环境限制，非配置问题）**

本机 Windows 环境对 `node_modules` 的写入反复失败（文件锁导致 `npm ci` / `npm install` 损坏 `agent-base`、卸载半数包后挂死），因此 **ESLint 与 Vitest 覆盖率未在本机跑过一次**。首次真实验证发生在合并后的第一次 CI 运行时。

**留给合并者的两个动作**（都在第一次 CI 完成后）：

1. `npm run lint` 首次报错若为规则冲突（而非真正的代码缺陷），调的是 `eslint.config.js` 的 `rules`，不是 `--no-verify`。
2. 覆盖率阈值目前是棘轮起点（50/40/50/50）。第一次 `npm run test:coverage` 会打印真实数字——**照那个数字抬上去**，别凭感觉写漂亮的数。

---

## 4. 补上的工程能力（本次新增）

| 能力 | 落地位置 |
| --- | --- |
| ESLint（TS + Vue 3，flat config） | `eslint.config.js`，`npm run lint` |
| Prettier（已配置，**故意不进 CI**） | `.prettierrc.json`；`npm run format` 手动使用 |
| 提交钩子 | `simple-git-hooks` + `lint-staged`：**每个开发者各自 `npx simple-git-hooks`**；只跑 `eslint --fix` / `ruff check --fix`，不含格式化（见 `engineering-standards.md`） |
| 覆盖率 + 阈值门禁 | `vite.config.ts` → `thresholds`（**实测后定为** statements/lines/functions ≥65%，branches ≥75%） |
| Python 静态分析 | `server/ruff.toml` + CI `api` job |
| 依赖漏洞双通道 | CI `audit` job：`npm audit --audit-level=high` + `pip-audit` |
| CI 五道门 | `.github/workflows/build.yml`：`web` / `api` / `audit` / `lock` / `image` |
| 团队规范与陪跑 | `docs/engineering-standards.md`、`docs/code-review-walkthrough.md` |

---

## 5. 建议的下一步（按性价比排序）

1. ~~补上登录的时序侧信道~~（2.4-1）— **已修**，见附录。
2. ~~`NodeCreate` 字符集~~（2.4-2）— **已修**，见附录。
3. **覆盖率继续往上推**：`src/components` 与 `CommunityApp.vue` 的交互路径偏薄（实测 74.24 / 79.51 / 69.23 / 74.24）。
4. **引入变异测试（mutation testing）**：本仓库有罕见的守护测试文化，是落地它的最佳土壤——它能回答"改动让测试变红，到底是测试在守还是碰巧绿"。
5. ~~**`services/stories.py` 的 `branch_publish` 约定**（2.4-4）~~ — **已修**：新增 `server/app/event_types.py`
   把“客户端可报”与“服务端专属”两个集合显式命名并派生出元组，`services/stories.py` 改用 `BRANCH_PUBLISH`
   常量，`tests/test_event_types.py` 按 `SERVER_EVENT_TYPES` 参数化钉住“客户端不能自报服务端事件”这条约定
   （新增第二个服务端类型时自动覆盖）。同一次改动移除了 `events.event_type` 的 CHECK 约束（migration 4），
   理由见 `architecture-audit-2026-09-18.md` §2.11。

> 附注：未进 issue tracker 的建议等于没提。第 3 条请开单并指定 owner，否则下一次审计会原样再出现一次。

---

## 附录 · 合并后的验证与修正

本报告写于一个**无法完成 `node_modules` 写入**的环境，所以 3.2 节"未在本机执行"记录的是当时的限制。这些限制在后续环境中不存在，于是报告里每一条都重新核过：**技术结论成立，但有三处细节需要修正，另有三条 P2 已从建议变成代码。**

### 已修正的错误

| 位置 | 原文 | 实际 |
| --- | --- | --- |
| 3.2 / 第 4 节 | 覆盖率阈值 50/40/50/50 | 实测 74.24 / 79.51 / 69.23 / 74.24，阈值定在 **65/75/65/65** |
| 第 4 节 | 覆盖率阈值 70/60 | 同上。**同一份报告内部这两处就对不上**，且都不是实测值 |
| 3.1 / 第 4 节 | ruff 0.16.8 | 实际运行 **0.16.5**，CI 也钉这个 |
| 第 4 节 | 提交钩子"`npm ci` 后自动生效" | `package.json` 里**没有 `prepare` 钩子**，不会自动生效；且钩子**故意不安装**——它改写的是每个开发者本机的 `.git/hooks` |

### 报告的预测被证实

3.2 节预判"`npm run lint` 首次报错若为规则冲突，调的是 `eslint.config.js` 而不是 `--no-verify`"。首次真实运行报的是 **3 个 true positive，不是规则冲突**：

- `App.vue`：`canResume` 与 `resume` 定义后从未调用（被 `openStory(id, resumePreferred)` 取代后的遗留）
- `CommunityApp.vue`：`verifying` 解构后未使用（composable 内部的重入保护是真的，多余的只是绑定）

**门禁第一次运行就产出了真东西**——这是"配置了"与"跑过了"之间的全部差别。

### 三条 P2 已从建议变成代码

**2.4-1 时序侧信道** — 已修。查无此账号时先对一条 `_DUMMY_HASH` 做一次 Argon2 校验再返回，使"handle 不存在"与"密码错误"的工作量一致。验证刻意**不用计时断言**（在 CI 上会 flaky，然后被删掉），而是断言 miss 路径确实执行了哈希；并且**先撤掉修复确认测试变红，再恢复确认变绿**。

**2.4-2 `NodeCreate` 字符集** — 已修。`id` 与 `parent_id` 共用 `^[A-Za-z0-9][A-Za-z0-9_-]*$`，接受现有全部形态（种子 slug、`node-<12hex>`、`route_a`），拒绝 `../../etc/passwd`、空格、`/`、`.`、`@`、emoji。末尾短横线**故意允许**：它无需转义，为它设规则是在执行偏好而不是约束。

**2.4-4 `branch_publish` 约定** — 已修，且比原建议走得更远。原建议是"提一个常量或一行注释"；实际做法是新增 `server/app/event_types.py`，把两个集合显式命名——`ClientEventType`（客户端可声称的）与 `ServerEventType`（只有服务端能确立的）——元组由 `get_args` 派生，因此**不存在第二份需要手工同步的列表**。`services/stories.py` 改用 `BRANCH_PUBLISH` 常量；`tests/test_event_types.py` 按 `SERVER_EVENT_TYPES` 参数化，将来新增第二个服务端专属类型会自动被"客户端不能自报"这条断言覆盖。

同一次改动**移除了 `events.event_type` 的 CHECK 约束**（migration 4）。理由不是省一次迁移，而是失败半径：`create_node` 在发布事务内部写它的事件，而 `test_publish_event_failure_rolls_back_node_and_retry_key` 证明 events 插入被拒时节点一起回滚——一条忘了更新的 CHECK 等于发布路径整体失败，而 v0.11+v0.12 要新增约 20 个类型。拦截移到了这张表唯一的 INSERT（`insert_event`），对拼写错误比 CHECK 更早也更准。详见 `architecture-audit-2026-09-18.md` §2.11。

> 更正一处传播出去的误读：v0.11 §17.1.1 与 audit §2.11 曾把本条转述为"`EventType` 缺 `branch_publish` 是既存脱节"。**本报告的原文没有这么说**（第 4 行写的是"当前一致、不是 bug"），而且那个说法是错的——排除 `branch_publish` 正是阻止匿名请求自报发布、给自己加热 `hot_score` 的机制。两处转述已更正。

验证方式沿用 2.4-1 的做法：**先撤掉修复确认测试变红，再恢复确认变绿**，三次变异分别针对 `sqlite_sequence` 恢复、`insert_event` 守卫、migration 4 的注册。顺带发现两个守护盲区并已补上——`test_a_fresh_database_and_an_upgraded_one_end_up_identical` 比较的是列与索引，**看不到 CHECK**；而重建测试在迁移根本没跑时也会绿，因为不动的表同样保住了行和序列。本轮之后后端 **355 个测试**全绿、ruff 全绿。

### 一处报告没提、但按它自己的标准找出来的问题

`engineering-standards.md` 的 P2 checklist 把"**两套时间函数**"列为反面例子，而仓库里正好有两份逐字相同的 `now_iso()`（`services/auth.py` 与 `services/verification.py`）。已提取为 `app/clock.py` 单一来源。

### 测试与门禁

后端 **308 个测试**（原 291，新增 17：时序 4、node id 13）。ruff 全绿。`audit` job 两半都在本地验证通过后接入：`npm audit --audit-level=high` 通过（3 个 moderate 全在 dev 依赖 `@vitest/mocker`，唯一修复是 vitest 大版本升级），`pip-audit -r server/requirements.txt` 报告 `No known vulnerabilities found`。

---

*本报告全程基于可复现命令；任何一条结论都能用上面提到的命令重新验证。*
