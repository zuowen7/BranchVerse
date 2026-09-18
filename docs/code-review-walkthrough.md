# Code Review 陪跑手册

> 目的不是让人记住规则，而是让人**长出判断力**。
> 手册里的每个例子都取自本仓库的真实代码，好坏都有。

---

## 0. 审查的三重口径

拿到一个 PR，按顺序问三遍：

| 口径 | 问的问题 | 典型缺陷 |
| --- | --- | --- |
| **正确性** | 它在所有输入下都对吗？含错误输入。 | 未处理空值、忘了 SQLite 变量上限、环遍历不终止 |
| **安全性** | 恶意使用它，谁的成本更高？ | 匿名端点无限流、brute-force 直通昂贵运算、报错泄露存在性 |
| **可维护性** | 半年后读代码的人能理解吗？规则还守得住吗？ | 复制粘贴的第二套写法、只有一个地方遵守的不变量 |

**审查的终点不是"我读懂了"，而是"我能说出它会怎么坏"。**

---

## 1. 案例 A：一段好代码该怎么读

看 `server/app/client_ip.py` 的这段：

```python
if trust_proxy:
    forwarded = _last_forwarded_address(request.headers.get("x-forwarded-for"))
    if forwarded is not None:
        return forwarded
```

新手会读完说"取 X-Forwarded-For"。老手会继续问三个问题：

1. **为什么取最后一个而不是第一个？**
   因为只有最后一个是被信任的那一跳写进去的，前面全是客户端可以伪造的。写成第一个就是把自己的限流交给攻击者分配 key。
2. **为什么格式不合法时返回 `None` 而不是"尽力"?**
   因为"尽力"意味着攻击者可以用字符串污染 key 空间。不能当 key 的值就是不能当，没有中间状态。
3. **谁来兜住它？**
   `test_a_spoofed_forwarded_header_cannot_evade_an_untrusted_proxy`——藏 `X-Forwarded-For` 换个 IP 换不回预算。

**读代码的方法：对每个"为什么这样写"，找得到答案才算读懂；找不到，就把它变成一句 review comment 提问。**

---

## 2. 案例 B：一个真实缺陷是怎么被找出来的

这是本次审计修掉的问题，复盘完整的推理链。

### 现象

`POST /api/v1/events` 在 `routers/interactions.py` 里长这样：

```python
@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
def record_event(payload: EventIn, request: Request, user: dict | None = Depends(optional_user)) -> dict:
    return request.app.state.interactions.record_event(payload, viewer_id(user))
```

干净、短、类型完整。**但 "短" 不是 "对"。**

### 提问

> 这个端点匿名可写（`optional_user`），却不消耗任何预算。谁写一个循环能做什么？

顺着往下推，能拿到三条后果：

1. `play` 事件喂进 `story_play_counts` → **热门排序（hot_score）可以被外部污染**；
2. `events` 表无上限 AUTOINCREMENT → **SQLite 文件被撑到占满磁盘**；
3. `PUT /nodes/{id}/reactions/like` 需要登录，唯独这里不需要 → **最容易被利用的恰恰是唯一没设防的**。

### 判断严重度

不是"最好加上"（P2），是 P1：**攻击者成本低，受害面是整个热点榜 + 磁盘。**

对比同一仓库里 `auth.py` 的做法——那里限流写得极好，注释明确写着"所有尝试都计数，不只是失败的"。**同仓库内部标准不一致，是一个明确的信号**：这不是设计决策，是遗漏。

### 修复

复用现有的 `SlidingWindowLimiter`，别发明第二个：

```python
decision = request.app.state.events_limiter.check(f"events:{client}")
if not decision.allowed:
    raise TooManyRequests(..., headers={"Retry-After": str(decision.retry_after_seconds)})
```

配套三件事，缺一不可：

- **配置项**走现成的 `_check_throttle` 校验（复用规则而非复制规则）；
- **测试**证明：预算耗尽 → 429 + `Retry-After`；无效 body 不耗预算；数据处理与认证预算互不干扰；伪造 header 不能绕过。
- **回归**：全量测试仍绿（当时 251 条；本报告合并后为 308 条）。

> **教训**：前端 `recordVisit` 会把遥测失败 `catch` 掉，于是这个缺陷永远不会以"报错"的形式出现。缺陷藏得越安静，越值得先假设它存在。

---

## 3. 案例 C：守护测试不是"多写个测试"

`src/architecture.test.ts` 里最有价值的不是第一条断言，而是第二条：

```typescript
it('is checking the modules it claims to check', () => {
  expect(shipped.map((module) => module.name).sort()).toEqual([
    'dataSource.ts', 'outbox.ts', 'ranking.ts', 'routes.ts', 'storyTools.ts',
  ])
})
```

为什么必须存在？因为第一条测试用 `import.meta.glob('./domain/*.ts')` 扫文件——**如果 glob 模式某天失效（路径变了、后缀变了），第一条会因为"没有违规"而通过。守卫为了虚无而通过，是比没有守卫更坏的状态。**

审查别人的守护测试时问：**这个测试如果被删掉，还能发现它自己的消失吗？**

---

## 4. 怎么给 review 反馈

**带上定位 + 级别 + 方向，不要代写代审。**

```
P1 · server/app/routers/interactions.py:19
这个端点匿名可写却不消耗预算，等于任何脚本都能刷 hot_score 并撑大 events 表。
auth 那边已经用了 SlidingWindowLimiter + 统一的课表校验，建议这里复用同一套，
key 取 client IP（匿名场景没有 account 可用）。
```

硬规矩：

- **区分 P0/P1/P2**（见 `engineering-standards.md` 第 3 节）。什么都标 P0 = 什么都不是 P0。
- **不要只写"这里可以优化吗？"**——写清你认为它哪里坏、会怎么坏。
- **不要直接改别人的实现**再要求理解，特别是新成员的方案：给方向，让他自己走到终点。
- **别只做批评者**：看到写得好的地方当面说出来（尤其是那些解释"为什么"的注释）。好写法被注意到，才会被复制。

---

## 5. 新成员最常犯的三个错

1. **把 `console.log` / `print` 留下的调试语句提交了**——`npm run lint` 会挡一道（`no-console`），但 Python 侧需要自己看。
2. **只测到"成功的那一条路径"**——错误分支、权限拒绝、预算耗尽，这些才是系统真正被依赖的地方。
3. **为通过 CI 改测试，而不是为实现已实现的**——如果有测试因你的改动而红，先问"它是不是在告诉我事实"。
