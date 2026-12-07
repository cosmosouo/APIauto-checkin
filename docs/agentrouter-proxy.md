# AgentRouter 直连配置

AgentRouter 在 [https://ps.air-outer.com](https://ps.air-outer.com) 建立签到会话，调用站点退出接口，再使用账号密码重新登录。登录、退出和会话确认均直连该地址。

## GitHub 云端配置

在仓库 **Settings → Secrets and variables → Actions** 中更新 `ANYROUTER_ACCOUNTS`，保留 AgentRouter 的 `provider` 标识：

```json
[
  {
    "name": "AgentRouter",
    "provider": "agentrouter",
    "email": "填写登录账号或邮箱",
    "password": "填写登录密码"
  }
]
```

请为 `agentrouter` 条目提供 `email` 和 `password`。程序用它们取得新的会话和用户 ID。

AgentRouter 的内置配置固定使用该直连域名和站点登录、退出接口。自定义的用户信息路径和用户标识请求头仍可通过 `PROVIDERS` 配置。

打开 **Actions → AnyRouter 自动签到 → Run workflow**，在 `provider` 中填写 `agentrouter`，保持“仅验证部署”未勾选。在 **checkin → 执行签到** 中核对以下结果。

- 站点地址为 `https://ps.air-outer.com`。
- 站点接受了登录、退出和重新登录，并通过 `/api/user/self` 确认新会话。
- 登录响应中的 `checked_in` 为 `true` 时，日志显示服务器确认发放额度。

## 旧代理配置

工作流不再读取 `AGENTROUTER_PROXY_SUBSCRIPTION_URL` 或 `AGENTROUTER_PROXY_URL`，也不启动 AgentRouter 的 Mihomo 实例。旧 `AGENTROUTER_PROXY_ENABLED` 开关不再控制 AgentRouter 是否登录，保持 `false` 即可。

AgentRouter 同样不会使用共享的 `CHECKIN_PROXY_URL` 或环境中的 HTTP(S) 代理。其他显式启用代理的平台仍沿用自己的配置。Telegram 和星驰保持各自原有配置。

旧的 **AgentRouter 独立代理诊断** 工作流可继续保持禁用。诊断程序只被动解析已有本地配置和日志，无需为此直连地址再次请求机场订阅。

## 常见问题

- 仍显示旧地址：确认运行的是当前主分支的最新提交，旧任务重跑会使用旧版本代码。
- 账号密码登录失败：核对账号是否能在新地址的网页登录，并查看是否需要验证码或二次验证。
- HTTP `401` 表示站点拒绝了请求。查看日志中对应的登录、退出或会话确认阶段。
- 收到非 JSON 响应时，可勾选“仅验证部署”并填写 `provider=agentrouter`，查看云端访问公开接口的 HTTP 状态和响应类型。诊断只发起无需认证的请求。
- `site access verification required` 表示站点对当前执行环境返回了访问校验页。请使用站点允许运行签到的执行环境，或请站点运营方确认 GitHub Runner 的访问权限。
- 页面或接口超时：检查云端到新地址的连接和站点状态；程序不会自动改回旧域名或代理路线。

定时运行仍由原有的 `CHECKIN_SCHEDULE_ENABLED` 控制。多账号工作流显示绿色时，仍需核对每个账号的实际日志结果。
