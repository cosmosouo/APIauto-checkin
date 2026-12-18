#!/usr/bin/env bash
# 通过 mihomo 拉取订阅、启动本地代理并探测可用节点。
# 环境变量:
#   PROXY_SUBSCRIPTION_URL  订阅链接；PROXY_MIHOMO_CONFIG  本地 proxies YAML（二选一）
#   PROXY_TEST_URL          探测目标，默认 https://www.google.com/generate_204
#   PROXY_REQUIRED          true 时探测失败则退出 1
#   PROXY_PORT              本地 mixed-port，默认 7890

set -euo pipefail

if [[ -z "${PROXY_SUBSCRIPTION_URL:-}" && -z "${PROXY_MIHOMO_CONFIG:-}" ]]; then
	echo "[INFO] Mihomo subscription/config not set, skip proxy setup"
	exit 0
fi

PROXY_DIR="${RUNNER_TEMP:-/tmp}/checkin-proxy"
PROXY_PORT="${PROXY_PORT:-7890}"
PROXY_TEST_URL="${PROXY_TEST_URL:-https://www.google.com/generate_204}"
MIHOMO_VERSION="${MIHOMO_VERSION:-v1.19.0}"
PROXY_REQUIRED="${PROXY_REQUIRED:-false}"

mkdir -p "${PROXY_DIR}"
cd "${PROXY_DIR}"

echo "[INFO] Downloading mihomo ${MIHOMO_VERSION}..."
ARCHIVE="mihomo-linux-amd64-${MIHOMO_VERSION}.gz"
if ! curl --retry 3 --retry-delay 5 --retry-all-errors -fsSL -o "${ARCHIVE}" \
	"https://github.com/MetaCubeX/mihomo/releases/download/${MIHOMO_VERSION}/${ARCHIVE}"; then
	echo "[WARN] Failed to download mihomo ${MIHOMO_VERSION}, skip proxy setup"
	if [[ "${PROXY_REQUIRED}" == "true" ]]; then
		exit 1
	fi
	exit 0
fi
gunzip -f "${ARCHIVE}"
chmod +x "mihomo-linux-amd64-${MIHOMO_VERSION}"
MIHOMO_BIN="${PROXY_DIR}/mihomo-linux-amd64-${MIHOMO_VERSION}"

cat > config.yaml <<EOF
mixed-port: ${PROXY_PORT}
allow-lan: false
ipv6: false
mode: rule
log-level: warning
unified-delay: true
EOF

if [[ -n "${PROXY_MIHOMO_CONFIG:-}" ]]; then
	printf '%s\n' "${PROXY_MIHOMO_CONFIG}" > proxies.yaml
	if ! grep -Eq '^[[:space:]]*proxies:[[:space:]]*$' proxies.yaml; then
		echo "[FAILED] PROXY_MIHOMO_CONFIG must contain a top-level proxies: list"
		exit 1
	fi
	cat proxies.yaml >> config.yaml
	cat >> config.yaml <<EOF

proxy-groups:
  - name: CHECKIN
    type: url-test
    url: "${PROXY_TEST_URL}"
    interval: 300
    tolerance: 150
    lazy: false
EOF
	if ! python3 - "${PROXY_DIR}/proxies.yaml" <<'PY' >> config.yaml
import re
import sys
from pathlib import Path

lines = Path(sys.argv[1]).read_text(encoding='utf-8').splitlines()
try:
	start = next(index for index, line in enumerate(lines) if re.fullmatch(r'\s*proxies:\s*', line))
except StopIteration:
	raise SystemExit('Missing top-level proxies: list')
names = []
for line in lines[start + 1 :]:
	if line and not line[0].isspace():
		break
	match = re.match(r'\s*-\s*(?:name:\s*|\{\s*name:\s*)(.*?)(?:\s*,|\s*\}|\s*$)', line)
	if not match:
		continue
	name = match.group(1).strip()
	if name[:1] in {'\'', '"'}:
		if len(name) < 2 or name[-1] != name[0]:
			raise SystemExit('Invalid quoted proxy name')
		name = name[1:-1]
	if not name or '\x00' in name or '\n' in name or '\r' in name:
		raise SystemExit('Invalid proxy name')
	names.append(name)
if not names:
	raise SystemExit('No proxy names found')
print('    proxies:')
for name in names:
	print(f'      - {name!r}')
PY
	then
		echo "[FAILED] Could not read proxy names from PROXY_MIHOMO_CONFIG"
		exit 1
	fi
	if ! "${MIHOMO_BIN}" -t -d "${PROXY_DIR}" -f config.yaml > validation.log 2>&1; then
		echo "[FAILED] Invalid static Mihomo configuration; check the proxies YAML"
		tail -n 20 validation.log
		exit 1
	fi
	cat >> config.yaml <<EOF

rules:
  - MATCH,CHECKIN
EOF
elif [[ -n "${PROXY_SUBSCRIPTION_URL:-}" ]]; then
	cat >> config.yaml <<EOF

proxy-providers:
  subscription:
    type: http
    url: "${PROXY_SUBSCRIPTION_URL}"
    interval: 3600
    path: ./subscription.yaml
    health-check:
      enable: true
      interval: 300
      url: https://www.gstatic.com/generate_204

proxy-groups:
  - name: CHECKIN
    type: url-test
    url: "${PROXY_TEST_URL}"
    interval: 300
    tolerance: 150
    lazy: false
    use:
      - subscription

rules:
  - MATCH,CHECKIN
EOF
else
	echo "[FAILED] No mihomo source configured"
	exit 1
fi

echo "[INFO] Starting mihomo on 127.0.0.1:${PROXY_PORT}..."
nohup "${MIHOMO_BIN}" -d "${PROXY_DIR}" -f config.yaml > mihomo.log 2>&1 &
echo $! > mihomo.pid

PROXY_URL="http://127.0.0.1:${PROXY_PORT}"
READY=false
for attempt in $(seq 1 45); do
	if curl -fsS -x "${PROXY_URL}" --max-time 20 "${PROXY_TEST_URL}" -o /dev/null 2>/dev/null; then
		READY=true
		break
	fi
	echo "[INFO] Waiting for proxy health check (${attempt}/45)..."
	sleep 2
done

if [[ "${READY}" != "true" ]]; then
	echo "[FAILED] Proxy health check failed for ${PROXY_TEST_URL}"
	tail -n 30 mihomo.log || true
	if [[ -f mihomo.pid ]]; then
		kill "$(cat mihomo.pid)" 2>/dev/null || true
	fi
	if [[ "${PROXY_REQUIRED}" == "true" ]]; then
		exit 1
	fi
	exit 0
fi

echo "[SUCCESS] Proxy is ready: ${PROXY_URL}"
echo "[INFO] Proxy is scoped to CHECKIN_PROXY_URL (browser/python only, not global HTTP_PROXY)"
if [[ -n "${GITHUB_ENV:-}" ]]; then
	echo "CHECKIN_PROXY_URL=${PROXY_URL}" >> "${GITHUB_ENV}"
fi
