import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

import checkin
from utils.agentrouter import AgentRouterSessionError, relogin_agentrouter
from utils.browser import BrowserLoginResult, launch_login_context, load_browser_login_settings
from utils.config import AccountConfig, AppConfig, ProviderConfig
from utils.proxy import ProxyConfigurationError


@pytest.fixture(autouse=True)
def clear_proxy_settings(monkeypatch):
	for env_name in ('PROVIDERS', 'CHECKIN_PROXY_URL', 'AGENTROUTER_PROXY_URL'):
		monkeypatch.delenv(env_name, raising=False)


def test_agentrouter_uses_direct_address_without_proxy_or_waf_cookies():
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	assert provider.domain == 'https://ps.air-outer.com'
	assert provider.use_proxy is False
	assert provider.require_proxy is False
	assert provider.needs_waf_cookies() is False
	assert provider.waf_cookie_names == []
	assert provider.sign_in_path is None


@pytest.mark.parametrize('legacy_proxy', [False, True])
def test_legacy_provider_override_migrates_to_direct_address(monkeypatch, legacy_proxy):
	monkeypatch.setenv(
		'PROVIDERS',
		json.dumps(
			{
				'agentrouter': {
					'domain': 'https://agentrouter.org',
					'sign_in_path': '/api/user/sign_in',
					'use_proxy': legacy_proxy,
					'bypass_method': 'waf_cookies',
					'waf_cookie_names': ['acw_tc'],
				},
			}
		),
	)
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	assert provider.domain == 'https://ps.air-outer.com'
	assert provider.use_proxy is False
	assert provider.require_proxy is False
	assert provider.needs_waf_cookies() is False
	assert provider.sign_in_path is None


