import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / 'scripts'
pytestmark = pytest.mark.skipif(sys.platform == 'win32' or not shutil.which('bash'), reason='Linux shell integration')


@pytest.fixture
def proxy_environment(tmp_path):
	bin_dir = tmp_path / 'bin'
	bin_dir.mkdir()
	archive = tmp_path / 'mihomo.gz'
	archive.write_bytes(gzip.compress(b'#!/usr/bin/env bash\nexec /bin/sleep 60\n'))
	curl = bin_dir / 'curl'
	curl.write_text(
		f'#!{sys.executable}\n'
		'import json, os, shutil, sys\n'
		'from pathlib import Path\n'
		'arguments = sys.argv[1:]\n'
		'with Path(os.environ["TEST_CURL_LOG"]).open("a") as stream:\n'
		'    stream.write(json.dumps(arguments) + "\\n")\n'
		'if any("github.com/MetaCubeX/mihomo/releases/" in argument for argument in arguments):\n'
		'    shutil.copyfile(os.environ["TEST_MIHOMO_ARCHIVE"], arguments[arguments.index("-o") + 1])\n'
		'else:\n'
		'    sys.exit(int(os.environ.get("TEST_HEALTH_STATUS", "0")))\n',
		encoding='utf-8',
	)
	curl.chmod(0o700)
	sleep = bin_dir / 'sleep'
	sleep.write_text('#!/usr/bin/env bash\nexit 0\n', encoding='utf-8')
	sleep.chmod(0o700)
	environment = {
		key: value
		for key, value in os.environ.items()
		if not key.startswith('PROXY_') and key not in {'GITHUB_ENV', 'RUNNER_TEMP', 'AGENTROUTER_PROXY_ENABLED'}
	}
	environment.update(
		PATH=str(bin_dir) + os.pathsep + environment['PATH'],
		RUNNER_TEMP=str(tmp_path),
		GITHUB_ENV=str(tmp_path / 'github.env'),
		PROXY_SUBSCRIPTION_URL='https://subscription.example/clash?token=private&name="quoted"',
		PROXY_TEST_URL='https://agentrouter.org/api/status',
		PROXY_REQUIRED='true',
		PROXY_TEST_ATTEMPTS='1',
		PROXY_TEST_TIMEOUT='1',
		TEST_MIHOMO_ARCHIVE=str(archive),
		TEST_CURL_LOG=str(tmp_path / 'curl.log'),
	)
	yield environment
	for directory in ('checkin-proxy', 'agentrouter-proxy'):
		cleanup_env = dict(environment, PROXY_DIR=str(tmp_path / directory))
		subprocess.run(
			['bash', str(SCRIPTS / 'stop_mihomo_proxy.sh')], env=cleanup_env, capture_output=True, timeout=10
		)


@pytest.mark.parametrize('dedicated', [False, True])
def test_setup_exports_only_selected_proxy(proxy_environment, dedicated):
	environment = proxy_environment
	if dedicated:
		environment.update(
			AGENTROUTER_PROXY_ENABLED='true',
			PROXY_DIR=str(Path(environment['RUNNER_TEMP']) / 'agentrouter-proxy'),
			PROXY_PORT='7891',
			PROXY_OUTPUT_ENV='AGENTROUTER_PROXY_URL',
		)
	result = subprocess.run(
		['bash', str(SCRIPTS / 'setup_mihomo_proxy.sh')],
		env=environment,
		capture_output=True,
		text=True,
		timeout=15,
	)
	assert result.returncode == 0, result.stdout + result.stderr
	expected_name = 'AGENTROUTER_PROXY_URL' if dedicated else 'CHECKIN_PROXY_URL'
	expected_port = '7891' if dedicated else '7890'
	assert Path(environment['GITHUB_ENV']).read_text() == f'{expected_name}=http://127.0.0.1:{expected_port}\n'
	directory = Path(environment['RUNNER_TEMP']) / ('agentrouter-proxy' if dedicated else 'checkin-proxy')
	config = (directory / 'config.yaml').read_text()
	assert json.dumps(environment['PROXY_SUBSCRIPTION_URL']) in config
	assert json.dumps(environment['PROXY_TEST_URL']) in config
	assert 'empty-fallback: REJECT' in config
	assert environment['PROXY_SUBSCRIPTION_URL'] not in result.stdout + result.stderr
	assert (directory / 'config.yaml').stat().st_mode & 0o077 == 0
	calls = [json.loads(line) for line in Path(environment['TEST_CURL_LOG']).read_text().splitlines()]
	assert calls[-1][calls[-1].index('-x') + 1] == f'http://127.0.0.1:{expected_port}'
	assert environment['PROXY_TEST_URL'] in calls[-1]


def test_failed_health_check_never_exports_proxy(proxy_environment):
	proxy_environment['TEST_HEALTH_STATUS'] = '7'
	result = subprocess.run(
		['bash', str(SCRIPTS / 'setup_mihomo_proxy.sh')],
		env=proxy_environment,
		capture_output=True,
		text=True,
		timeout=15,
	)
	assert result.returncode == 1
	assert not Path(proxy_environment['GITHUB_ENV']).exists()


@pytest.mark.parametrize('enabled', [None, '', 'false', 'TRUE', 'true '])
def test_paused_agentrouter_does_not_download_or_start_proxy(proxy_environment, enabled):
	proxy_environment['PROXY_OUTPUT_ENV'] = 'AGENTROUTER_PROXY_URL'
	if enabled is not None:
		proxy_environment['AGENTROUTER_PROXY_ENABLED'] = enabled
	result = subprocess.run(
		['bash', str(SCRIPTS / 'setup_mihomo_proxy.sh')],
		env=proxy_environment,
		capture_output=True,
		text=True,
		timeout=15,
	)
	assert result.returncode == 0
	assert 'paused' in result.stdout
	assert not Path(proxy_environment['TEST_CURL_LOG']).exists()
	assert not Path(proxy_environment['GITHUB_ENV']).exists()
	assert not (Path(proxy_environment['RUNNER_TEMP']) / 'checkin-proxy').exists()
	assert proxy_environment['PROXY_SUBSCRIPTION_URL'] not in result.stdout + result.stderr


def test_setup_without_subscription_skips_download(proxy_environment):
	proxy_environment.pop('PROXY_SUBSCRIPTION_URL')
	result = subprocess.run(
		['bash', str(SCRIPTS / 'setup_mihomo_proxy.sh')],
		env=proxy_environment,
		capture_output=True,
		timeout=15,
	)
	assert result.returncode == 0
	assert not Path(proxy_environment['TEST_CURL_LOG']).exists()
	assert not Path(proxy_environment['GITHUB_ENV']).exists()
