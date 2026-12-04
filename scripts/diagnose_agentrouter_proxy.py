import argparse
import base64
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit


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


def explain_subscription(metadata: dict) -> str:
	if metadata.get('install_link'):
		return 'AgentRouter 填入的是客户端导入链接，请改为 HTTP(S) 的 Clash/Mihomo 订阅下载链接。'
	if not metadata.get('http_url'):
		return 'AgentRouter 专用订阅地址格式错误，请填写完整的 HTTP(S) 订阅下载链接。'
	if metadata.get('local_address'):
		return 'AgentRouter 专用订阅指向本地或内网地址，GitHub 云端无法访问你的电脑，请更换为云端可访问的订阅链接。'
	content = metadata.get('content') or {}
	if content.get('html'):
		return 'AgentRouter 已有订阅文件是网页 HTML，可能是服务商安全拦截、登录或验证页，不能仅凭此认定链接错误。请先停止自动拉取并联系服务商确认；若订阅已重置，旧链接已失效。'
	status = metadata.get('http_status')
	if status in {401, 403}:
		return f'AgentRouter 专用订阅下载被拒绝（HTTP {status}），请检查订阅权限、有效期和云端访问限制。'
	if isinstance(status, int) and status >= 400:
		return f'AgentRouter 专用订阅下载失败（HTTP {status}），请检查订阅链接是否有效。'
	if metadata.get('fetch_error_type'):
		return 'AgentRouter 专用订阅无法从云端下载，请检查订阅服务的网络连接和证书。'
	return '本次仅被动检查本地配置，未请求订阅或目标站点，无法确认连通性。请先确认服务商允许云端自动使用。'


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
	parser = argparse.ArgumentParser(description='被动检查 AgentRouter 配置及已有日志，不请求订阅或启动代理。')
	parser.add_argument('--explain-only', action='store_true', help='兼容选项；所有模式均只读取本地配置和已有日志。')
	parser.parse_args(argv)
	if not os.getenv('PROXY_SUBSCRIPTION_URL', '').strip():
		print('PROXY_DIAGNOSTIC=' + json.dumps({'subscription_configured': False, 'network_requests': False}))
		return 2
	metadata = subscription_metadata(os.environ['PROXY_SUBSCRIPTION_URL'])
	result = {
		'subscription_configured': True,
		'network_requests': False,
		'proxy_enabled': os.getenv('AGENTROUTER_PROXY_ENABLED') == 'true',
		'subscription_metadata': metadata,
	}
	try:
		if os.getenv('PROXY_DIR'):
			directory = Path(os.environ['PROXY_DIR'])
			engine_path = directory / 'mihomo.log'
			engine_log = engine_path.read_text(encoding='utf-8', errors='replace') if engine_path.is_file() else ''
			setup_log = ''
			if os.getenv('RUNNER_TEMP'):
				setup_path = Path(os.environ['RUNNER_TEMP']) / 'agentrouter-proxy-setup.log'
				if setup_path.is_file():
					setup_log = setup_path.read_text(encoding='utf-8', errors='replace')
			result.update(classify(setup_log, engine_log))
			provider_path = directory / 'subscription.yaml'
			result['subscription_file_present'] = provider_path.is_file()
			if provider_path.is_file():
				metadata['content'] = subscription_content_metadata(provider_path.read_bytes())
	except OSError as error:
		result['local_read_error_type'] = type(error).__name__
	print('PROXY_DIAGNOSTIC=' + json.dumps(result, sort_keys=True))
	print('::warning::' + explain_subscription(metadata) + '其他平台继续执行。')
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
