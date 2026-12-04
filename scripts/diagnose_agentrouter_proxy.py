import json
import os
import re
import subprocess
from pathlib import Path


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
			)
		),
		'dns_error': any(marker in combined for marker in ('no such host', 'dns resolve failed', 'dns error')),
		'network_timeout': any(
			marker in combined for marker in ('i/o timeout', 'context deadline exceeded', 'timed out')
		),
		'connection_refused': 'connection refused' in combined,
		'tls_error': any(marker in combined for marker in ('x509:', 'tls handshake', 'certificate verify failed')),
		'engine_http_statuses': sorted(set(re.findall(r'(?:status(?: code)?|http error)[:= ]+(\d{3})', combined))),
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
