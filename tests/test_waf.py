"""Tests for on-demand WAF cookie acquisition."""

import builtins
import sys
from types import SimpleNamespace

import httpx
import pytest

from utils import waf


@pytest.mark.asyncio
async def test_missing_cloakbrowser_raises_actionable_error(monkeypatch):
	monkeypatch.delitem(sys.modules, 'cloakbrowser', raising=False)
	real_import = builtins.__import__

	def fake_import(name, *args, **kwargs):
		if name == 'cloakbrowser':
			raise ImportError('No module named cloakbrowser')
		return real_import(name, *args, **kwargs)

	monkeypatch.setattr(builtins, '__import__', fake_import)
	with pytest.raises(waf.WafError, match='cloakbrowser'):
		await waf.get_waf_cookies_async('https://anyrouter.top/sign-in', ['acw_tc'])


@pytest.mark.asyncio
async def test_empty_cookie_names_rejected():
	with pytest.raises(waf.WafError, match='为空'):
		await waf.get_waf_cookies_async('https://anyrouter.top/sign-in', [])


@pytest.mark.asyncio
async def test_get_waf_cookies_polls_and_passes_proxy(monkeypatch):
	monkeypatch.setenv('CHECKIN_PROXY_URL', 'http://127.0.0.1:7890')
	monkeypatch.setenv('WAF_HEADLESS', 'false')
	launch_calls = []
	cookie_batches = iter(
		[
			[{'name': 'acw_tc', 'value': 'v1'}],
			[{'name': 'acw_tc', 'value': 'v1'}, {'name': 'acw_sc__v2', 'value': 'v2'}, {'name': 'other', 'value': 'x'}],
		]
	)

	class FakeContext:
		async def cookies(self, urls=None):
			assert urls == ['https://agentrouter.org/login']
			return next(cookie_batches)

	class FakePage:
		def __init__(self):
			self.context = FakeContext()
			self.goto_args = None

		async def goto(self, url, **kwargs):
			self.goto_args = (url, kwargs)

		async def wait_for_function(self, script, **kwargs):
			return True

	class FakeBrowser:
		def __init__(self):
			self.closed = False
			self.page = FakePage()

		async def new_page(self):
			return self.page

		async def close(self):
			self.closed = True

	browser = FakeBrowser()

	async def fake_launch_async(**kwargs):
		launch_calls.append(kwargs)
		return browser

	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=fake_launch_async))
	result = await waf.get_waf_cookies_async(
		'https://agentrouter.org/login',
		['acw_tc', 'acw_sc__v2'],
		use_proxy=True,
		timeout_ms=5_000,
	)
	assert result == {'acw_tc': 'v1', 'acw_sc__v2': 'v2'}
	assert launch_calls == [{'headless': False, 'proxy': {'server': 'http://127.0.0.1:7890'}}]
	assert browser.closed is True


@pytest.mark.asyncio
async def test_missing_waf_cookie_reports_names_without_values_and_closes_browser(monkeypatch):
	class FakeContext:
		async def cookies(self, urls=None):
			return [{'name': 'acw_tc', 'value': 'SECRET_COOKIE_VALUE'}]

	class FakePage:
		def __init__(self):
			self.context = FakeContext()

		async def goto(self, url, **kwargs):
			return None

		async def wait_for_function(self, script, **kwargs):
			return True

	class FakeBrowser:
		def __init__(self):
			self.closed = False

		async def new_page(self):
			return FakePage()

		async def close(self):
			self.closed = True

	browser = FakeBrowser()

	async def fake_launch_async(**kwargs):
		return browser

	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace(launch_async=fake_launch_async))
	with pytest.raises(waf.WafError) as error:
		await waf.get_waf_cookies_async(
			'https://anyrouter.top/sign-in',
			['acw_tc', 'acw_sc__v2'],
			timeout_ms=100,
		)
	assert 'acw_sc__v2' in str(error.value)
	assert 'SECRET_COOKIE_VALUE' not in str(error.value)
	assert browser.closed is True


