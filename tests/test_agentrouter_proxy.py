import json
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import checkin
from utils.browser import BrowserLoginResult, launch_login_context, load_browser_login_settings
from utils.config import AccountConfig, AppConfig, ProviderConfig
from utils.proxy import ProxyConfigurationError


@pytest.fixture(autouse=True)
def clear_proxy_settings(monkeypatch):
	for env_name in ('PROVIDERS', 'CHECKIN_PROXY_URL', 'AGENTROUTER_PROXY_URL'):
		monkeypatch.delenv(env_name, raising=False)


def test_agentrouter_requires_its_own_proxy():
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	assert provider.use_proxy is True
	assert provider.require_proxy is True
	assert provider.proxy_env == 'AGENTROUTER_PROXY_URL'


def test_legacy_provider_override_cannot_reenable_direct_connection(monkeypatch):
	monkeypatch.setenv(
		'PROVIDERS',
		json.dumps({'agentrouter': {'domain': 'https://agentrouter.org', 'use_proxy': False}}),
	)
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	assert provider.use_proxy is True
	assert provider.require_proxy is True
	assert provider.proxy_env == 'AGENTROUTER_PROXY_URL'
	assert provider.sign_in_path is None


@pytest.mark.parametrize('email_login', [True, False])
@pytest.mark.asyncio
async def test_missing_proxy_blocks_login_and_cookie_requests(monkeypatch, email_login, capsys):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	login = AsyncMock()
	prepare = AsyncMock()
	requests = MagicMock()
	monkeypatch.setattr(checkin, 'login_with_credentials', login)
	monkeypatch.setattr(checkin, 'prepare_cookies', prepare)
	monkeypatch.setattr(checkin, 'run_check_in_requests', requests)
	account = AccountConfig(
		provider='agentrouter',
		cookies={'session': 'test'},
		api_user='1',
		email='test@example.com' if email_login else None,
		password='test-value' if email_login else None,
	)
	assert await checkin.check_in_account(account, 0, AppConfig.load_from_env()) == (False, None, None)
	login.assert_not_called()
	prepare.assert_not_called()
	requests.assert_not_called()
	assert 'AGENTROUTER_PROXY_SUBSCRIPTION_URL' in capsys.readouterr().out


@pytest.mark.asyncio
async def test_failed_agentrouter_account_does_not_stop_other_accounts(monkeypatch):
	app_config = AppConfig.load_from_env()
	app_config.providers['direct'] = ProviderConfig(name='direct', domain='https://direct.example')
	login = AsyncMock(return_value=BrowserLoginResult(cookies={'session': 'test'}, api_user='2'))
	requests = MagicMock(return_value=(True, None, None))
	monkeypatch.setattr(checkin, 'login_with_credentials', login)
	monkeypatch.setattr(checkin, 'run_check_in_requests', requests)
	accounts = [
		AccountConfig(cookies=None, provider=provider, email='test@example.com', password='test-value')
		for provider in ('agentrouter', 'direct')
	]
	results = [await checkin.check_in_account(account, index, app_config) for index, account in enumerate(accounts)]
	assert [result[0] for result in results] == [False, True]
	login.assert_awaited_once()
	requests.assert_called_once()
	assert requests.call_args.kwargs['use_proxy'] is False


@pytest.mark.asyncio
async def test_login_browser_uses_dedicated_authenticated_proxy(monkeypatch, capsys):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'http://test-user:test-value@dedicated.example:7891')
	monkeypatch.setenv('DEBUG_MODE', 'true')
	context = AsyncMock()
	browser = AsyncMock()
	browser.new_context.return_value = context
	launch = AsyncMock(return_value=browser)
	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=launch))
	settings = load_browser_login_settings('test', 'agentrouter', persist_profile=False)
	await launch_login_context(settings, use_proxy=True, proxy_env='AGENTROUTER_PROXY_URL', require_proxy=True)
	assert launch.call_args.kwargs['proxy'] == {
		'server': 'http://dedicated.example:7891',
		'username': 'test-user',
		'password': 'test-value',
	}
	output = capsys.readouterr().out
	assert 'test-value' not in output
	assert 'dedicated.example' not in output


