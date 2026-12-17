# 多平台多账号签到

在仓库的 **Settings → Secrets and variables → Actions → Secrets** 填写相应 JSON。平台名称把一个账号绑定到一个站点，每个站点可配置多个账号，各账号使用独立的 HTTP 会话。星驰继续使用自己的工作流和 `XINGCHI_ACCOUNTS`。[星驰配置](xingchi.md)

## 内置站点

| `provider` | 域名 | 默认代理 | 执行方式 |
| --- | --- | --- | --- |
| `anyrouter`（省略时的默认值） | `https://anyrouter.top` | 否 | 查询 New API 当日签到状态，尚未签到时提交一次 |
| `agentrouter` | `https://ps.air-outer.com` | 否 | 原有账号密码流程登录、退出、重登并核对账号；令牌或 session 读取已认证账号资料 |
| `agentrouter-org` | `https://agentrouter.org` | 是 | 通过代理访问站点并读取账号资料（支持令牌、session 或账号密码）；未配置代理时跳过并报错 |

请在 `ps.air-outer.com` 确认能登录后，为 `agentrouter` 填写该站点的凭据。`agentrouter-org` 绑定 `agentrouter.org`，配置任意代理 Secret 后即可正常执行；若未配置代理，工作流会在发出请求前跳过该站点并继续处理其余账号。[AgentRouter 账号配置](agentrouter.md)

## 账号 Secret

`ANYROUTER_ACCOUNTS` 示例包含多站多账号和不同认证方式。保留你需要的条目，并用各站自己的凭据替换占位内容。

```json
[
  {"provider":"anyrouter","name":"主号 PAT","token":"该站点的面板个人访问令牌"},
  {"provider":"anyrouter","name":"副号刷新会话","cookies":{"new_api_refresh":"sid.secret"}},
  {"provider":"anyrouter","name":"旧版会话","cookies":{"session":"该账号的面板会话"},"api_user":"12345"},
  {"provider":"agentrouter","name":"AgentRouter","username":"ps.air-outer.com 登录名","password":"该站点的登录密码"},
  {"provider":"agentrouter-org","name":"AgentRouter Org","cookies":{"session":"该账号的面板会话"},"api_user":"12345"},
  {"provider":"my-newapi","name":"自建站","token":"自建站的面板个人访问令牌"},
  {"provider":"my-oneapi","name":"每日签到","session":"该账号的面板会话","api_user":"123"}
]
```

每个账号按优先级选取认证方式：
1. **面板访问令牌（推荐）**：填写 `token` 或 `access_token`。New API 站点走 `Authorization: Bearer`，无需且会自动省略 `New-API-User` 请求头。
2. **New API v1.0 刷新 Cookie**：填写 `new_api_refresh`，或在 `cookies`（JSON 对象或 Cookie 字符串）中包含 `new_api_refresh`。脚本会先调用 `POST /api/user/auth/refresh` 换取短期 Bearer 令牌，刷新失败即停止签到；可省略 `api_user`。注意服务端可能在刷新时轮换 Cookie，定时任务仍建议优先使用专用 PAT。
3. **旧版会话 Cookie**：填写 `session` 或 `cookies: {"session":"…"}`，站点需要用户 ID 时一并填写 `api_user`。
4. **账号密码 API 登录**：填写 `username` 或 `email` 搭配 `password`，同时兼容 New API v1.0（返回 `data.access_token` + `data.user.id` 或 `new_api_refresh` Cookie）与旧版面板（返回 `data.id` + `session` Cookie）。

原有 `AGENTROUTER_ACCOUNTS` 仍可单独使用，也可和 `ANYROUTER_ACCOUNTS` 共存。重复账号会自动去重。

## 自定义站点 Secret

`PROVIDERS` 是从站点名称到站点配置的 JSON 对象。内置站点可直接使用，也可覆写非域名字段（如 `use_proxy`、`bypass_method`）；自定义站点需填写签发该账号凭据的 HTTPS 地址。

```json
{
  "my-newapi": {"domain":"https://newapi.example.com","kind":"newapi"},
  "my-oneapi": {
    "domain":"https://oneapi.example.com",
    "kind":"oneapi",
    "sign_in_path":"/api/user/sign_in",
    "token_scheme":"raw"
  },
  "anyrouter": {
    "bypass_method":"waf_cookies"
  }
}
```

