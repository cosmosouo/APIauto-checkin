import argparse
import base64
import ipaddress
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener


def subscription_metadata(value: str) -> dict:
	result = {'contains_line_break': '\n' in value or '\r' in value}
	try:
		parsed = urlsplit(value.strip())
		result['http_url'] = parsed.scheme in {'http', 'https'} and bool(parsed.hostname)
		result['install_link'] = parsed.scheme in {'clash', 'clash-meta', 'mihomo', 'clash-verge'}
		result['surrounding_quotes'] = value.strip().startswith(('"', "'"))
		result['local_address'] = parsed.hostname in {'localhost', '0.0.0.0'}
		try:
			address = ipaddress.ip_address(parsed.hostname or '')
			result['local_address'] = address.is_loopback or address.is_private or address.is_unspecified
		except ValueError:
			pass
	except ValueError:
		result['http_url'] = False
	return result


def subscription_content_metadata(payload: bytes) -> dict:
	text = payload.decode('utf-8', errors='replace').lstrip('\ufeff \r\n\t')
	result = {
		'bytes': len(payload),
		'html': text.lower().startswith(('<!doctype html', '<html')),
		'has_proxies_field': bool(re.search(r'(?m)^proxies\s*:', text)),
		'has_proxy_providers_field': bool(re.search(r'(?m)^proxy-providers\s*:', text)),
		'json': text.startswith(('{', '[')),
		'node_uri_list': bool(re.match(r'(?:ss|ssr|vmess|vless|trojan|hysteria2|hy2|tuic)://', text)),
	}
	try:
		compact = re.sub(r'\s+', '', text)
		decoded = base64.b64decode(compact + '=' * (-len(compact) % 4), validate=True)
		result['base64_node_list'] = bool(re.match(rb'(?:ss|ssr|vmess|vless|trojan|hysteria2|hy2|tuic)://', decoded))
	except ValueError:
		result['base64_node_list'] = False
	return result


def inspect_subscription(value: str) -> dict:
	metadata = subscription_metadata(value)
	if not metadata.get('http_url') or metadata.get('local_address'):
		return metadata
	try:
		request = Request(value.strip(), headers={'User-Agent': 'clash.meta'})
		with build_opener(ProxyHandler({})).open(request, timeout=30) as response:
			metadata['http_status'] = response.status
			metadata['content'] = subscription_content_metadata(response.read(2 * 1024 * 1024))
	except HTTPError as error:
		metadata['http_status'] = error.code
	except Exception as error:
		metadata['fetch_error_type'] = type(error).__name__
	return metadata


def explain_subscription(metadata: dict) -> str:
	if metadata.get('install_link'):
		return 'AgentRouter 填入的是客户端导入链接，请改为 HTTP(S) 的 Clash/Mihomo 订阅下载链接。'
	if not metadata.get('http_url'):
		return 'AgentRouter 专用订阅地址格式错误，请填写完整的 HTTP(S) 订阅下载链接。'
	if metadata.get('local_address'):
		return 'AgentRouter 专用订阅指向本地或内网地址，GitHub 云端无法访问你的电脑，请更换为云端可访问的订阅链接。'
	content = metadata.get('content') or {}
	if content.get('html'):
		return 'AgentRouter 专用订阅返回网页 HTML，而非代理节点配置。请将 AGENTROUTER_PROXY_SUBSCRIPTION_URL 改为真正的 Clash/Mihomo 订阅下载链接。'
	status = metadata.get('http_status')
	if status in {401, 403}:
		return f'AgentRouter 专用订阅下载被拒绝（HTTP {status}），请检查订阅权限、有效期和云端访问限制。'
	if isinstance(status, int) and status >= 400:
		return f'AgentRouter 专用订阅下载失败（HTTP {status}），请检查订阅链接是否有效。'
	if metadata.get('fetch_error_type'):
		return 'AgentRouter 专用订阅无法从云端下载，请检查订阅服务的网络连接和证书。'
	return 'AgentRouter 代理未通过目标站点连通性检查，请检查订阅节点和目标站点状态。'


