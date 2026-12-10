# APIauto-checkin

星驰、AgentRouter、AnyRouter 和提供签到接口的 New API、One API 站点自动签到，支持每站多个账号和 Telegram 汇总通知。

## 星驰 GitHub Actions

1. 在仓库的 **Settings → Secrets and variables → Actions** 中配置 `XINGCHI_ACCOUNTS` 和 `XINGCHI_STATE_KEY`。[星驰配置说明](docs/xingchi.md)
2. 如需 Telegram 通知，配置 `TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`。[Telegram 配置说明](docs/telegram.md)
3. 在 **Actions → 星驰自动签到 → Run workflow** 手动运行。勾选 `validate_only` 可仅运行离线测试。[查看签到工作流](https://github.com/cosmosouo/APIauto-checkin/actions/workflows/checkin.yml)

星驰按北京时间每天 **00:00** 和 **12:00** 调度。仓库变量 `CHECKIN_SCHEDULE_ENABLED` 设为 `true` 启用定时运行，设为 `false` 暂停。

## AgentRouter、New API 和 One API

AgentRouter 直连 `https://ps.air-outer.com`。在 **Settings → Secrets and variables → Actions → Secrets** 中，将该站点的账号填写到 `AGENTROUTER_ACCOUNTS`，或在 `ANYROUTER_ACCOUNTS` 中为该账号指定 `"provider":"agentrouter"`。`agentrouter-org` 对应需要代理的 `agentrouter.org`，当前工作流会跳过该站点。其他自定义站点通过 `PROVIDERS` 配置。[多平台配置与示例](docs/platforms.md) · [AgentRouter 账号配置](docs/agentrouter.md)

在 **Actions → 多平台自动签到 → Run workflow** 勾选 `validate_only` 可运行离线测试和公开接口诊断，取消勾选会执行账号任务。定时按北京时间每天 00:00 和 12:00 调度。

## 本地运行星驰

参考 `.env.example` 将星驰账号配置填入 `.env`，再运行以下命令。

```bash
uv sync --frozen
uv run python xingchi_checkin.py
```

使用 `uv run python xingchi_checkin.py --query --no-notify` 可以查询签到状态并关闭通知。[会话与本地运行说明](docs/xingchi.md)

项目源自 [millylee/anyrouter-check-in](https://github.com/millylee/anyrouter-check-in)，按仓库中的许可证分发。[许可证](LICENSE)
