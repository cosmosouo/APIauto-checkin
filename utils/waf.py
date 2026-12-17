"""On-demand WAF cookie acquisition: pure-Python acw_sc__v2 solver with optional CloakBrowser fallback."""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import Sequence
from pathlib import Path

import httpx

from utils.proxy import get_playwright_proxy, get_proxy_server

DEFAULT_WAF_TIMEOUT_MS = 30_000
ACW_SC_V2_COOKIE = 'acw_sc__v2'
_ACW_SC_V2_KEY = '3000176000856006061501533003690027800375'
_ACW_SC_V2_ORDER = (
	0xF,
	0x23,
	0x1D,
	0x18,
	0x21,
	0x10,
	0x1,
	0x26,
	0xA,
	0x9,
	0x13,
	0x1F,
	0x28,
	0x1B,
	0x16,
	0x17,
	0x19,
	0xD,
	0x6,
	0xB,
	0x27,
	0x12,
	0x14,
	0x8,
	0xE,
	0x15,
	0x20,
	0x1A,
	0x2,
	0x1E,
	0x7,
	0x4,
	0x11,
	0x5,
	0x3,
	0x1C,
	0x22,
	0x25,
	0xC,
	0x24,
)
_ACW_ARG1_PATTERN = re.compile(r"arg1\s*=\s*['\"]([0-9A-Fa-f]{40})['\"]")
BROWSER_USER_AGENT = (
	'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)
BROWSER_ACCEPT_LANGUAGE = 'zh-CN,zh;q=0.9,en;q=0.8'

_WAF_READY_JS = """() => {
	const text = document.body?.innerText || '';
	const blocked = /请进行验证|为了更好的访问体验|访问受限|Access denied|verify you are human/i.test(text);
	if (blocked) return false;
	const wafBlockers = document.querySelector(
		'iframe[src*="captcha"], iframe[src*="verify"], iframe[src*="slide"], .nc-container, #nocaptcha'
	);
	if (wafBlockers) {
		const rect = wafBlockers.getBoundingClientRect?.();
		if (rect && rect.width > 0 && rect.height > 0) return false;
	}
	return document.readyState !== 'loading';
}"""


class WafError(RuntimeError):
	"""Safe diagnostic raised when optional WAF cookie acquisition fails."""


def compute_acw_sc_v2(arg1: str) -> str:
	"""Compute the Aliyun ESA/Tengine acw_sc__v2 cookie from the challenge arg1 value."""
	if not isinstance(arg1, str) or not re.fullmatch(r'[0-9A-Fa-f]{40}', arg1):
		raise WafError('WAF arg1 参数格式无效。')
	permuted = [''] * len(_ACW_SC_V2_ORDER)
	for index, character in enumerate(arg1):
		for slot, position in enumerate(_ACW_SC_V2_ORDER):
			if position == index + 1:
				permuted[slot] = character
	joined = ''.join(permuted)
	return ''.join(
		f'{int(joined[index : index + 2], 16) ^ int(_ACW_SC_V2_KEY[index : index + 2], 16):02x}'
		for index in range(0, min(len(joined), len(_ACW_SC_V2_KEY)), 2)
	)


def _cookie_map(cookies: httpx.Cookies) -> dict[str, str]:
	return {cookie.name: cookie.value for cookie in cookies.jar if cookie.value}


def _cookie_names(required_cookies: Sequence[str]) -> tuple[str, ...]:
	names = tuple(dict.fromkeys(name.strip() for name in required_cookies if isinstance(name, str) and name.strip()))
	if not names:
		raise WafError('WAF Cookie 列表为空，无法执行 WAF 绕过。')
	return names


def fetch_acw_cookies(
	login_url: str,
	required_cookies: Sequence[str],
	*,
	use_proxy: bool = False,
	timeout_ms: int = DEFAULT_WAF_TIMEOUT_MS,
	transport: httpx.BaseTransport | None = None,
) -> dict[str, str]:
	"""Solve the acw_sc__v2 JS challenge over plain HTTP without launching a browser."""
	names = _cookie_names(required_cookies)
	proxy = get_proxy_server(use_proxy=use_proxy)
	timeout_seconds = max(5.0, min(timeout_ms / 1000, 30.0))
	client_kwargs: dict = {
		'timeout': httpx.Timeout(timeout_seconds, connect=min(8.0, timeout_seconds)),
		'follow_redirects': True,
		'trust_env': False,
		'headers': {
			'Accept': 'text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8',
			'Accept-Language': BROWSER_ACCEPT_LANGUAGE,
			'User-Agent': BROWSER_USER_AGENT,
		},
	}
	if transport is not None:
		client_kwargs['transport'] = transport
	elif proxy:
		client_kwargs['proxy'] = proxy

	try:
		with httpx.Client(**client_kwargs) as client:
			response = client.get(login_url)
			cookies = _cookie_map(client.cookies)
			match = _ACW_ARG1_PATTERN.search(response.text) if response.status_code == 200 else None
			if match:
				cookies[ACW_SC_V2_COOKIE] = compute_acw_sc_v2(match.group(1))
				client.cookies.set(ACW_SC_V2_COOKIE, cookies[ACW_SC_V2_COOKIE], domain=httpx.URL(login_url).host)
				verification = client.get(login_url)
				if _ACW_ARG1_PATTERN.search(verification.text):
					raise WafError('WAF Cookie 求解后仍被站点拦截，站点可能已升级验证方式。')
				cookies = _cookie_map(client.cookies)
	except httpx.HTTPError as error:
		raise WafError(f'WAF Cookie 获取请求失败（{type(error).__name__}）。') from error

	missing = [name for name in names if name != ACW_SC_V2_COOKIE and name not in cookies]
	if missing:
		raise WafError(f'未能获取全部 WAF Cookie（缺少: {", ".join(missing)}）。')
	selected = {name: cookies[name] for name in names if name in cookies}
	if ACW_SC_V2_COOKIE in cookies and ACW_SC_V2_COOKIE not in selected:
		selected[ACW_SC_V2_COOKIE] = cookies[ACW_SC_V2_COOKIE]
	if not selected:
		raise WafError('未能获取任何 WAF Cookie。')
	return selected


def _cloakbrowser_ready() -> bool:
	if not (
		os.getenv('CLOAKBROWSER_LICENSE_KEY', '').strip() or (Path.home() / '.cloakbrowser' / 'license.key').is_file()
	):
		return False
	try:
		import cloakbrowser  # noqa: F401
	except ImportError:
		return False
	return True


def _env_bool(name: str, default: bool) -> bool:
	raw = os.getenv(name)
	if raw is None or not raw.strip():
		return default
	return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


async def get_waf_cookies_async(
	login_url: str,
	required_cookies: Sequence[str],
	*,
	use_proxy: bool = False,
	timeout_ms: int = DEFAULT_WAF_TIMEOUT_MS,
) -> dict[str, str]:
	"""Open login_url in CloakBrowser until all required WAF cookies are set."""
	names = tuple(dict.fromkeys(name.strip() for name in required_cookies if isinstance(name, str) and name.strip()))
	if not names:
		raise WafError('WAF Cookie 列表为空，无法执行 WAF 绕过。')

	try:
		from cloakbrowser import launch_async
	except ImportError as error:
		raise WafError(
			'站点启用了 waf_cookies，但未安装可选依赖 cloakbrowser（请运行 uv sync --extra waf 并安装浏览器）。'
		) from error

	launch_kwargs: dict = {'headless': _env_bool('WAF_HEADLESS', True)}
	proxy = get_playwright_proxy(use_proxy=use_proxy)
	if proxy:
		launch_kwargs['proxy'] = proxy

	try:
		browser = await launch_async(**launch_kwargs)
	except Exception as error:
		raise WafError(f'无法启动 WAF 浏览器（{type(error).__name__}）。') from error

	try:
		page = await browser.new_page()
		await page.goto(login_url, wait_until='domcontentloaded', timeout=timeout_ms)
		try:
			await page.wait_for_function(_WAF_READY_JS, timeout=min(timeout_ms, 15_000))
		except Exception:  # nosec B110
			pass

		deadline = time.monotonic() + max(timeout_ms, 1_000) / 1000
		waf_cookies: dict[str, str] = {}
		while True:
			cookies = await page.context.cookies([login_url])
			waf_cookies = {
				str(cookie['name']): str(cookie['value'])
				for cookie in cookies
				if cookie.get('name') in names and cookie.get('value') not in (None, '')
			}
			missing = [name for name in names if name not in waf_cookies]
			if not missing:
				return waf_cookies
			if time.monotonic() >= deadline:
				raise WafError(f'未能获取全部 WAF Cookie（缺少: {", ".join(missing)}）。')
			await asyncio.sleep(0.5)
	except WafError:
		raise
	except Exception as error:
		raise WafError(f'获取 WAF Cookie 失败（{type(error).__name__}）。') from error
	finally:
		try:
			await browser.close()
		except Exception:  # nosec B110
			pass


def fetch_waf_cookies(
	login_url: str,
	required_cookies: Sequence[str],
	*,
	use_proxy: bool = False,
	timeout_ms: int = DEFAULT_WAF_TIMEOUT_MS,
	transport: httpx.BaseTransport | None = None,
) -> dict[str, str]:
	"""Fetch WAF cookies over HTTP first; fall back to CloakBrowser only when licensed."""
	names = _cookie_names(required_cookies)
	try:
		return fetch_acw_cookies(
			login_url,
			names,
			use_proxy=use_proxy,
			timeout_ms=timeout_ms,
			transport=transport,
		)
	except WafError as http_error:
		if not _cloakbrowser_ready():
			raise WafError(f'{http_error} 未检测到可用的 CloakBrowser 许可证，无法回退到浏览器求解。') from None
		return asyncio.run(
			get_waf_cookies_async(
				login_url,
				names,
				use_proxy=use_proxy,
				timeout_ms=timeout_ms,
			)
		)