def classify(setup_log: str, engine_log: str) -> dict:
	combined = (setup_log + '\n' + engine_log).lower()
	return {
		'binary_download_failed': 'failed to download mihomo' in combined,
		'engine_start_attempted': 'starting mihomo' in combined,
		'proxy_ready': '[success] proxy is ready:' in combined,
		'health_http_statuses': sorted(set(re.findall(r'health_http_status=(\d{3})', setup_log))),
		'config_error': any(
			marker in combined for marker in ('parse config', 'unmarshal', 'yaml:', 'configuration file test failed')
		),
		'subscription_error': any(
			marker in combined
			for marker in (
				'initial proxy provider',
				'initial compatible provider',
				'subscription error',
				'proxy provider subscription',
			)
		),
		'subscription_format_error': any(
			marker in combined
			for marker in (
				'proxy set',
				'proxy-set',
				'proxy provider parse',
				'file format invalid',
				'not contain proxies',
				'file must have a `proxies` field',
				"file doesn't have any proxy",
				'provider need one proxy at least',
			)
		),
		'dns_error': any(marker in combined for marker in ('no such host', 'dns resolve failed', 'dns error')),
		'network_timeout': any(
			marker in combined for marker in ('i/o timeout', 'context deadline exceeded', 'timed out')
		),
		'connection_refused': 'connection refused' in combined,
		'tls_error': any(marker in combined for marker in ('x509:', 'tls handshake', 'certificate verify failed')),
		'engine_http_statuses': sorted(
			set(re.findall(r'(?:status(?: code)?|http error)[^\d\n]{0,40}(\d{3})', engine_log.lower()))
		),
		'unsupported_protocol': 'unsupported protocol scheme' in combined,
		'invalid_url': any(
			marker in combined
			for marker in ('invalid url', 'missing protocol', 'invalid control character', 'no host in request')
		),
	}


def main(argv=None) -> int:
	parser = argparse.ArgumentParser(description='安全诊断 AgentRouter 专用代理，不输出订阅内容。')
	parser.add_argument('--explain-only', action='store_true', help='仅解释订阅配置问题，不启动代理。')
	arguments = parser.parse_args(argv)
	if not os.getenv('PROXY_SUBSCRIPTION_URL', '').strip():
		print('PROXY_DIAGNOSTIC=' + json.dumps({'subscription_configured': False}))
		return 2
	if arguments.explain_only:
		metadata = inspect_subscription(os.environ['PROXY_SUBSCRIPTION_URL'])
		print('PROXY_SUBSCRIPTION_DIAGNOSTIC=' + json.dumps(metadata, sort_keys=True))
		print('::warning::' + explain_subscription(metadata) + '其他平台继续执行。')
		return 0
	root = Path(__file__).resolve().parent.parent
	directory = Path(os.environ['PROXY_DIR'])
	environment = dict(os.environ, PROXY_DIAGNOSTICS='true')
	try:
		process = subprocess.run(
			['bash', str(root / 'scripts/setup_mihomo_proxy.sh')],
			env=environment,
			capture_output=True,
			text=True,
			timeout=600,
		)
		setup_log = process.stdout + process.stderr
		engine_path = directory / 'mihomo.log'
		engine_log = engine_path.read_text(encoding='utf-8', errors='replace') if engine_path.exists() else ''
		result = classify(setup_log, engine_log)
		result['subscription_metadata'] = inspect_subscription(os.environ['PROXY_SUBSCRIPTION_URL'])
		if process.returncode:
			print('::warning::' + explain_subscription(result['subscription_metadata']))
		result['setup_returncode'] = process.returncode
		provider_path = directory / 'subscription.yaml'
		result['subscription_file_present'] = provider_path.is_file()
		if provider_path.is_file():
			provider = provider_path.read_bytes()
			result['subscription_bytes'] = len(provider)
			result['subscription_looks_like_html'] = provider.lstrip().lower().startswith((b'<!doctype html', b'<html'))
		print('PROXY_DIAGNOSTIC=' + json.dumps(result, sort_keys=True))
		return int(process.returncode != 0)
	except Exception as error:
		print('PROXY_DIAGNOSTIC=' + json.dumps({'diagnostic_error_type': type(error).__name__}))
		return 1
	finally:
		subprocess.run(
			['bash', str(root / 'scripts/stop_mihomo_proxy.sh')],
			env=environment,
			capture_output=True,
			timeout=15,
		)


if __name__ == '__main__':
	raise SystemExit(main())
