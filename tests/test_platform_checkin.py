import json

import httpx
import pytest

import platform_checkin as app


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
	for name in (
		'ANYROUTER_ACCOUNTS',
		'AGENTROUTER_ACCOUNTS',
		'PROVIDERS',
		'AGENTROUTER_SCHEDULE_ENABLED',
		'TELEGRAM_BOT_TOKEN',
		'TELEGRAM_CHAT_ID',
	):
		monkeypatch.delenv(name, raising=False)
	monkeypatch.setattr(app, 'load_dotenv', lambda: None)


def config(monkeypatch, accounts, providers=None):
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', json.dumps(accounts))
	if providers is not None:
		monkeypatch.setenv('PROVIDERS', json.dumps(providers))


def ok(data):
	return httpx.Response(200, json={'success': True, 'data': data})


def status(done):
	return ok({'enabled': True, 'stats': {'checked_in_today': done}})


def test_multiple_accounts_use_separate_clients_and_domains(monkeypatch):
	config(
		monkeypatch,
		[
			{'token': 'first-pat'},
			{'cookies': 'session=second; unused=discard', 'api_user': 22},
			{'provider': 'custom', 'token': 'third'},
		],
		{'custom': {'domain': 'https://panel.example/dashboard', 'kind': 'oneapi', 'sign_in_path': '/daily'}},
	)
	calls = []

	def handle(request):
		calls.append((request.url.host, request.method, request.url.path))
		if request.url.host == 'panel.example':
			assert request.headers['authorization'] == 'third' and 'cookie' not in request.headers
			return httpx.Response(200, json={'ret': 1})
		if 'authorization' in request.headers:
			assert request.headers['authorization'] == 'Bearer first-pat' and 'cookie' not in request.headers
			resp = status(False) if request.method == 'GET' else ok({'checkin_date': '2026-12-09', 'quota_awarded': 7})
			if request.method == 'POST':
				resp.headers['Set-Cookie'] = 'from_first=secret; Path=/'
			return resp
		assert request.headers['cookie'] == 'session=second'
		assert request.headers['new-api-user'] == '22'
		return status(True)

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert not failed and len(lines) == 3 and '7' in lines[0] and '今日已签到' in lines[1]
	assert calls == [
		('anyrouter.top', 'GET', app.NEW_PATH),
		('anyrouter.top', 'POST', app.NEW_PATH),
		('anyrouter.top', 'GET', app.NEW_PATH),
		('panel.example', 'POST', '/dashboard/daily'),
	]


def test_uncertain_post_only_rechecks_status(monkeypatch):
	config(monkeypatch, [{'token': 'pat'}])
	calls = []

	def handle(request):
		calls.append(request.method)
		if request.method == 'POST':
			raise httpx.ReadTimeout('fixture')
		return status(len(calls) == 3)

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert calls == ['GET', 'POST', 'GET'] and not failed and '已确认今日签到' in lines[0]


@pytest.mark.parametrize(
	'response',
	[
		httpx.Response(302, headers={'Location': 'https://elsewhere.example/'}),
		httpx.Response(403),
		httpx.Response(429),
		httpx.Response(200, text='<html>verify</html>'),
		ok({'enabled': True, 'stats': {}}),
		ok({'enabled': False}),
		httpx.Response(200, json={'success': False, 'message': 'Turnstile required'}),
	],
)
def test_preflight_stops_before_a_write(monkeypatch, response):
	config(monkeypatch, [{'token': 'private-token'}])
	calls = []

	def handle(request):
		calls.append((request.method, request.url.host))
		return response

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed and calls == [('GET', 'anyrouter.top')] and 'private-token' not in str(lines)


@pytest.mark.parametrize(
	('payload', 'success'),
	[
		({'code': 0}, True),
		({'success': True}, True),
		({'code': False}, False),
		({'success': False, 'code': 0}, False),
		({'success': 'false'}, False),
		({'success': False, 'message': '今日已签到'}, True),
		({'success': False, 'message': 'not already checked in'}, False),
	],
)
def test_fork_requires_a_business_result(monkeypatch, payload, success):
	config(
		monkeypatch,
		[{'provider': 'fork', 'token': 't'}],
		{'fork': {'domain': 'https://fork.example', 'kind': 'oneapi'}},
	)

	def handle(request):
		assert request.method == 'POST' and request.url.path == '/api/user/sign_in'
		return httpx.Response(200, json=payload)

	_, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed is not success


