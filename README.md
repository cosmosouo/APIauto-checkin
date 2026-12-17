# APIauto-checkin

星驰、AgentRouter、AnyRouter 和提供签到接口的 New API、One API 站点自动签到，支持每站多账号、按需代理与可选 WAF 绕过，以及 9 种渠道的汇总通知。

## 星驰 GitHub Actions

1. 在仓库的 **Settings → Secrets and variables → Actions** 中配置 `XINGCHI_ACCOUNTS` 和 `XINGCHI_STATE_KEY`。[星驰配置说明](docs/xingchi.md)
2. 如需通知，配置任意支持的通知渠道 Secret（如 `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`、邮箱、钉钉、飞书、企微、PushPlus、Server 酱、Gotify、Bark）。[Telegram 配置说明](docs/telegram.md)
3. 在 **Actions → 星驰自动签到 → Run workflow** 手动运行。勾选 `validate_only` 可仅运行离线测试。[查看签到工作流](https://github.com/cosmosouo/APIauto-checkin/actions/workflows/checkin.yml)

星驰按北京时间每天 **00:00** 和 **12:00** 调度。仓库变量 `CHECKIN_SCHEDULE_ENABLED` 设为 `true` 启用定时运行，设为 `false` 暂停。

## AgentRouter、New API 和 One API

- `anyrouter` 默认对接 New API v1.0（`/api/user/checkin`），支持面板访问令牌 `token`、`new_api_refresh` 刷新 Cookie 换短期 Bearer 令牌、旧版 `session` 以及 New API v1.0 / 旧版账号密码登录。
- `agentrouter` 直连 `https://ps.air-outer.com`；`agentrouter-org` 对应 `https://agentrouter.org`（默认启用代理），在仓库 Secrets 中任选配置 `SOFTETHER_VPN_CONFIG`、`PROXY_SUBSCRIPTION_URL` 或 `PROXY_SHARE_LINKS` 即可自动建立本地代理通道执行。
- 如站点触发 ESA/Tengine WAF 返回 HTML，可按需开启可选 `waf` 扩展依赖（CloakBrowser），在仓库变量中设 `WAF_BYPASS_ENABLED=true` 或在 `PROVIDERS` 中为指定站点配置 `"bypass_method":"waf_cookies"`；未启用时保持零浏览器依赖快速运行。
- [多平台配置、代理与 WAF 说明](docs/platforms.md) · [AgentRouter 账号配置](docs/agentrouter.md)

在 **Actions → 多平台自动签到 → Run workflow** 勾选 `validate_only` 可运行离线测试和公开接口诊断，取消勾选会执行账号任务。定时按北京时间每天 00:00 和 12:00 调度。

## 本地运行

参考 `.env.example` 将账号配置填入 `.env`，再运行以下命令：

```bash
uv sync --frozen
uv run python xingchi_checkin.py
uv run python platform_checkin.py
```

如需本地启用可选 CloakBrowser WAF 绕过：

```bash
uv sync --frozen --extra waf
uv run --extra waf python -m cloakbrowser install
uv run --extra waf python platform_checkin.py
```

使用 `uv run python xingchi_checkin.py --query --no-notify` 可以查询星驰签到状态并关闭通知。[会话与本地运行说明](docs/xingchi.md)

项目源自 [millylee/anyrouter-check-in](https://github.com/millylee/anyrouter-check-in)，按仓库中的许可证分发。[许可证](LICENSE)
