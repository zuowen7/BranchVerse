# 部署核对清单（Railway / Render）

写给第一次部署的人。术语第一次出现时会解释一遍，照着从上往下做就行。

## 先弄明白这三件事

**部署**：把项目放到一台一直开着的机器上，让别人通过一个网址访问它。
现在它只能在你自己的电脑上跑；部署之后它有了公网地址。

**Railway / Render**：出租这种机器的网站。你不用管操作系统、不用装 Docker、不用配
HTTPS 证书 —— 它们读你仓库里的 `Dockerfile` 就能把服务跑起来，并自动给你 HTTPS。
两家做的事基本一样，选一家即可。

**持久卷（Railway 叫 Volume，Render 叫 Disk）**：一块**重启和重新部署都不会丢**的硬盘。
这是整份清单里**唯一绝对不能漏的一步**。不挂它，你的数据库会跟着容器一起被清空 ——
每次你改一行代码重新部署，用户的账号、故事、点赞就全没了，而且不会有任何报错。

---

## 第 0 步：先确认你要什么

- [ ] 一个 GitHub 账号（你已经有，仓库就在上面）
- [ ] 决定用 Railway 还是 Render
- [ ] （可选）一个自己的域名。**先不做也行** —— 两家都会先给你一个免费网址，
      等确认能跑通了再绑域名

---

## 第 1 步：注册并连接仓库

1. 用 GitHub 账号登录 Railway 或 Render。
2. 新建一个服务，选择「从 GitHub 仓库部署」，授权它读取你的仓库。
3. 选 `zuowen7/BranchVerse`。
4. 它会发现仓库根目录有 `Dockerfile`，自动按它构建。**你不需要填构建命令或启动命令。**

> 第一次构建要几分钟，因为要装 Node 构建前端、再装 Python 依赖。

---

## 第 2 步：挂持久卷 ⚠️ 最容易漏

在服务的设置里找到 Volume（Railway）或 Disk（Render）：

- [ ] **挂载路径必须填 `/app/data`**
- [ ] 大小 1 GB 就够（SQLite 数据库很小）
- [ ] **加一个环境变量 `RAILWAY_RUN_UID=0`**（Railway 专用，见下）

为什么必须是这个路径：镜像里 `BRANCHVERSE_DB_PATH=/app/data/branchverse.db`，
数据库就写在这里。路径填错 = 等于没挂。

**为什么还要 `RAILWAY_RUN_UID=0`：** 镜像里的进程以非 root 用户（uid 10001）运行，
而 Railway 把卷挂成 **root 属主** —— 于是进程写不进数据库，启动时崩溃，容器退出，
Railway 把它报成 **healthcheck failure**（指向网络问题，和真实原因差得很远）。

这一步**在本地测不出来**：本地 Docker 会用镜像里该路径的属主初始化新卷，所以不加这个
变量也能跑。**本地能过 ≠ 平台能过**，这里以平台为准。Railway 自己的诊断会直接告诉你这一条。

---

## 第 3 步：设环境变量

在服务的环境变量（Environment / Environment Variables）里加：

| 变量 | 值 | 为什么 |
| --- | --- | --- |
| `BRANCHVERSE_SESSION_SECRET` | 一串长随机字符 | 用来签登录凭证。**用下面命令生成，不要自己编。** |
| `BRANCHVERSE_COOKIE_SECURE` | `1` | 强制登录 cookie 只走 HTTPS |
| `BRANCHVERSE_SEED_DEMO` | `0` | 不塞演示故事，干净上线 |
| `BRANCHVERSE_RESEND_API_KEY` | Resend 的 API key | **`COOKIE_SECURE=1` 时必填**，见下面第 3.5 步 |
| `BRANCHVERSE_MAIL_FROM` | 例如 `BranchVerse <hi@你的域名>` | 确认邮件和重置邮件的发件人，必须属于配好 SPF/DKIM 的域名 |
| `BRANCHVERSE_PUBLIC_URL` | `https://你的网址` | 确认邮件和重置邮件里的链接指向这里 |
| `BRANCHVERSE_RESET_TOKEN_TTL_MINUTES` | 可省略，默认 `30` | 密码重置链接的有效期。比确认链接短得多，因为重置成功会撤销该账号全部登录状态 |

