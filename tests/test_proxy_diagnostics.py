import json

from scripts.diagnose_agentrouter_proxy import classify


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
