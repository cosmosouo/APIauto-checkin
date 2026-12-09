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

`email` 可以作为 `username` 的别名。多平台工作流也会处理 `ANYROUTER_ACCOUNTS` 中 `provider` 为 `agentrouter` 的账号。参考项目使用 `agentrouter.org`；该域名签发的凭据应填写在 `ANYROUTER_ACCOUNTS` 的 `agentrouter-org` 条目中。每条记录绑定一个域名。[多平台配置](platforms.md)

## GitHub Actions

打开 **Actions → 多平台自动签到 → Run workflow**。勾选 `validate_only` 会运行离线测试和公开接口诊断。取消勾选会执行配置的账号。

公开接口收到站点访问校验时，原有 AgentRouter 账号密码流程会在提交登录前停止。多平台工作流默认使用 GitHub 托管 Runner。要为其指定自托管机器，可将相应标签填入 `MULTI_CHECKIN_RUNNER_LABEL`。

已配置的账号按北京时间每天 **00:00** 和 **12:00** 调度。`AGENTROUTER_SCHEDULE_ENABLED=false` 暂停两个内置 AgentRouter 入口的定时执行；`MULTI_CHECKIN_SCHEDULE_ENABLED=false` 暂停整个多平台任务。手动运行仍然可用。

## 本地运行

用 `.env` 配置账号密码，再运行以下命令。

```bash
uv sync --frozen
uv run python agentrouter_signin.py --diagnose
uv run python agentrouter_signin.py
```

`--diagnose` 只访问公开接口。实际签到时可加 `--no-notify` 关闭通知。

本实现参考了公开接口诊断、直接登录与余额读取流程。[88lin/agentrouter-auto-signin](https://github.com/88lin/agentrouter-auto-signin)
