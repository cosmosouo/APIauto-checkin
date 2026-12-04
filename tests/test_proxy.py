import pytest

from utils.proxy import ProxyConfigurationError, get_playwright_proxy, get_proxy_server


@pytest.fixture(autouse=True)
def clear_proxy_settings(monkeypatch):
	monkeypatch.delenv('CHECKIN_PROXY_URL', raising=False)
	monkeypatch.delenv('AGENTROUTER_PROXY_URL', raising=False)


def test_optional_proxy_can_be_absent():
	assert get_proxy_server() is None
	assert get_playwright_proxy() is None


def test_disabled_provider_ignores_proxy(monkeypatch):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	assert get_proxy_server(use_proxy=False) is None
	assert get_playwright_proxy(use_proxy=False) is None


def test_dedicated_proxy_never_uses_shared_proxy(monkeypatch):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	with pytest.raises(ProxyConfigurationError, match='AGENTROUTER_PROXY_URL is required'):
		get_proxy_server(env_name='AGENTROUTER_PROXY_URL', required=True)


def test_required_proxy_cannot_be_disabled():
	with pytest.raises(ProxyConfigurationError, match='no direct connection'):
		get_proxy_server(use_proxy=False, env_name='AGENTROUTER_PROXY_URL', required=True)


def test_dedicated_and_shared_routes_are_separate(monkeypatch):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://shared.example:7890')
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', ' http://dedicated.example:7891 ')
	assert get_proxy_server() == 'http://shared.example:7890'
	assert get_proxy_server(env_name='AGENTROUTER_PROXY_URL', required=True) == 'http://dedicated.example:7891'


@pytest.mark.parametrize(
	'proxy_url',
	[
		'proxy.example:7891',
		'https://subscription.example/sub?token=private',
		'http://proxy.example:invalid',
		'http://proxy.example:99999',
		'http://proxy.example:7891/#token',
		'http://bad host.example:7891',
		'http://',
		'socks5://proxy.example:1080',
		'http://[invalid-ipv6:7891',
	],
)
def test_invalid_proxy_errors_do_not_echo_private_values(monkeypatch, proxy_url):
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', proxy_url)
	with pytest.raises(ProxyConfigurationError, match='valid HTTP') as captured:
		get_proxy_server(env_name='AGENTROUTER_PROXY_URL', required=True)
	assert proxy_url not in str(captured.value)


def test_browser_proxy_authentication_is_separate_from_server(monkeypatch):
	proxy_url = 'http://test%40user:p%3Aa%40ss@proxy.example:8123'
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', proxy_url)
	assert get_proxy_server(env_name='AGENTROUTER_PROXY_URL', required=True) == proxy_url
	assert get_playwright_proxy(env_name='AGENTROUTER_PROXY_URL', required=True) == {
		'server': 'http://proxy.example:8123',
		'username': 'test@user',
		'password': 'p:a@ss',
	}


def test_browser_proxy_supports_ipv6(monkeypatch):
	monkeypatch.setenv('AGENTROUTER_PROXY_URL', 'http://[::1]:7891')
	assert get_playwright_proxy(env_name='AGENTROUTER_PROXY_URL') == {'server': 'http://[::1]:7891'}
