# AgentRouter 独立代理

AgentRouter 使用单独的代理，浏览器登录、WAF cookies 和后续 `/api/user/self` 请求都沿用这一路由。其他默认直连的平台不受影响，星驰仍在独立任务中运行。

## GitHub 云端配置

云端专用代理默认暂停；只有仓库 Actions Variable `AGENTROUTER_PROXY_ENABLED` 明确设为 `true` 才会启用。设置为 `false` 或不设置时，不拉取专用订阅、不使用专用代理、不登录 AgentRouter，也不回退直连。其他平台和 Telegram 通知继续运行。仅更新 Secret 不会自动恢复。

如果服务商出现“订阅安全风险拦截”并重置订阅，请保持暂停，按照服务商要求使用推荐客户端、重新导入最新订阅；旧订阅已失效。先向服务商确认是否允许 Mihomo 在 GitHub 云端自动拉取，未获允许时不要恢复，也不要通过更换请求标识伪装成推荐客户端。可以改用服务商明确允许、且云端可访问的 HTTP(S) 代理。

1. 打开仓库 **Settings → Secrets and variables → Actions → New repository secret**。
2. 按你已有的代理类型，添加下列一项。不要把代理密码或订阅链接贴到 Issues 或公开日志。

| Secret 名称 | 填写内容 |
| --- | --- |
| `AGENTROUTER_PROXY_SUBSCRIPTION_URL` | Clash/Mihomo YAML 订阅链接，需要包含可访问 AgentRouter 的节点。普通 Base64 节点列表、`ss://`、`vmess://` 等单节点链接不能直接使用。 |
| `AGENTROUTER_PROXY_URL` | GitHub 运行器可访问的 HTTP(S) 代理，例如 `http://proxy.example.com:7890` 或 `http://username:password@proxy.example.com:7890`。用户名密码中的 `@`、`:` 等特殊字符需做 URL 编码。 |

两项都存在时，优先使用 `AGENTROUTER_PROXY_URL`，不会再启动订阅代理。此入口不支持 SOCKS 代理；如手头只有 SOCKS 节点，请通过 Clash/Mihomo 订阅方式接入。

`ANYROUTER_ACCOUNTS` 中的 AgentRouter 账号继续使用 `"provider": "agentrouter"`。无需额外填写 `PROVIDERS`；旧配置中的 `"use_proxy": false` 会自动覆盖为专用代理模式。不会读取共享的 `CHECKIN_PROXY_URL` 作为后备。

3. 确认服务商允许相应使用方式后，在 **Settings → Secrets and variables → Actions → Variables** 设置 `AGENTROUTER_PROXY_ENABLED=true`。未确认时保持 `false`。
4. 打开 **Actions → AnyRouter 自动签到 → Run workflow**，保持“仅验证部署”未勾选；进入本次运行，打开 **checkin → 配置 AgentRouter 独立代理**，再查看 **执行签到** 中 AgentRouter 的账号结果。

订阅模式会创建独立的 Mihomo 实例，监听云端运行器的 `127.0.0.1:7891`，先通过代理检查 `https://agentrouter.org/api/status`，检查通过后才写入专用代理地址。任务结束时停止该实例。直接代理地址模式在实际登录和接口请求时检验连接。

## 本地运行

在项目 `.env` 中设置已运行的 HTTP 代理：

```dotenv
AGENTROUTER_PROXY_URL=http://127.0.0.1:7890
```

本地 Python 程序不会自动启动订阅代理。云端 Secret 中不能填写你电脑的 `127.0.0.1`；该地址在云端指向 GitHub 运行器本身。订阅方式启动的云端本地代理不受此限制。

## 常见提示

- “已有订阅文件是网页 HTML”：已有文件可能是服务商安全拦截、登录或验证页，不能仅凭 HTTP 200 和 HTML 认定链接错误。先停止自动拉取并联系服务商；若订阅已重置，旧链接已失效。
- **AgentRouter 独立代理诊断** 已改为被动检查，只解析配置格式与已有本地日志，不请求订阅或目标站点、不启动代理、不执行签到。`--explain-only` 及默认模式均如此；输出不包含订阅内容、节点名称或密钥。发生安全拦截后，可将该工作流保持禁用，不应通过反复运行来测试旧订阅。
- `AGENTROUTER_PROXY_URL is required`：未提供专用代理，或订阅启动/连通性检查失败。检查两个专用 Secret 是否至少填写一项。
- `must be a valid HTTP(S) proxy URL`：代理地址格式错误，或把订阅链接当作代理地址填写。
- “启动或目标站点连通性检查失败”：订阅可能失效、返回的内容不是 Clash/Mihomo YAML，或节点无法访问 AgentRouter。先在自己的代理客户端验证订阅和目标站点。
- 已启用代理但登录仍超时：确认该出口能打开 AgentRouter 的登录页；站点风控或节点线路问题仍可能导致失败。
- 工作流显示绿色：仍需查看 AgentRouter 的账号日志。现有多账号任务在至少一个账号成功时可能返回成功，绿色不代表每个站点都成功。

专用代理缺失时只将 AgentRouter 账号标记为失败，不会回退直连，也不会阻止后续账号签到。自动定时运行仍由仓库原有的 `CHECKIN_SCHEDULE_ENABLED` 变量控制，新增代理配置不会改变此开关。