@pytest.mark.parametrize('initial_reward, relogin_reward', [(False, False), (False, True), (True, False)])
@pytest.mark.asyncio
async def test_agentrouter_relogs_in_directly_and_reports_credit(monkeypatch, initial_reward, relogin_reward):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'invalid-old-proxy')
	monkeypatch.setenv('HTTPS_PROXY', 'http://ambient.example:8888')
	login = AsyncMock()
	monkeypatch.setattr(checkin, 'login_with_credentials', login)
	requests = []
	login_results = iter((('initial', initial_reward), ('renewed', relogin_reward)))

	def respond(request):
		assert request.url.scheme == 'https'
		assert request.url.host == 'ps.air-outer.com'
		path = request.url.path
		requests.append((request.method, path, request.headers.get('cookie'), request.headers.get('new-api-user')))
		if path == '/api/user/login':
			assert json.loads(request.content) == {'username': 'test@example.com', 'password': 'test-value'}
			session, credited = next(login_results)
			return httpx.Response(
				200,
				json={'success': True, 'data': {'id': 2, 'checked_in': credited}},
				headers={'Set-Cookie': f'session={session}; Path=/; Secure; HttpOnly'},
			)
		if path == '/api/user/logout':
			return httpx.Response(200, json={'success': True})
		assert path == '/api/user/self'
		return httpx.Response(200, json={'success': True, 'data': {'id': 2, 'quota': 500000, 'used_quota': 0}})

	client = httpx.Client
	factory = MagicMock(side_effect=lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
	monkeypatch.setattr(checkin.httpx, 'Client', factory)
	account = AccountConfig(
		provider='agentrouter',
		cookies={'session': 'test'},
		api_user='1',
		email='test@example.com',
		password='test-value',
	)
	success, before, after = await checkin.check_in_account(account, 0, AppConfig.load_from_env())
	assert success and before is None
	assert after['success'] and after['quota'] == 1.0
	assert ('服务器确认发放签到额度' in after['display']) == (initial_reward or relogin_reward)
	assert ('服务器未报告新增额度' in after['display']) == (not initial_reward and not relogin_reward)
	assert requests == [
		('POST', '/api/user/login', None, None),
		('GET', '/api/user/logout', 'session=initial', '2'),
		('POST', '/api/user/login', None, None),
		('GET', '/api/user/self', 'session=renewed', '2'),
	]
	assert factory.call_args.kwargs['trust_env'] is False
	assert 'proxy' not in factory.call_args.kwargs
	login.assert_not_awaited()


def test_agentrouter_stops_when_logout_is_rejected():
	steps = []

	def respond(request):
		steps.append(request.url.path)
		if request.url.path == '/api/user/login':
			return httpx.Response(
				200,
				json={'success': True, 'data': {'id': 2}},
				headers={'Set-Cookie': 'session=initial; Path=/; Secure'},
			)
		return httpx.Response(200, json={'success': False})

	with httpx.Client(base_url='https://ps.air-outer.com', transport=httpx.MockTransport(respond)) as client:
		with pytest.raises(AgentRouterSessionError, match='logout: server rejected the request'):
			relogin_agentrouter(client, 'test@example.com', 'test-value', 'new-api-user')
	assert steps == ['/api/user/login', '/api/user/logout']


def test_agentrouter_stops_at_site_access_verification():
	steps = []

	def respond(request):
		steps.append(request.url.path)
		return httpx.Response(200, headers={'Content-Type': 'text/html'}, text='<html>CF_APP_WAF</html>')

	with httpx.Client(base_url='https://ps.air-outer.com', transport=httpx.MockTransport(respond)) as client:
		with pytest.raises(AgentRouterSessionError, match='initial login: site access verification required'):
			relogin_agentrouter(client, 'test@example.com', 'test-value', 'new-api-user')
	assert steps == ['/api/user/login']


@pytest.mark.asyncio
async def test_agentrouter_needs_credentials_to_relogin(monkeypatch, capsys):
	client = MagicMock()
	monkeypatch.setattr(checkin.httpx, 'Client', client)
	account = AccountConfig(provider='agentrouter', cookies={'session': 'test'}, api_user='1')
	assert await checkin.check_in_account(account, 0, AppConfig.load_from_env()) == (False, None, None)
	assert 'requires email and password in ANYROUTER_ACCOUNTS' in capsys.readouterr().out
	client.assert_not_called()


@pytest.mark.asyncio
async def test_failed_agentrouter_login_does_not_stop_other_accounts(monkeypatch):
	app_config = AppConfig.load_from_env()
	app_config.providers['direct'] = ProviderConfig(name='direct', domain='https://direct.example')
	login = AsyncMock(return_value=BrowserLoginResult(cookies={'session': 'test'}, api_user='2'))
	relogin = MagicMock(return_value=(False, None, None))
	requests = MagicMock(return_value=(True, None, None))
	monkeypatch.setattr(checkin, 'login_with_credentials', login)
	monkeypatch.setattr(checkin, 'run_agentrouter_check_in', relogin)
	monkeypatch.setattr(checkin, 'run_check_in_requests', requests)
	accounts = [
		AccountConfig(cookies=None, provider=provider, email='test@example.com', password='test-value')
		for provider in ('agentrouter', 'direct')
	]
	results = [await checkin.check_in_account(account, index, app_config) for index, account in enumerate(accounts)]
	assert [result[0] for result in results] == [False, True]
	relogin.assert_called_once()
	login.assert_awaited_once()
	requests.assert_called_once()
	assert requests.call_args.kwargs['use_proxy'] is False


@pytest.mark.asyncio
async def test_agentrouter_browser_does_not_use_dedicated_or_shared_proxy(monkeypatch):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'invalid-old-proxy')
	context = AsyncMock()
	browser = AsyncMock()
	browser.new_context.return_value = context
	launch = AsyncMock(return_value=browser)
	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=launch))
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	settings = load_browser_login_settings('test', 'agentrouter', persist_profile=provider.persist_profile)
	await launch_login_context(
		settings,
		use_proxy=provider.use_proxy,
		proxy_env=provider.proxy_env,
		require_proxy=provider.require_proxy,
	)
	assert 'proxy' not in launch.call_args.kwargs


