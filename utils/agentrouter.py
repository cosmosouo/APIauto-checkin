import re
from html import unescape

import httpx

from utils.config import AGENTROUTER_DOMAIN


class AgentRouterSessionError(RuntimeError):
	"""AgentRouter did not confirm the requested session operation."""


def _response_format(response: httpx.Response) -> str:
	if response.headers.get('cf-mitigated', '').lower() == 'challenge':
		return 'access challenge'
	media_type = response.headers.get('content-type', '').partition(';')[0].strip().lower()
	if media_type in {'application/json', 'text/html', 'text/plain', 'application/javascript', 'text/javascript'}:
		return media_type
	return 'other content' if response.content else 'empty response'


def _request_success(client: httpx.Client, method: str, path: str, operation: str, **kwargs) -> dict:
	try:
		response = client.request(method, path, **kwargs)
	except httpx.RequestError as exc:
		raise AgentRouterSessionError(f'{operation}: {type(exc).__name__}') from exc
	if response.status_code != 200:
		raise AgentRouterSessionError(f'{operation}: HTTP {response.status_code}')
	try:
		payload = response.json()
	except ValueError as exc:
		raise AgentRouterSessionError(
			f'{operation}: expected JSON, received HTTP {response.status_code} {_response_format(response)}'
		) from exc
	if not isinstance(payload, dict) or payload.get('success') is not True:
		raise AgentRouterSessionError(f'{operation}: server rejected the request')
	return payload


def _login(client: httpx.Client, username: str, password: str, operation: str) -> tuple[str, bool]:
	payload = _request_success(
		client, 'POST', '/api/user/login', operation, json={'username': username, 'password': password}
	)
	profile = payload.get('data')
	if not isinstance(profile, dict):
		raise AgentRouterSessionError(f'{operation}: no user profile returned')
	user_id = str(profile.get('id', ''))
	if (
		not user_id.isascii()
		or not user_id.isdecimal()
		or not any(cookie.name == 'session' and cookie.value for cookie in client.cookies.jar)
	):
		raise AgentRouterSessionError(f'{operation}: no authenticated session returned')
	return user_id, profile.get('checked_in') is True


def relogin_agentrouter(
	client: httpx.Client, username: str, password: str, api_user_key: str
) -> tuple[str, bool, bool]:
	user_id, initial_reward = _login(client, username, password, 'initial login')
	_request_success(client, 'GET', '/api/user/logout', 'logout', headers={api_user_key: user_id})
	client.cookies.clear()
	relogin_user_id, relogin_reward = _login(client, username, password, 're-login')
	if relogin_user_id != user_id:
		raise AgentRouterSessionError('re-login: authenticated user changed')
	return user_id, initial_reward, relogin_reward


def probe_public_endpoints() -> None:
	with httpx.Client(base_url=AGENTROUTER_DOMAIN, http2=True, trust_env=False, timeout=15.0) as client:
		paths = ['/api/status', '/login']
		for path in paths:
			try:
				response = client.get(path)
			except httpx.RequestError as exc:
				print(f'AgentRouter public {path}: {type(exc).__name__}')
				continue
			response_format = _response_format(response)
			print(f'AgentRouter public {path}: HTTP {response.status_code} {response_format}')
			if response_format == 'text/html':
				markup = response.text[:65536]
				title = re.search(r'<title[^>]*>([^<]{1,100})</title>', markup, re.I)
				if title:
					title_text = ' '.join(title.group(1).split())
					print(f'Public page title: {title_text!r}')
				if path == '/api/status':
					visible = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', '', markup, flags=re.I | re.S)
					visible = ' '.join(unescape(re.sub(r'<[^>]+>', ' ', visible)).split())
					scripts = len(re.findall(r'<script\b', markup, re.I))
					print(
						f'Public status HTML: {len(response.content)} bytes, {scripts} scripts, text={visible[:160]!r}'
					)
				entry = re.search(r'<script\b[^>]*\bsrc="(/assets/[\w.-]+\.js)"', markup, re.I)
				if path == '/login' and entry:
					paths.append(entry.group(1))


if __name__ == '__main__':
	probe_public_endpoints()