- `newapi` 是自定义站点默认模式。按新版 New API 协议对 `/api/user/checkin` 先 GET 后 POST。已签到时跳过，提交结果不明确时只回查一次。站点需开启签到，面板令牌需拥有该站点要求的签到读写权限。
- `oneapi` 适用于**另行实现了签到接口的分支**。将 `sign_in_path` 设为该站点公布的 POST 路径，默认示例为 `/api/user/sign_in`。接受 JSON 业务字段 `success: true`、`code: 0` 或 `ret: 1`。One API 原版没有内置每日签到端点，返回 404 的站点会报告失败。
- `profile` 搭配 `sign_in_path: null` 适用于明确说明“访问账号资料即可计入”的站点。程序读取 `/api/user/self` 并核对用户标识，只报告已确认的访问。
- `user_info_path`、`login_api_path`、`login_path`、`api_user_key` 可分别指定资料接口、密码登录 API、浏览器过 WAF 的登录页路径与用户 ID 请求头。默认值为 `/api/user/self`、`/api/user/login`、`/login`（内置 `anyrouter` 为 `/sign-in`）、`New-API-User`。`token_scheme` 可选 `bearer` 和 `raw`，One API 模式默认原始令牌，其余默认 Bearer。
- `use_proxy`（布尔值，默认 `false`，`agentrouter-org` 默认 `true`）：设为 `true` 时，该站点请求和可选 WAF 浏览器均通过 `CHECKIN_PROXY_URL` 转发；未配置代理时跳过该站点并报错，不会静默直连。
- `bypass_method` 与 `waf_cookie_names`：设为 `"waf_cookies"` 时按需启动可选 CloakBrowser 获取 WAF Cookie。内置 `anyrouter` 默认 Cookie 列表为 `["acw_tc", "cdn_sec_tc", "acw_sc__v2"]`，`agentrouter-org` 为 `["acw_tc"]`；自定义站点需显式提供 `waf_cookie_names`。

## 代理配置（可选）

多平台工作流通过 `scripts/setup_proxy.sh` 统一管理本地代理，按优先级单选第一个非空 Secret，不会静默降级，且只注入 `CHECKIN_PROXY_URL`（不污染全局 `HTTP_PROXY`）：

1. `SOFTETHER_VPN_CONFIG`：SoftEther 导出的完整 `.vpn` 原文（保留认证信息，Linux x86_64 runner 自动在独立 network namespace 中建立 fail-closed 隧道与本地 HTTP 代理）。
2. `PROXY_SUBSCRIPTION_URL`：Clash/Mihomo 订阅链接，由 `mihomo` 自动测速选节点。
3. `PROXY_SHARE_LINKS`：一行一个节点分享链接（支持 `vless://`、`vmess://`、`trojan://`、`ss://`、`hy2://`、`hysteria2://`、`socks://`、`socks4://`、`socks4a://`、`socks5://`、`http://`、`https://`），由 `sing-box` 放入 `urltest` 组自动测速选节点。
4. 本地运行时可直接设置 `CHECKIN_PROXY_URL=http://127.0.0.1:7890`。

任务结束时工作流会执行 `scripts/stop_proxy.sh` 清理代理进程与网络资源。

## 可选 CloakBrowser WAF 绕过（按需启用）

`cloakbrowser` 作为可选依赖声明在 `pyproject.toml` 的 `[project.optional-dependencies].waf` 中，**默认不安装**，保证星驰和无 WAF 站点轻量运行。

遇到 ESA/Tengine WAF 返回 `200 HTML` 拦截页时，有两种开启方式：
- **方式一（仓库变量全局开启内置站点）**：在 **Settings → Secrets and variables → Actions → Variables** 中添加 `WAF_BYPASS_ENABLED=true`，内置 `anyrouter` 与 `agentrouter-org` 会自动启用 `waf_cookies`，工作流会自动按需安装 `--extra waf` 与缓存 CloakBrowser。
- **方式二（按站点配置）**：在 `PROVIDERS` Secret 中给目标站点加上 `"bypass_method":"waf_cookies"`（自定义站点同时提供 `waf_cookie_names`），工作流会自动检测并按需安装 CloakBrowser。

## 运行和通知

在默认分支启用 GitHub Actions 后，**多平台自动签到** 每天在北京时间 00:00 和 12:00 调度。手动运行默认勾选 `validate_only`，运行模拟接口测试及 AgentRouter 公开接口诊断。取消勾选后会处理真实账号。结果按账号输出，任一账号失败会使本次运行标为失败。

仓库 Variables 中的 `MULTI_CHECKIN_SCHEDULE_ENABLED=false` 可暂停多平台定时任务，`AGENTROUTER_SCHEDULE_ENABLED=false` 可仅暂停内置 AgentRouter 的定时任务。工作流默认使用 `ubuntu-latest`，可用 `MULTI_CHECKIN_RUNNER_LABEL` 选择受信任的自托管执行机。

多平台签到支持全部 9 种通知渠道（Telegram、SMTP 邮件、PushPlus、Server 酱、钉钉、飞书、企业微信、Gotify、Bark），并在 GitHub Actions 中自动附带本次运行详情链接；Telegram 超长消息会自动安全分段。[Telegram 说明](telegram.md)

```bash
uv sync --frozen
uv run python platform_checkin.py --no-notify
```

New API 的签到、刷新协议及三层代理脚本同步自参考项目，沿用仓库 BSD-2-Clause 许可证。[参考项目](https://github.com/millylee/anyrouter-check-in/tree/3b4dfc6bbd701d3e23054c7aeae381215beab508) · [New API 签到控制器](https://github.com/QuantumNous/new-api/blob/6e40d9a639ff048ac4e0ac6634b724a8c16215cb/controller/checkin.go) · [One API 路由](https://github.com/songquanpeng/one-api/blob/8df4a2670b98266bd287c698243fff327d9748cf/router/api.go) · [许可证](../LICENSE)