def test_fetch_waf_cookies_sync_wrapper(monkeypatch):
	def fake_http(
		login_url, required_cookies, *, use_proxy=False, timeout_ms=waf.DEFAULT_WAF_TIMEOUT_MS, transport=None
	):
		assert login_url == 'https://anyrouter.top/sign-in'
		assert list(required_cookies) == ['acw_tc']
		assert use_proxy is True
		return {'acw_tc': 'ok'}

	monkeypatch.setattr(waf, 'fetch_acw_cookies', fake_http)
	monkeypatch.setattr(waf, 'get_waf_cookies_async', lambda *a, **kw: pytest.fail('browser fallback should not run'))
	assert waf.fetch_waf_cookies('https://anyrouter.top/sign-in', ['acw_tc'], use_proxy=True) == {'acw_tc': 'ok'}


def test_compute_acw_sc_v2_matches_aliyun_challenge():
	assert (
		waf.compute_acw_sc_v2('CDB64F09DCFBB2514DA7ECF479B624521AB4B0C1') == '6b2406a0cd207bc97deacc2a1e2abd066336a8c1'
	)


def test_fetch_acw_cookies_solves_challenge_and_verifies():
	requests = []
	challenge = "<html><script>var arg1='CDB64F09DCFBB2514DA7ECF479B624521AB4B0C1';</script></html>"

	def handle(request):
		requests.append((str(request.url), request.headers.get('cookie', '')))
		if len(requests) == 1:
			return httpx.Response(
				200,
				text=challenge,
				headers={'Content-Type': 'text/html; charset=utf-8', 'Set-Cookie': 'acw_tc=abc; Path=/; HttpOnly'},
			)
		assert 'acw_sc__v2=6b2406a0cd207bc97deacc2a1e2abd066336a8c1' in request.headers.get('cookie', '')
		return httpx.Response(
			200,
			json={'success': True},
			headers={'Content-Type': 'application/json', 'Set-Cookie': 'cdn_sec_tc=def; Path=/'},
		)

	cookies = waf.fetch_acw_cookies(
		'https://anyrouter.top/sign-in',
		['acw_tc', 'cdn_sec_tc', 'acw_sc__v2'],
		transport=httpx.MockTransport(handle),
	)
	assert cookies == {
		'acw_tc': 'abc',
		'cdn_sec_tc': 'def',
		'acw_sc__v2': '6b2406a0cd207bc97deacc2a1e2abd066336a8c1',
	}
	assert len(requests) == 2


def test_fetch_acw_cookies_without_challenge_returns_regular_cookies():
	def handle(request):
		return httpx.Response(
			200,
			json={'success': True},
			headers={'Content-Type': 'application/json', 'Set-Cookie': 'acw_tc=abc; Path=/'},
		)

	cookies = waf.fetch_acw_cookies(
		'https://agentrouter.org/login',
		['acw_tc'],
		transport=httpx.MockTransport(handle),
	)
	assert cookies == {'acw_tc': 'abc'}


def test_fetch_waf_cookies_falls_back_to_browser_with_license(monkeypatch):
	monkeypatch.setenv('CLOAKBROWSER_LICENSE_KEY', 'cb_test')
	monkeypatch.setitem(sys.modules, 'cloakbrowser', SimpleNamespace())
	monkeypatch.setattr(waf, 'fetch_acw_cookies', lambda *a, **kw: (_ for _ in ()).throw(waf.WafError('HTTP 求解失败')))

	async def fake_async(login_url, required_cookies, *, use_proxy=False, timeout_ms=waf.DEFAULT_WAF_TIMEOUT_MS):
		assert login_url == 'https://anyrouter.top/sign-in'
		assert list(required_cookies) == ['acw_tc']
		assert use_proxy is True
		return {'acw_tc': 'ok'}

	monkeypatch.setattr(waf, 'get_waf_cookies_async', fake_async)
	assert waf.fetch_waf_cookies('https://anyrouter.top/sign-in', ['acw_tc'], use_proxy=True) == {'acw_tc': 'ok'}


def test_fetch_waf_cookies_without_license_reports_http_error(monkeypatch):
	monkeypatch.delenv('CLOAKBROWSER_LICENSE_KEY', raising=False)
	monkeypatch.setattr(waf, 'fetch_acw_cookies', lambda *a, **kw: (_ for _ in ()).throw(waf.WafError('HTTP 求解失败')))
	monkeypatch.setattr(waf, '_cloakbrowser_ready', lambda: False)
	with pytest.raises(waf.WafError, match='CloakBrowser 许可证'):
		waf.fetch_waf_cookies('https://anyrouter.top/sign-in', ['acw_tc'])
