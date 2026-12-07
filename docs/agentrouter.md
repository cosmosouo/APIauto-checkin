# AgentRouter 自动签到

AgentRouter 使用 `https://ps.air-outer.com`。脚本先检查公开接口，然后为每个账号登录、退出并重新登录，再读取新会话的用户信息和余额。运行结果会通过现有的 Telegram 配置发送。

站点登录响应中的 `checked_in` 可能在同一天的多次登录中均为 `true`。通知里的余额是站点当前返回的金额，新增额度以站点记录为准。

## 配置账号

打开仓库的 **Settings → Secrets and variables → Actions → Secrets**，按以下格式填写 `AGENTROUTER_ACCOUNTS`。

```json
[
  {
    "name": "AgentRouter 主号",
    "username": "填写网页登录账号或邮箱",
    "password": "填写网页登录密码"
  }
]
```

`email` 可以作为 `username` 的别名。尚未配置 `AGENTROUTER_ACCOUNTS` 时，工作流可以沿用 `ANYROUTER_ACCOUNTS` 中 `provider` 为 `agentrouter` 的账号密码。

## GitHub Actions

打开 **Actions → AgentRouter 自动签到 → Run workflow**。勾选 `validate_only` 会运行离线测试和公开接口诊断。取消勾选才会执行账号登录。

公开接口收到站点访问校验时，脚本会在提交登录请求前停止。实际签到可以使用站点允许访问的执行环境。仓库变量 `AGENTROUTER_RUNNER_LABEL` 可指定已注册的自托管 Runner 标签。未填写时使用 GitHub 托管 Runner。

确认实际签到能运行后，将 `AGENTROUTER_SCHEDULE_ENABLED` 设为 `true`，即可按北京时间每天 **00:00** 和 **12:00** 调度。

## 本地运行

用 `.env` 配置账号密码，再运行以下命令。

```bash
uv sync --frozen
uv run python agentrouter_signin.py --diagnose
uv run python agentrouter_signin.py
```

`--diagnose` 只访问公开接口。实际签到时可加 `--no-notify` 关闭通知。

本实现参考了公开接口诊断、直接登录与余额读取流程。[88lin/agentrouter-auto-signin](https://github.com/88lin/agentrouter-auto-signin)