> 创建「Original 作品」需要 Creator 资格（`POST /api/v1/stories` 对普通成员返回 `403 CREATOR_REQUIRED`）。
> 普通成员仍然可以续写任何公开故事的路线，也可以从允许衍生的节点开启自己的 Variant。
> 上线时用 CLI 邀请第一批 Creator：
>
> ```bash
> cd server
> python -m app.scripts.grant_creator --handle <用户名> --note invite
> python -m app.scripts.revoke_creator --handle <用户名> --note revoked
> ```

生成密钥（你自己电脑上跑，复制结果）：

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> 改这个密钥会让**所有人被登出**。上线以后就别再改了。
> 另外：`BRANCHVERSE_COOKIE_SECURE=1` 时，服务会**拒绝**在还开着公开 API 文档的情况下启动 ——
> 这是故意的（见 `docs/security-hardening.md`）。如果你启动失败并提示文档相关，把
> `BRANCHVERSE_DOCS_ENABLED` 设为 `0`。

---

## 第 3.5 步：让确认邮件真的能发出去

`COOKIE_SECURE=1` 表示这是给真人用的正式部署，所以「发布路线前必须先确认邮箱」默认打开。
**这时候如果没配发信，服务会直接拒绝启动** —— 因为不配的话，注册会成功、邮件永远不到、
于是每个新账号都永远发不了路线，而表面上一切正常。

