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


def main() -> int:
	if not os.getenv('PROXY_SUBSCRIPTION_URL', '').strip():
		print('PROXY_DIAGNOSTIC=' + json.dumps({'subscription_configured': False}))
		return 2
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
