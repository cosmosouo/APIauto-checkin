import json

from scripts import diagnose_agentrouter_proxy as diagnostics
from scripts.diagnose_agentrouter_proxy import (
	classify,
	explain_subscription,
	subscription_content_metadata,
	subscription_metadata,
)


def test_diagnostics_recognize_download_failure():
	result = classify('[WARN] Failed to download mihomo v1.19.27', '')
	assert result['binary_download_failed'] is True
	assert result['engine_start_attempted'] is False


def test_diagnostics_recognize_rejected_http_health_check():
	result = classify('[INFO] Starting mihomo\n[DIAGNOSTIC] health_http_status=403', '')
	assert result['engine_start_attempted'] is True
	assert result['health_http_statuses'] == ['403']
	assert result['proxy_ready'] is False


def test_diagnostics_do_not_echo_private_log_details():
	result = classify(
		'[INFO] Starting mihomo on 127.0.0.1:7891',
		'Initial proxy provider subscription error: https://private.example/sub?token=PRIVATE_TOKEN status code: 403',
	)
	assert result['subscription_error'] is True
	assert result['engine_http_statuses'] == ['403']
	assert 'PRIVATE_TOKEN' not in json.dumps(result)
	assert 'private.example' not in json.dumps(result)


def test_diagnostics_distinguish_network_and_config_errors():
	result = classify('', 'yaml: unmarshal error\ni/o timeout\nx509: certificate verify failed')
	assert result['config_error'] is True
	assert result['network_timeout'] is True
	assert result['tls_error'] is True


def test_missing_provider_proxies_field_is_recognized():
	result = classify('', 'Initial proxy provider subscription error: file must have a `proxies` field')
	assert result['subscription_format_error'] is True


def test_url_metadata_does_not_expose_subscription_url():
	value = 'https://private.example/sub?token=PRIVATE_TOKEN'
	metadata = subscription_metadata(value)
	assert metadata['http_url'] is True
	assert metadata['local_address'] is False
	assert 'PRIVATE_TOKEN' not in json.dumps(metadata)
	assert 'private.example' not in json.dumps(metadata)


def test_install_links_are_distinguished_from_subscription_urls():
	metadata = subscription_metadata('clash://install-config?url=https%3A%2F%2Fprivate.example')
	assert metadata['install_link'] is True
	assert metadata['http_url'] is False


def test_loopback_urls_are_reported():
	assert subscription_metadata('http://127.0.0.1:7890')['local_address'] is True


def test_subscription_content_reports_only_format():
	metadata = subscription_content_metadata(b'proxies:\n  - name: PRIVATE_NODE\n')
	assert metadata['has_proxies_field'] is True
	assert 'PRIVATE_NODE' not in json.dumps(metadata)
	assert subscription_content_metadata(b'<!DOCTYPE html><html>PRIVATE_TOKEN</html>')['html'] is True


def test_base64_node_list_is_identified():
	metadata = subscription_content_metadata(b'dm1lc3M6Ly9QUklWQVRFX05PREU=')
	assert metadata['base64_node_list'] is True
	assert metadata['has_proxies_field'] is False


def test_html_subscription_has_actionable_warning():
	message = explain_subscription({'http_url': True, 'http_status': 200, 'content': {'html': True}})
	assert 'HTML' in message
	assert 'AGENTROUTER_PROXY_SUBSCRIPTION_URL' in message
	assert '下载链接' in message


def test_subscription_access_errors_are_distinguished():
	assert '被拒绝（HTTP 403）' in explain_subscription({'http_url': True, 'http_status': 403})
	assert '下载失败（HTTP 404）' in explain_subscription({'http_url': True, 'http_status': 404})
	assert '客户端导入链接' in explain_subscription({'install_link': True, 'http_url': False})


def test_explanation_does_not_start_proxy_or_print_subscription(monkeypatch, capsys):
	monkeypatch.setenv('PROXY_SUBSCRIPTION_URL', 'https://private.example/sub?token=PRIVATE_TOKEN')
	monkeypatch.setattr(
		diagnostics,
		'inspect_subscription',
		lambda value: {'http_url': True, 'http_status': 200, 'content': {'html': True}},
	)
	assert diagnostics.main(['--explain-only']) == 0
	output = capsys.readouterr().out
	assert '::warning::' in output
	assert 'HTML' in output
	assert 'PRIVATE_TOKEN' not in output
	assert 'private.example' not in output