1. 注册 [Resend](https://resend.com)（或别的发信服务），拿到 API key，填进 `BRANCHVERSE_RESEND_API_KEY`。
2. **在发信服务里验证你的域名**，然后到你的域名 DNS 里加它给你的记录：
   - **SPF** —— 授权这台服务器代表你的域名发信；
   - **DKIM** —— 给邮件签名，收件方才能确认中途没被篡改。
3. 把 `BRANCHVERSE_MAIL_FROM` 设成那个域名下的地址。

**这一步不能跳。** 不发信、或者 SPF/DKIM 没配好，确认邮件会进垃圾箱，读者收不到链接，
于是「注册了但发不了路线」。从用户角度看，这和功能坏掉一模一样，而且日志里不会有任何报错。

不想现在配邮件也可以：把 `BRANCHVERSE_REQUIRE_VERIFIED_EMAIL` 设为 `0`。
那注册就仍然不需要邮箱确认，也就能直接发布 —— 这是明确的选择，不是默认值。

---

## 第 4 步：部署并验证

- [ ] 等部署完成，日志里出现服务已启动
- [ ] 打开 `https://你的网址/health`

应该看到类似：

```json
{"ok": true, "service": "branchverse-api", "version": "0.9.0"}
```

- [ ] `"ok": true` → 服务活着
- [ ] `version` 和你打的 tag 对得上 → 部署的确实是那一版

然后打开 `https://你的网址/` —— 这是正式入口（Library）。也可以直接用
`https://你的网址/?mode=community`，旧形态仍然可用。
在里面注册一个账号，**去邮箱点确认链接**，再发一条路线，**然后刷新页面**，确认它还在。
这一步同时在验证「服务能读写数据库」「持久卷真的挂上了」和「确认邮件真的发得出去」。
如果注册成功但收不到邮件，先看垃圾邮件箱，再回第 3.5 步检查 SPF/DKIM。

顺手验证两条深链接：随便进一个故事、点一个选项，地址栏应该变成
`/story/<storyId>/read/<nodeId>`，直接刷新这个地址要能打开同一段剧情，
浏览器返回键要回到上一个节点。再点一次「忘记密码？」，确认重置邮件能收到，
并且旧密码立刻失效（重置会撤销该账号的全部 session）。

本地可以先跑一遍同一条链，不用邮箱也不用碰线上：

```bash
cd server
python -m scripts.smoke_live_server
```

它会自己起一个服务（独立进程、真 socket、临时数据库），走完
「注册 → 发布被拒 → 从控制台取确认链接 → 确认 → 同一条请求发布成功 → 陌生人能读到」，
最后打印 `N/N checks passed`，退出码就是结论。检查项少了一项，或者输出断在半路，都算失败。

Creator / Variant 这一层另有一个进程内烟测，不需要起服务：

```bash
cd server
PYTHONPATH=. python scripts/smoke_creator_flow.py
```

它验证「普通成员被拒 → 授予 Creator → 建出草稿 → 草稿不进 catalog 且陌生人 404 →
空作品不能发布 → 补上开篇后可发布 → reader 聚合可读」。

---

## 第 5 步：确认数据库真的会留存

这是唯一能证明持久卷生效的办法：

- [ ] 在第 4 步发布的那条路线还在的前提下，回到 Railway/Render **重新部署一次**
      （Redeploy，不改任何代码）
- [ ] 部署完再打开网址，登录，看那条路线**还在不在**

还在 → 持久卷配置正确。
**没了 → 持久卷没挂对，立刻停下来检查挂载路径是不是 `/app/data`。**
现在发现比三个月后发现好得多（那时丢的是真实用户的内容）。

---

## 出问题了看哪里

| 现象 | 大概率原因 |
| --- | --- |
| 打开网址是 502 / 一直转圈 | 服务没起来。看部署日志的最后 30 行 |
| 日志说 session secret / docs 相关问题 | 环境变量没设或设错，见第 3 步 |
| 日志说 `RESEND_API_KEY` / `MAIL_FROM` | 第 3.5 步没配完。发信配置不全时服务会拒绝启动 |
| Railway 报 `Dockerfile failed validation`，构建 2 秒就失败 | 平台不接受 Dockerfile 里的 `VOLUME` 指令，而且**不告诉你是哪一行**。本仓库的镜像已不含该指令；如果你自己改出了这一行，删掉它 |
| **Healthcheck failure**（前面 Build / Deploy 都是 ✓） | 容器起来后**立刻退出**了，所以没人监听端口。**先看 Deploy Logs 里的 `ConfigurationError:`，它会直说缺哪个变量**；如果日志里是 `unable to open database file`，那是卷的属主问题 —— 加 `RAILWAY_RUN_UID=0`（见第 2 步） |
| 注册成功但收不到确认邮件 | 先看垃圾邮件箱；再查发信域名的 SPF/DKIM |
| 注册了，但发路线时提示要先确认邮箱 | 这是设计如此（第 3.5 步）。确认邮件里的链接点一下即可 |
| 注册表单里出现滑块验证但点了没反应 | 前端 `VITE_GEETEST_CAPTCHA_ID` 配了、后端 `BRANCHVERSE_BOT_CHECK` 却是 `off`。两者要一致 |
| 想配极验，但注册极验账号时"站点网址"填不了 | 极验注册要求填网址，所以**必须先部署**（第 4 步）拿到 Railway/Render 给的免费网址再回来配。没网址时不配也能上线：蜜罐 + 邮箱确认 + 注册限流已经三层了 |
| 能用，但重新部署后数据没了 | **持久卷没挂或路径不对**，见第 2 步 |
| `/health` 能开，`/?mode=community` 白屏 | 前端没构建进镜像。这在 CI 里会被抓到，所以先怀疑缓存，重新部署一次 |

---

## 部署之后仍然缺的（这些不是 bug，是有意留下的）

仓库文档里已经写明，上线前你需要自己决定：

- **备份只在同一块盘上。** 服务每 6 小时自动备份一次数据库，保留最近 8 份
  （见 `docs/deployment.md`）。它能救「误删 / 数据写坏」，**救不了整块盘丢失**。
  真要防后者，得把备份复制到别的地方。
- **发布有限流，但只按账号算。** 发布路线和创建故事共用一个预算（默认 5 分钟 20 次），
  按账号计。它挡不住「注册很多账号来绕过预算」—— 那只能靠注册限流和边缘防护。
- **没有改邮箱、内容审核、角色权限。** 邮箱验证和找回密码已经有了；找回来的只是登录凭证，
  仍然不证明地址背后是人。
- **有人要求删号时，你得自己动手。** 命令已经有了：
  `cd server && python -m scripts.delete_account <handle>`。
  它会删掉邮箱、密码、登录状态和点赞，但**保留他发布过的路线**（作者改成匿名 `@deleted`）——
  因为别人的路线挂在那些节点下面，删掉会连带弄坏别人的故事。全部细节见 `PRIVACY.md`，
  那一页有两处 `[FILL IN]` 要你填（运营者名称、联系方式）。
- **没有监控告警**：`/health` 挂了、磁盘满了、发信服务挂了，不会有人收到通知。
  发信服务挂掉尤其隐蔽：注册仍然成功，但没人能确认邮箱、也就没人能发布。
- **极验（滑块验证）还没配。** 它注册时要填"站点网址"，所以只能等部署完拿到网址再配。
  先上线不配也可以：挡机器人已经有蜜罐 + 邮箱确认 + 注册限流三层。以后想加，
  把 `BRANCHVERSE_BOT_CHECK` 改成 `geetest`、填上两个值、前端加 `VITE_GEETEST_CAPTCHA_ID`，
  **代码不用改**。

如果这个站点要给不认识的人用，上面这些值得逐条决定；只给朋友看则可以先放着。