def test_password_api_login_and_profile_on_custom_origin(monkeypatch):
	config(
		monkeypatch,
		[{'provider': 'panel', 'email': 'a@example.com', 'password': 'pw'}],
		{'panel': {'domain': 'https://panel.example', 'kind': 'profile'}},
	)
	calls = []

	def handle(request):
		assert request.url.host == 'panel.example'
		calls.append(request.url.path)
		if request.method == 'POST':
			assert json.loads(request.content) == {'username': 'a@example.com', 'password': 'pw'}
			return httpx.Response(
				200, json={'success': True, 'data': {'id': 7}}, headers={'Set-Cookie': 'session=logged; Path=/'}
			)
		assert request.headers['New-API-User'] == '7' and 'session=logged' in request.headers['Cookie']
		return ok({'id': 7, 'quota': 90})

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert not failed and '奖励以站点记录为准' in lines[0] and calls == ['/api/user/login', '/api/user/self']


def test_legacy_secret_deduplicates_and_keeps_original_origin(monkeypatch):
	row = {'username': 'person', 'password': 'pw'}
	monkeypatch.setenv('AGENTROUTER_ACCOUNTS', json.dumps([row]))
	config(monkeypatch, [dict(row, provider='agentrouter'), {'token': 'other'}])
	calls = []

	def handle(request):
		if request.url.host == 'anyrouter.top':
			return status(True)
		assert request.url.host == 'ps.air-outer.com'
		calls.append(request.url.path)
		if request.url.path == '/api/status':
			return ok({'quota_per_unit': 100})
		if request.url.path == '/api/user/login':
			return httpx.Response(
				200, json={'success': True, 'data': {'id': 4}}, headers={'Set-Cookie': 'session=ok; Path=/'}
			)
		return ok({'id': 4, 'quota': 300})

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert not failed and len(lines) == 3 and '重复账号' in lines[1]
	assert calls == ['/api/status', '/api/user/login', '/api/user/logout', '/api/user/login', '/api/user/self']


@pytest.mark.parametrize(
	'override',
	[
		{'domain': 'http://panel.example'},
		{'domain': 'https://u:p@panel.example'},
		{'sign_in_path': '//elsewhere.example/claim'},
		{'api_user_key': 'Authorization'},
	],
)
def test_invalid_site_isolated_from_following_accounts(monkeypatch, override):
	config(
		monkeypatch,
		[{'provider': 'bad', 'token': 'SECRET-ONE'}, {'token': 'SECRET-TWO'}],
		{'bad': {'domain': 'https://panel.example', **override}},
	)

	def handle(request):
		assert request.url.host == 'anyrouter.top' and request.headers['authorization'] == 'Bearer SECRET-TWO'
		return status(True)

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed and len(lines) == 2 and '[完成]' in lines[1]
	assert 'SECRET' not in str(lines)


@pytest.mark.parametrize(
	('provider', 'other_domain'),
	[('agentrouter', 'https://agentrouter.org'), ('agentrouter-org', 'https://ps.air-outer.com')],
)
def test_existing_credentials_do_not_follow_domain_overrides(monkeypatch, provider, other_domain):
	config(
		monkeypatch,
		[{'provider': provider, 'token': 'hidden'}],
		{provider: {'domain': other_domain}},
	)
	_, failed = app.run_accounts(transport=httpx.MockTransport(lambda req: pytest.fail('unexpected request')))
	assert failed


