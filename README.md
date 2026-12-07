# APIauto-checkin

星驰和 AgentRouter 自动签到，支持多账号和 Telegram 通知。

## 星驰 GitHub Actions

1. 在仓库的 **Settings → Secrets and variables → Actions** 中配置 `XINGCHI_ACCOUNTS` 和 `XINGCHI_STATE_KEY`。[星驰配置说明](docs/xingchi.md)
2. 如需 Telegram 通知，配置 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`。[Telegram 配置说明](docs/telegram.md)
3. 在 **Actions → 星驰自动签到 → Run workflow** 手动运行。勾选 `validate_only` 可仅运行离线测试。[查看签到工作流](https://github.com/cosmosouo/APIauto-checkin/actions/workflows/checkin.yml)

星驰按北京时间每天 **00:00** 和 **12:00** 调度。仓库变量 `CHECKIN_SCHEDULE_ENABLED` 设为 `true` 启用定时运行，设为 `false` 暂停。

## AgentRouter

在 **Actions → AgentRouter 自动签到** 可单独验证或运行 AgentRouter。账号配置、连接诊断和定时开关见部署说明。[AgentRouter 配置说明](docs/agentrouter.md)

## 本地运行星驰

参考 `.env.example` 将星驰账号配置填入 `.env`，再运行以下命令。

```bash
uv sync --frozen
uv run python xingchi_checkin.py
```

使用 `uv run python xingchi_checkin.py --query --no-notify` 可以查询签到状态并关闭通知。[会话与本地运行说明](docs/xingchi.md)

项目源自 [millylee/anyrouter-check-in](https://github.com/millylee/anyrouter-check-in)，按仓库中的许可证分发。[许可证](LICENSE)
