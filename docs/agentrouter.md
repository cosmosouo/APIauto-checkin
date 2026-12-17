# AgentRouter 自动签到

AgentRouter 提供两个内置入口：
- `agentrouter`：直连 `https://ps.air-outer.com`，无需配置代理。使用账号密码时，脚本先检查公开接口，然后登录、退出并重新登录，再读取新会话的用户信息和余额。
- `agentrouter-org`：对应 `https://agentrouter.org`，默认启用代理（`use_proxy=true`）。在仓库 Secrets 中配置 `SOFTETHER_VPN_CONFIG`、`PROXY_SUBSCRIPTION_URL` 或 `PROXY_SHARE_LINKS`（或本地设置 `CHECKIN_PROXY_URL`）后即可自动通过代理签到；未配置代理时会在发出请求前跳过并提示原因。

站点登录响应中的 `checked_in` 可能在同一天的多次登录中均为 `true`。通知里的余额是站点当前返回的金额，新增额度以站点记录为准。运行结果会通过仓库中已配置的全部通知渠道发送。

## 配置账号

在 `https://ps.air-outer.com` 确认账号可以登录，然后打开仓库的 **Settings → Secrets and variables → Actions → Secrets**，按以下格式填写 `AGENTROUTER_ACCOUNTS`。

```json
[
  {
    "name": "AgentRouter 主号",
    "username": "填写网页登录账号或邮箱",
    "password": "填写网页登录密码"
  }
]
```

`email` 可以作为 `username` 的别名。如果将账号放在 `ANYROUTER_ACCOUNTS` 中，请为该项填写 `"provider":"agentrouter"`（直连面板）或 `"provider":"agentrouter-org"`（代理面板）。两个 Secret 任选其一。[多平台配置与代理说明](platforms.md)

## GitHub Actions

打开 **Actions → 多平台自动签到 → Run workflow**。勾选 `validate_only` 会运行离线测试和公开接口诊断。展开「诊断 AgentRouter 公开接口」步骤可查看执行机访问 `ps.air-outer.com` 的结果。取消勾选会执行配置的账号。

公开接口收到站点访问校验时，原有 AgentRouter 账号密码流程会在提交登录前停止。若访问 `agentrouter.org` 遇到 WAF Cookie 校验，可按需开启 `WAF_BYPASS_ENABLED=true` 或在 `PROVIDERS` 中为 `agentrouter-org` 设置 `"bypass_method":"waf_cookies"`。

已配置的账号按北京时间每天 **00:00** 和 **12:00** 调度。`AGENTROUTER_SCHEDULE_ENABLED=false` 暂停内置 AgentRouter 的定时执行，`MULTI_CHECKIN_SCHEDULE_ENABLED=false` 暂停整个多平台任务。手动运行仍然可用。

## 本地运行

在 `.env` 中填写账号配置，然后运行以下命令。最后一条会执行已配置的多平台账号。

```bash
uv sync --frozen
uv run python agentrouter_signin.py --diagnose
uv run python platform_checkin.py
```

`--diagnose` 只访问公开接口。实际签到时可加 `--no-notify` 关闭通知。

本实现参考了公开接口诊断、直接登录与余额读取流程。[88lin/agentrouter-auto-signin](https://github.com/88lin/agentrouter-auto-signin)
