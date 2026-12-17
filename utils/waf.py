"""Optional on-demand WAF cookie acquisition via CloakBrowser."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Sequence

from utils.proxy import get_playwright_proxy

DEFAULT_WAF_TIMEOUT_MS = 30_000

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
) -> dict[str, str]:
	"""Synchronous entry point for fetching WAF cookies on demand."""
	return asyncio.run(
		get_waf_cookies_async(
			login_url,
			required_cookies,
			use_proxy=use_proxy,
			timeout_ms=timeout_ms,
		)
	)
