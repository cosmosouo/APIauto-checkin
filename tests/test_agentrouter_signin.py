import json
from unittest.mock import Mock

import httpx
import pytest

import agentrouter_signin as agentrouter


def client_for(handler):
	return httpx.Client(base_url=agentrouter.SITE_ORIGIN, transport=httpx.MockTransport(handler), trust_env=False)


def test_legacy_account_configuration_selects_only_agentrouter():
	config = [
		{'provider': 'star131479', 'email': 'another-site@example.com', 'password': 'other-password'},
		{'provider': 'agentrouter', 'name': '主号', 'email': 'example@domain.test', 'password': ' pass:word '},
	]
	assert agentrouter.parse_accounts(json.dumps(config), legacy=True) == [
		agentrouter.Account('主号', 'example@domain.test', ' pass:word ')
	]
	with pytest.raises(agentrouter.AgentRouterError, match='第 1 项'):
		agentrouter.parse_accounts(json.dumps(config))


def test_signin_logs_out_before_creating_and_validating_the_new_session():
	requests = []
	sessions = iter(('initial', 'renewed'))
	account = agentrouter.Account('主号', 'example@domain.test', 'pass:word')

	def respond(request):
		assert request.url.host == 'ps.air-outer.com'
		path = request.url.path
		requests.append((request.method, path, request.headers.get('cookie'), request.headers.get('new-api-user')))
		if path == '/api/user/login':
			assert json.loads(request.content) == {'username': account.username, 'password': account.password}
			return httpx.Response(
				200,
				json={'success': True, 'data': {'id': 7, 'checked_in': True, 'quota': 0}},
				headers={'Set-Cookie': f'session={next(sessions)}; Path=/; Secure; HttpOnly'},
			)
		if path == '/api/user/logout':
			return httpx.Response(200, json={'success': True})
		assert path == '/api/user/self'
		return httpx.Response(200, json={'success': True, 'data': {'id': 7, 'quota': 1_250_000}})

	with client_for(respond) as client:
		assert agentrouter.signin_account(client, account, 500_000) == '已完成退出重登并确认新会话，当前余额 $2.50。'
	assert requests == [
		('POST', '/api/user/login', None, None),
		('GET', '/api/user/logout', 'session=initial', '7'),
		('POST', '/api/user/login', None, None),
		('GET', '/api/user/self', 'session=renewed', '7'),
	]


def test_signin_does_not_retry_when_logout_is_rejected():
	paths = []

	def respond(request):
		paths.append(request.url.path)
		if request.url.path == '/api/user/login':
			return httpx.Response(
				200,
				json={'success': True, 'data': {'id': 7}},
				headers={'Set-Cookie': 'session=initial; Path=/; Secure'},
			)
		return httpx.Response(200, json={'success': False})

	with client_for(respond) as client:
		with pytest.raises(agentrouter.AgentRouterError, match='退出登录未获站点确认'):
			agentrouter.signin_account(client, agentrouter.Account('主号', 'name', 'example-password'), 500_000)
	assert paths == ['/api/user/login', '/api/user/logout']


def test_access_challenge_stops_before_parsing_accounts_or_logging_in(monkeypatch, capsys):
	requests = []

	def respond(request):
		requests.append((request.method, request.url.path))
		return httpx.Response(200, headers={'Content-Type': 'text/html'}, text='<html>CF_APP_WAF</html>')

	parse = Mock(side_effect=AssertionError('Account data should not be used when the site requires verification'))
	monkeypatch.setattr(agentrouter, 'parse_accounts', parse)
	monkeypatch.setattr(agentrouter, 'create_client', lambda: client_for(respond))
	assert agentrouter.main(['--no-notify']) == 1
	assert requests == [('GET', '/api/status')]
	output = capsys.readouterr().out
	assert '站点访问校验' in output and 'https://ps.air-outer.com' in output
	parse.assert_not_called()


def test_diagnose_only_reads_public_status(monkeypatch, capsys):
	def respond(request):
		assert (request.method, request.url.path) == ('GET', '/api/status')
		return httpx.Response(200, json={'success': True, 'data': {'quota_per_unit': 500_000}})

	load_config = Mock(side_effect=AssertionError('Public diagnostics should not load local credentials'))
	monkeypatch.setattr(agentrouter, 'load_dotenv', load_config)
	monkeypatch.setattr(agentrouter, 'create_client', lambda: client_for(respond))
	assert agentrouter.main(['--diagnose']) == 0
	assert '公开接口正常' in capsys.readouterr().out
	load_config.assert_not_called()


def test_create_client_applies_waf_cookies_when_enabled(monkeypatch):
	monkeypatch.setenv('WAF_BYPASS_ENABLED', 'true')
	calls = []

	def fake_waf(login_url, names, *, use_proxy=False, timeout_ms=30_000):
		calls.append((login_url, tuple(names), use_proxy))
		return {'acw_tc': 'waf1'}

	monkeypatch.setattr('utils.waf.fetch_waf_cookies', fake_waf)
	with agentrouter.create_client() as client:
		cookies = {cookie.name: cookie.value for cookie in client.cookies.jar}
	assert cookies == {'acw_tc': 'waf1'}
	assert calls == [('https://ps.air-outer.com/login', ('acw_tc',), False)]


def test_aliyun_slider_challenge_reports_actionable_error():
	def respond(request):
		return httpx.Response(
			200,
			headers={'Content-Type': 'text/html'},
			text='<!doctype html><meta name="aliyun_waf_aa" content="x"><script>aliyunCaptcha</script>',
		)

	with client_for(respond) as client:
		with pytest.raises(agentrouter.AgentRouterError, match='阿里云滑块验证'):
			agentrouter.request_data(client, 'GET', '/api/status', '公开接口')
