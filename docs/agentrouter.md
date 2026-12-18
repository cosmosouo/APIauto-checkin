# AgentRouter 自动签到

AgentRouter 提供两个内置入口：
- `agentrouter`：直连 `https://ps.air-outer.com`，无需配置代理。使用账号密码时，脚本先检查公开接口，然后登录、退出并重新登录，再读取新会话的用户信息和余额。
- `agentrouter-org`：对应 `https://agentrouter.org`，默认启用代理（`use_proxy=true`）。在仓库 Secrets 中配置 `SOFTETHER_VPN_CONFIG`、`PROXY_MIHOMO_CONFIG`、`PROXY_SUBSCRIPTION_URL` 或 `PROXY_SHARE_LINKS`（或本地设置 `CHECKIN_PROXY_URL`）后即可自动通过代理签到；未配置代理时会在发出请求前跳过并提示原因。支持令牌、session 与账号密码（账号密码同样走退出重登确认流程）。FlClash 的 `obfs` 节点使用 `PROXY_MIHOMO_CONFIG`，无需开放订阅下载。

站点登录响应中的 `checked_in` 可能在同一天的多次登录中均为 `true`。通知里的余额是站点当前返回的金额，新增额度以站点记录为准。运行结果会通过仓库中已配置的全部通知渠道发送，并在 `checkin_logs/checkin-report.md` / `checkin-report.json` 导出明细日志（GitHub Actions 会自动上传 Artifact）。

## 配置账号

推荐直接配置仓库专用 Secret **`AGENTROUTER_ORG_ACCOUNTS`**（`https://agentrouter.org`）或 **`AGENTROUTER_ACCOUNTS`**（`https://ps.air-outer.com`），也可将账号写入 `ANYROUTER_ACCOUNTS` 并指定 `"provider"`。

```json
[
  {
    "name": "AgentRouter Org 主号",
    "token": "填写 https://agentrouter.org 面板个人访问令牌"
  }
]
```

账号密码格式（`username` 或 `email` 均可）：

```json
[
  {
    "name": "AgentRouter Org 主号",
    "username": "填写网页登录账号或邮箱",
    "password": "填写网页登录密码"
  }
]
```

`email` 可以作为 `username` 的别名。若将账号放在 `ANYROUTER_ACCOUNTS` 中，请为该项填写 `"provider":"agentrouter"`（直连面板）或 `"provider":"agentrouter-org"`（代理面板）。[多平台配置与代理说明](platforms.md)

## GitHub Actions

- 定时任务按北京时间每天 **00:00** 与 **12:00**（UTC `0 4,16 * * *`）自动执行。
- 打开 **Actions → 多平台自动签到 → Run workflow**。勾选 `validate_only` 会运行离线测试、AgentRouter 公开接口诊断与目标站点公开接口诊断。取消勾选会执行真实账号任务。
- 若访问 `agentrouter.org` 或 `ps.air-outer.com` 遇到 WAF Cookie 校验，可开启仓库变量 `WAF_BYPASS_ENABLED=true`：默认使用内置 HTTP 求解 `acw_sc__v2`（无需许可证），配置 `CLOAKBROWSER_LICENSE_KEY` 时额外启用 CloakBrowser 回退；也可在 `PROVIDERS` 中为对应站点设置 `"bypass_method":"waf_cookies"`。
- `AGENTROUTER_SCHEDULE_ENABLED=false` 可暂停内置 AgentRouter 站点（`agentrouter` / `agentrouter-org`）的定时任务，`MULTI_CHECKIN_SCHEDULE_ENABLED=false` 可暂停整个多平台任务。

## 本地运行

在 `.env` 中填写账号配置，然后运行以下命令。最后一条会执行已配置的多平台账号。

```bash
uv sync --frozen
uv run python agentrouter_signin.py --diagnose
uv run python platform_checkin.py
```

`--diagnose` 只访问公开接口。实际签到时可加 `--no-notify` 关闭通知。

本实现参考了公开接口诊断、直接登录与余额读取流程。[88lin/agentrouter-auto-signin](https://github.com/88lin/agentrouter-auto-signin)