@pytest.mark.asyncio
async def test_missing_required_proxy_blocks_browser_launch(monkeypatch):
	launch = AsyncMock()
	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=launch))
	settings = load_browser_login_settings('test', 'agentrouter', persist_profile=False)
	with pytest.raises(ProxyConfigurationError):
		await launch_login_context(settings, use_proxy=True, proxy_env='AGENTROUTER_PROXY_URL', require_proxy=True)
	launch.assert_not_called()


@pytest.mark.asyncio
async def test_waf_browser_uses_dedicated_proxy(monkeypatch):
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'http://dedicated.example:7891')
	page = AsyncMock()
	page.context.cookies.return_value = [{'name': 'acw_tc', 'value': 'test-waf'}]
	browser = AsyncMock()
	browser.new_page.return_value = page
	launch = AsyncMock(return_value=browser)
	monkeypatch.setattr(checkin, 'launch_async', launch)
	monkeypatch.setattr(checkin, 'prepare_browser_page', AsyncMock())
	monkeypatch.setattr(checkin, 'wait_for_waf_ready', AsyncMock())
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	result = await checkin.prepare_cookies('test', provider, {'session': 'test-session'})
	assert result == {'acw_tc': 'test-waf', 'session': 'test-session'}
	assert launch.call_args.kwargs['proxy'] == {'server': 'http://dedicated.example:7891'}


@pytest.mark.asyncio
async def test_password_login_passes_provider_proxy_settings(monkeypatch):
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	context = AsyncMock()
	launch = AsyncMock(return_value=context)
	monkeypatch.setattr(checkin, 'launch_login_context', launch)
	monkeypatch.setattr(checkin, 'prepare_browser_page', AsyncMock())
	monkeypatch.setattr(checkin, 'navigate_login_page', AsyncMock())
	monkeypatch.setattr(checkin, 'is_logged_in', AsyncMock(return_value=True))
	monkeypatch.setattr(checkin, 'verify_browser_login', AsyncMock(return_value={'id': 1}))
	context.cookies.return_value = [{'name': 'session', 'value': 'test'}]
	result = await checkin.login_with_credentials('test', provider, 'agentrouter', 'test@example.com', 'test-value')
	assert result.api_user == '1'
	assert launch.call_args.kwargs == {
		'use_proxy': True,
		'proxy_env': 'AGENTROUTER_PROXY_URL',
		'require_proxy': True,
	}


@pytest.mark.parametrize('provider_name', ['agentrouter', 'custom', 'direct'])
def test_http_client_uses_only_its_provider_route(monkeypatch, provider_name):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'http://dedicated.example:7891')
	monkeypatch.setenv('HTTPS_PROXY', 'http://ambient.example:8888')
	client_factory = MagicMock()
	monkeypatch.setattr(checkin.httpx, 'Client', client_factory)
	monkeypatch.setattr(
		checkin,
		'get_user_info',
		lambda *arguments: {'success': True, 'display': 'ok'},
	)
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
	if provider_name == 'direct':
		assert 'proxy' not in client_factory.call_args.kwargs
	else:
		expected = 'http://dedicated.example:7891' if provider_name == 'agentrouter' else 'http://shared.example:7890'
		assert client_factory.call_args.kwargs['proxy'] == expected


def test_http_client_does_not_connect_when_required_proxy_is_missing(monkeypatch):
	client_factory = MagicMock()
	monkeypatch.setattr(checkin.httpx, 'Client', client_factory)
	provider = AppConfig.load_from_env().get_provider('agentrouter')
	account = AccountConfig(cookies={'session': 'test'}, api_user='1', provider='agentrouter')
	assert checkin.run_check_in_requests(account.cookies, account, 'test', provider) == (False, None, None)
	client_factory.assert_not_called()
