"""代理配置：读取环境变量并供浏览器 / HTTP 客户端使用。"""

from __future__ import annotations

import os
from urllib.parse import unquote, urlsplit


class ProxyConfigurationError(ValueError):
	"""代理配置缺失或格式不受支持。"""


def get_proxy_server(
	*, use_proxy: bool = True, env_name: str = 'CHECKIN_PROXY_URL', required: bool = False
) -> str | None:
	"""读取指定平台的代理；必需代理缺失时禁止回退到直连。"""
	if not use_proxy and not required:
		return None
	server = os.getenv(env_name, '').strip()
	if not server:
		if required:
			raise ProxyConfigurationError(f'{env_name} is required; no direct connection will be attempted')
		return None
	try:
		parsed = urlsplit(server)
		if (
			parsed.scheme not in {'http', 'https'}
			or not parsed.hostname
			or parsed.path not in {'', '/'}
			or parsed.query
			or parsed.fragment
			or any(character.isspace() for character in server)
		):
			raise ValueError
		parsed.port
	except ValueError:
		raise ProxyConfigurationError(f'{env_name} must be a valid HTTP(S) proxy URL') from None
	return server


def get_playwright_proxy(
	*, use_proxy: bool = True, env_name: str = 'CHECKIN_PROXY_URL', required: bool = False
) -> dict[str, str] | None:
	server = get_proxy_server(use_proxy=use_proxy, env_name=env_name, required=required)
	if not server:
		return None
	parsed = urlsplit(server)
	proxy = {'server': f'{parsed.scheme}://{parsed.netloc.rsplit("@", 1)[-1]}'}
	if parsed.username is not None:
		proxy['username'] = unquote(parsed.username)
		proxy['password'] = unquote(parsed.password or '')
	return proxy
