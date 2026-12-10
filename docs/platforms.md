# 多平台多账号签到

在仓库的 **Settings → Secrets and variables → Actions → Secrets** 填写相应 JSON。平台名称把一个账号绑定到一个站点，每个站点可配置多个账号，各账号使用独立的 HTTP 会话。星驰继续使用自己的工作流和 `XINGCHI_ACCOUNTS`。[星驰配置](xingchi.md)

## 内置站点

| `provider` | 域名 | 执行方式 |
| --- | --- | --- |
| `anyrouter`（省略时的默认值） | `https://anyrouter.top` | 查询 New API 当日签到状态，尚未签到时提交一次 |
| `agentrouter` | `https://ps.air-outer.com` | 原有账号密码流程登录、退出、重登并核对账号。面板令牌或 session 读取已认证账号资料 |
| `agentrouter-org` | `https://agentrouter.org` | 需要代理，当前工作流跳过此域名的账号并提示原因 |

请在 `ps.air-outer.com` 确认能登录后，为 `agentrouter` 填写该站点的凭据。`agentrouter-org` 的账号可以留在原条目中。工作流会在发出请求前跳过需要代理的域名，继续处理其他账号，并将本次运行标记为失败。资料请求可以确认账号访问，新增额度以站点的入账记录为准。[AgentRouter 账号配置](agentrouter.md)

## 账号 Secret

`ANYROUTER_ACCOUNTS` 示例包含两个同站账号、一个 AgentRouter 账号和两个自定义平台账号。保留你需要的条目，并用各站自己的凭据替换占位内容。

```json
[
  {"provider":"anyrouter","name":"主号","token":"该站点的面板个人访问令牌"},
  {"provider":"anyrouter","name":"副号","cookies":{"session":"该账号的面板会话"},"api_user":"12345"},
  {"provider":"agentrouter","name":"AgentRouter","username":"ps.air-outer.com 登录名","password":"该站点的登录密码"},
  {"provider":"my-newapi","name":"自建站","token":"自建站的面板个人访问令牌"},
  {"provider":"my-oneapi","name":"每日签到","session":"该账号的面板会话","api_user":"123"}
]
```

每个账号可选一种认证方式。面板 PAT 使用 `token` 或 `access_token`。已有会话可填 `session`，或使用兼容格式 `cookies: {"session":"…"}`。站点需要用户 ID 时一并填写 `api_user`。账号密码使用 `username` 或 `email` 搭配 `password`，适用于开放面板登录 API 的站点。原有 `AGENTROUTER_ACCOUNTS` 仍可单独使用，也可和 `ANYROUTER_ACCOUNTS` 共存。每个账号填写一次即可。

## 自定义站点 Secret

`PROVIDERS` 是从站点名称到站点配置的 JSON 对象。内置站点可直接使用，自定义站点需填写签发该账号凭据的 HTTPS 地址。可用新名称为其他域名建立独立配置。

```json
{
  "my-newapi": {"domain":"https://newapi.example.com","kind":"newapi"},
  "my-oneapi": {
    "domain":"https://oneapi.example.com",
    "kind":"oneapi",
    "sign_in_path":"/api/user/sign_in",
    "token_scheme":"raw"
  }
}
```

- `newapi` 是自定义站点默认模式。按新版 New API 协议对 `/api/user/checkin` 先 GET 后 POST。已签到时跳过，提交结果不明确时只回查一次。站点需开启签到，面板令牌需拥有该站点要求的签到读写权限。
- `oneapi` 适用于**另行实现了签到接口的分支**。将 `sign_in_path` 设为该站点公布的 POST 路径，默认示例为 `/api/user/sign_in`。接受 JSON 业务字段 `success: true`、`code: 0` 或 `ret: 1`。One API 原版没有内置每日签到端点，返回 404 的站点会报告失败。
- `profile` 搭配 `sign_in_path: null` 适用于明确说明“访问账号资料即可计入”的站点。程序读取 `/api/user/self` 并核对用户标识，只报告已确认的访问。
- `user_info_path`、`login_api_path`、`api_user_key` 可分别指定资料接口、账号密码登录 API 和用户 ID 请求头。默认值为 `/api/user/self`、`/api/user/login`、`New-API-User`。`token_scheme` 可选 `bearer` 和 `raw`，One API 模式默认原始令牌，其余默认 Bearer。所有接口路径均相对于所配置的站点。

## 运行和通知

在默认分支启用 GitHub Actions 后，**多平台自动签到** 每天在北京时间 00:00 和 12:00 调度。手动运行默认勾选 `validate_only`，运行模拟接口测试及 AgentRouter 公开接口诊断。取消勾选后会处理真实账号。结果按账号输出，任一账号失败会使本次运行标为失败。

仓库 Variables 中的 `MULTI_CHECKIN_SCHEDULE_ENABLED=false` 可暂停多平台定时任务，`AGENTROUTER_SCHEDULE_ENABLED=false` 可仅暂停内置 AgentRouter 的定时任务。工作流默认使用 `ubuntu-latest`，可用 `MULTI_CHECKIN_RUNNER_LABEL` 选择受信任的自托管执行机。所有运行账号的 Secrets 都会提供给选定的机器。

配置 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID` 后会推送汇总。也可在本地 `.env` 中填写同名配置，并执行以下命令。[Telegram 说明](telegram.md)

```bash
uv sync --frozen
uv run python platform_checkin.py --no-notify
```

New API 的签到状态和奖励解析采用参考项目的 `utils/newapi.py`，沿用仓库 BSD-2-Clause 许可证。协议与部署资料见以下来源。[参考项目](https://github.com/millylee/anyrouter-check-in/tree/825bddd50f242f8f32f3d3bf1dbb597ed4ddb138) · [New API 签到控制器](https://github.com/QuantumNous/new-api/blob/6e40d9a639ff048ac4e0ac6634b724a8c16215cb/controller/checkin.go) · [One API 路由](https://github.com/songquanpeng/one-api/blob/8df4a2670b98266bd287c698243fff327d9748cf/router/api.go) · [许可证](../LICENSE)
