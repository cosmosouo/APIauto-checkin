# AgentRouter 直连配置

AgentRouter 当前使用 [https://ps.air-outer.com](https://ps.air-outer.com)。浏览器登录和 `/api/user/self` 请求均直接连接此地址，无需机场订阅或独立代理。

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

如果已配置账号密码，无需重新保存。账号密码登录会自动获取新地址上的 session 与用户 ID。手动 Cookie 模式需使用新地址对应的有效会话。

旧 `PROVIDERS` 中 AgentRouter 的域名、代理和 WAF Cookie 设置会自动迁移到新地址和直连方式，无需覆盖包含其他平台的 `PROVIDERS` Secret。自定义的登录路径、用户信息路径和用户标识请求头仍沿用已有设置。

打开 **Actions → AnyRouter 自动签到 → Run workflow**，保持“仅验证部署”未勾选。在 **checkin → 执行签到** 中核对：

- 站点地址为 `https://ps.air-outer.com`。
- 浏览器代理状态为 `disabled`。
- 登录通过 `/api/user/self` 验证后，程序继续查询用户信息并判断签到结果。

## 旧代理配置

工作流不再读取 `AGENTROUTER_PROXY_SUBSCRIPTION_URL` 或 `AGENTROUTER_PROXY_URL`，也不启动 AgentRouter 的 Mihomo 实例。旧 `AGENTROUTER_PROXY_ENABLED` 开关不再控制 AgentRouter 是否登录，保持 `false` 即可。

AgentRouter 同样不会使用共享的 `CHECKIN_PROXY_URL` 或环境中的 HTTP(S) 代理。其他显式启用代理的平台仍沿用自己的配置。Telegram 和星驰保持各自原有配置。

旧的 **AgentRouter 独立代理诊断** 工作流可继续保持禁用。诊断程序只被动解析已有本地配置和日志，无需为此直连地址再次请求机场订阅。

## 常见问题

- 仍显示旧地址：确认运行的是当前主分支的最新提交，旧任务重跑会使用旧版本代码。
- 账号密码登录失败：核对账号是否能在新地址的网页登录，并查看是否需要验证码或二次验证。
- HTTP 401：当前会话未被服务端接受；账号密码模式会获取新会话，手动 Cookie 模式需要更新新地址上的 Cookie 和用户 ID。
- 页面或接口超时：检查云端到新地址的连接和站点状态；程序不会自动改回旧域名或代理路线。

定时运行仍由原有的 `CHECKIN_SCHEDULE_ENABLED` 控制。多账号工作流显示绿色时，仍需核对每个账号的实际日志结果。
