import httpx


class AgentRouterSessionError(RuntimeError):
	"""AgentRouter did not confirm the requested session operation."""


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
		raise AgentRouterSessionError(f'{operation}: expected a JSON response') from exc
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