@pytest.mark.parametrize(
	('provider', 'auth', 'providers'),
	[
		('agentrouter-org', {'token': 'org-secret'}, {}),
		('agentrouter-org', {'session': 'org-secret'}, {}),
		(
			'panel',
			{'username': 'user', 'password': 'org-secret'},
			{'panel': {'domain': 'https://AgentRouter.ORG.:443/panel'}},
		),
	],
)
def test_proxy_required_domain_is_skipped_before_sending_credentials(monkeypatch, provider, auth, providers):
	blocked = {'provider': provider, **auth}
	active = {'provider': 'agentrouter', 'session': 'direct-session', 'api_user': '7'}
	config(monkeypatch, [blocked, active], providers)
	calls = []

	def handle(request):
		calls.append((request.method, str(request.url)))
		assert request.headers['cookie'] == 'session=direct-session' and 'authorization' not in request.headers
		return ok({'id': 7})

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert calls == [('GET', 'https://ps.air-outer.com/api/user/self')]
	assert failed and len(lines) == 2 and lines[0].startswith('[跳过]') and lines[1].startswith('[完成]')
	assert 'agentrouter.org 需要代理' in lines[0] and 'org-secret' not in str(lines)


def test_direct_agentrouter_does_not_follow_login_redirect(monkeypatch):
	config(monkeypatch, [{'provider': 'agentrouter', 'token': 'direct-token'}])
	calls = []

	def handle(request):
		calls.append(str(request.url))
		assert request.headers['authorization'] == 'Bearer direct-token'
		return httpx.Response(302, headers={'Location': 'https://elsewhere.example/login'})

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed and 'HTTP 302' in lines[0] and calls == ['https://ps.air-outer.com/api/user/self']


@pytest.mark.parametrize(
	('provider', 'manual_hosts'),
	[('agentrouter', ['ps.air-outer.com', 'anyrouter.top']), ('agentrouter-org', ['anyrouter.top'])],
)
def test_scheduled_agent_switch_and_manual_run(monkeypatch, provider, manual_hosts):
	config(monkeypatch, [{'provider': provider, 'token': 'a'}, {'token': 'b'}])
	monkeypatch.setenv('AGENTROUTER_SCHEDULE_ENABLED', 'false')
	calls = []

	def handle(request):
		calls.append(request.url.host)
		return ok({'id': 1}) if request.url.path.endswith('/self') else status(True)

	transport = httpx.MockTransport(handle)
	assert not app.run_accounts(scheduled=True, transport=transport)[1] and calls == ['anyrouter.top']
	calls.clear()
	_, failed = app.run_accounts(transport=transport)
	assert calls == manual_hosts and failed == (provider == 'agentrouter-org')


def test_empty_configuration_and_cli_failure(monkeypatch, capsys):
	assert app.main(['--scheduled', '--no-notify']) == 0
	assert app.main(['--no-notify']) == 1
	monkeypatch.setenv('ANYROUTER_ACCOUNTS', 'sensitive malformed content')
	assert app.main(['--no-notify']) == 1 and 'sensitive' not in capsys.readouterr().out


def test_stock_one_api_missing_route_fails_without_trying_other_paths(monkeypatch):
	config(
		monkeypatch,
		[{'provider': 'stock', 'token': 'private'}],
		{'stock': {'domain': 'https://one.example', 'kind': 'oneapi'}},
	)
	calls = []

	def handle(request):
		calls.append((request.method, request.url.path))
		return httpx.Response(404, text='page not found')

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed and calls == [('POST', '/api/user/sign_in')] and '未提供' in lines[0]


def test_login_with_second_factor_never_reaches_claim(monkeypatch):
	config(monkeypatch, [{'username': 'name', 'password': 'sensitive'}])
	calls = []

	def handle(request):
		calls.append(request.url.path)
		return ok({'require_2fa': True})

	lines, failed = app.run_accounts(transport=httpx.MockTransport(handle))
	assert failed and calls == ['/api/user/login'] and 'sensitive' not in str(lines)


def test_invalid_dedicated_secret_does_not_skip_other_platforms(monkeypatch):
	monkeypatch.setenv('AGENTROUTER_ACCOUNTS', 'invalid-sensitive-value')
	config(monkeypatch, [{'name': 'A', 'token': 'b', 'api_user': None}])
	lines, failed = app.run_accounts(transport=httpx.MockTransport(lambda req: status(True)))
	assert failed and len(lines) == 2 and '[完成]' in lines[1] and 'invalid-sensitive-value' not in str(lines)