@pytest.mark.asyncio
async def test_missing_required_proxy_still_blocks_other_provider_browser_launch(monkeypatch):
	launch = AsyncMock()
	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=launch))
	settings = load_browser_login_settings('test', 'custom', persist_profile=False)
	with pytest.raises(ProxyConfigurationError):
		await launch_login_context(settings, use_proxy=True, proxy_env='CHECKIN_PROXY_URL', require_proxy=True)
	launch.assert_not_called()


@pytest.mark.asyncio
async def test_direct_agentrouter_session_does_not_start_waf_browser(monkeypatch):
	launch = AsyncMock()
	monkeypatch.setattr(checkin, 'launch_async', launch)
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	result = await checkin.prepare_cookies('test', provider, {'session': 'test-session'})
	assert result == {'session': 'test-session'}
	launch.assert_not_awaited()


@pytest.mark.asyncio
async def test_password_login_targets_direct_site_without_proxy(monkeypatch):
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	context = AsyncMock()
	launch = AsyncMock(return_value=context)
	navigate = AsyncMock()
	verify = AsyncMock(return_value={'id': 1})
	monkeypatch.setattr(checkin, 'launch_login_context', launch)
	monkeypatch.setattr(checkin, 'prepare_browser_page', AsyncMock())
	monkeypatch.setattr(checkin, 'navigate_login_page', navigate)
	monkeypatch.setattr(checkin, 'is_logged_in', AsyncMock(return_value=True))
	monkeypatch.setattr(checkin, 'verify_browser_login', verify)
	context.cookies.return_value = [{'name': 'session', 'value': 'test'}]
	result = await checkin.login_with_credentials('test', provider, 'agentrouter', 'test@example.com', 'test-value')
	assert result.api_user == '1'
	assert launch.call_args.kwargs == {
		'use_proxy': False,
		'proxy_env': 'AGENTROUTER_PROXY_URL',
		'require_proxy': False,
	}
	assert navigate.call_args.args[1] == 'https://ps.air-outer.com/login'
	assert verify.call_args.args[1] == 'https://ps.air-outer.com/console'


@pytest.mark.parametrize('provider_name', ['agentrouter', 'custom', 'direct'])
def test_http_client_uses_only_its_provider_route(monkeypatch, provider_name):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'invalid-old-proxy')
	monkeypatch.setenv('HTTPS_PROXY', 'http://ambient.example:8888')
	client_factory = MagicMock()
	monkeypatch.setattr(checkin.httpx, 'Client', client_factory)
	user_info = MagicMock(return_value={'success': True, 'display': 'ok'})
	monkeypatch.setattr(checkin, 'get_user_info', user_info)
	provider = ProviderConfig(
		name=provider_name,
		domain='https://site.example',
		sign_in_path=None,
		use_proxy=provider_name == 'custom',
	)
	account = AccountConfig(cookies={'session': 'test'}, api_user='1', provider=provider_name)
	result = checkin.run_check_in_requests(account.cookies, account, 'test', provider, use_proxy=provider.use_proxy)
	assert result[0] is True
	assert client_factory.call_args.kwargs['trust_env'] is False
	if provider_name == 'custom':
		assert client_factory.call_args.kwargs['proxy'] == 'http://shared.example:7890'
	else:
		assert 'proxy' not in client_factory.call_args.kwargs
	if provider_name == 'agentrouter':
		assert user_info.call_count == 2
		assert all(call.args[2] == 'https://ps.air-outer.com/api/user/self' for call in user_info.call_args_list)


def test_other_provider_still_rejects_missing_required_proxy(monkeypatch):
	client_factory = MagicMock()
	monkeypatch.setattr(checkin.httpx, 'Client', client_factory)
	provider = ProviderConfig(name='custom', domain='https://site.example', require_proxy=True)
	account = AccountConfig(cookies={'session': 'test'}, api_user='1', provider='custom')
	assert checkin.run_check_in_requests(account.cookies, account, 'test', provider) == (False, None, None)
	client_factory.assert_not_called()
