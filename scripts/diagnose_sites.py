"""Public endpoint diagnostics for configured check-in sites (no credentials)."""

from __future__ import annotations

import json

import httpx

SITES = (
	('agentrouter-org', 'https://agentrouter.org', '/api/status'),
	('anyrouter', 'https://anyrouter.top', '/api/status'),
	('hajiminbld', 'https://api.hajiminbld.xyz', '/api/status'),
	('xingchi', 'https://xingchiapi.com', '/'),
)


def main() -> int:
	for name, domain, path in SITES:
		try:
			with httpx.Client(
				timeout=httpx.Timeout(15.0, connect=8.0), follow_redirects=False, trust_env=False
			) as client:
				response = client.get(domain + path, headers={'Accept': 'application/json'})
			media = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()
			snippet = response.text[:200].replace('\n', ' ').strip()
			detail = ''
			if 'json' in media:
				try:
					payload = response.json()
					if isinstance(payload, dict) and isinstance(payload.get('data'), dict):
						data = payload['data']
						keys = {
							key: data[key]
							for key in ('system_name', 'version', 'checkin_enabled', 'quota_per_unit')
							if key in data
						}
						if keys:
							detail = ' ' + json.dumps(keys, ensure_ascii=False)
				except ValueError:
					pass
			print(f'[诊断] {name} ({domain}{path}): HTTP {response.status_code} {media}{detail}')
			if response.status_code != 200 and snippet:
				print(f'  响应片段: {snippet}')
		except httpx.RequestError as error:
			print(f'[诊断] {name} ({domain}{path}): 请求失败 ({type(error).__name__})')
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
