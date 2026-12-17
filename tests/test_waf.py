"""Tests for optional on-demand CloakBrowser WAF cookie acquisition."""

import builtins
import sys
from types import SimpleNamespace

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
	async def fake_async(login_url, required_cookies, *, use_proxy=False, timeout_ms=waf.DEFAULT_WAF_TIMEOUT_MS):
		assert login_url == 'https://anyrouter.top/sign-in'
		assert list(required_cookies) == ['acw_tc']
		assert use_proxy is True
		return {'acw_tc': 'ok'}

	monkeypatch.setattr(waf, 'get_waf_cookies_async', fake_async)
	assert waf.fetch_waf_cookies('https://anyrouter.top/sign-in', ['acw_tc'], use_proxy=True) == {'acw_tc': 'ok'}
