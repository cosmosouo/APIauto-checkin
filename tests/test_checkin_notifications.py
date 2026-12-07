from unittest.mock import AsyncMock, MagicMock

import pytest

import checkin
from utils.config import AccountConfig


def user_info(quota=10.0, used=2.0):
	return {'success': True, 'quota': quota, 'used_quota': used, 'display': f'Balance: ${quota}'}


@pytest.fixture
def notification_run(monkeypatch):
	monkeypatch.setenv('CHECKIN_NOTIFY_ALWAYS', 'true')
	monkeypatch.setenv('DEBUG_MODE', 'false')
	monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/checkin')
	monkeypatch.setenv('GITHUB_RUN_ID', '12345')
	monkeypatch.delenv('PROVIDERS', raising=False)
	monkeypatch.delenv('CHECKIN_PROVIDER', raising=False)
	sent = MagicMock()
	monkeypatch.setattr(checkin.notify, 'push_message', sent)
	monkeypatch.setattr(checkin, 'save_balance_hash', MagicMock())

	async def run(results, names=None, *, changed=False):
		accounts = [
			AccountConfig(cookies={'session': 'test'}, api_user='1', name=name)
			for name in (names or [f'test-{index}' for index in range(len(results))])
		]
		balances = {
			f'account_{index + 1}': {'quota': result[2]['quota'], 'used': result[2]['used_quota']}
			for index, result in enumerate(results)
			if result[2] and result[2].get('success')
		}
		previous_hash = 'old-balance' if changed else checkin.generate_balance_hash(balances)
		monkeypatch.setattr(checkin, 'load_accounts_config', lambda: accounts)
		monkeypatch.setattr(checkin, 'load_balance_hash', lambda: previous_hash)
		monkeypatch.setattr(checkin, 'check_in_account', AsyncMock(side_effect=results))
		with pytest.raises(SystemExit) as stopped:
			await checkin.main()
		return stopped.value.code

	return run, sent


@pytest.mark.asyncio
async def test_every_run_sends_results_when_balances_are_unchanged(notification_run):
	run, sent = notification_run
	assert await run([(True, user_info(), user_info())]) == 0
	sent.assert_called_once()
	message = sent.call_args.args[1]
	assert '[CHECK-IN] test-0' in message
	assert 'Success: 1/1' in message
	assert 'https://github.com/owner/checkin/actions/runs/12345' in message


@pytest.mark.asyncio
async def test_changed_balance_sends_only_one_summary(notification_run):
	run, sent = notification_run
	await run([(True, user_info(), user_info(11.0))], changed=True)
	sent.assert_called_once()
	assert '签到获得: +$1.00' in sent.call_args.args[1]


@pytest.mark.asyncio
async def test_summary_includes_failed_and_unchanged_successful_accounts(notification_run):
	run, sent = notification_run
	assert await run([(False, None, None), (True, user_info(), user_info())]) == 0
	message = sent.call_args.args[1]
	assert '[FAIL] test-0' in message
	assert '[CHECK-IN] test-1' in message
	assert 'Failed: 1/2' in message


@pytest.mark.asyncio
async def test_same_account_names_do_not_hide_results(notification_run):
	run, sent = notification_run
	await run([(True, user_info(), user_info()), (True, user_info(), user_info())], names=['same', 'same'])
	assert sent.call_args.args[1].count('[CHECK-IN] same') == 2


@pytest.mark.asyncio
async def test_successful_account_without_before_balance_is_included(notification_run):
	run, sent = notification_run
	assert await run([(True, None, user_info())]) == 0
	message = sent.call_args.args[1]
	assert '[SUCCESS] test-0' in message
	assert 'Balance: $10.0' in message


@pytest.mark.asyncio
async def test_targeted_provider_runs_alone_without_touching_shared_balance(monkeypatch, notification_run):
	_, sent = notification_run
	monkeypatch.setenv('CHECKIN_PROVIDER', 'agentrouter')
	target = AccountConfig(cookies=None, provider='agentrouter', name='AgentRouter')
	other = AccountConfig(cookies=None, provider='star131479', name='131479')
	monkeypatch.setattr(checkin, 'load_accounts_config', lambda: [other, target])
	balance_cache = MagicMock()
	monkeypatch.setattr(checkin, 'load_balance_hash', balance_cache)
	signin = AsyncMock(return_value=(True, None, user_info()))
	monkeypatch.setattr(checkin, 'check_in_account', signin)
	with pytest.raises(SystemExit) as stopped:
		await checkin.main()
	assert stopped.value.code == 0
	signin.assert_awaited_once()
	assert signin.call_args.args[0] is target
	balance_cache.assert_not_called()
	checkin.save_balance_hash.assert_not_called()
	assert 'Success: 1/1' in sent.call_args.args[1]


@pytest.mark.asyncio
async def test_all_failed_accounts_still_send_summary(notification_run):
	run, sent = notification_run
	assert await run([(False, None, None)]) == 1
	sent.assert_called_once()
	assert 'Failed: 1/1' in sent.call_args.args[1]


@pytest.mark.asyncio
async def test_local_default_skips_unchanged_success(monkeypatch, notification_run):
	monkeypatch.delenv('CHECKIN_NOTIFY_ALWAYS')
	run, sent = notification_run
	assert await run([(True, user_info(), user_info())]) == 0
	sent.assert_not_called()


@pytest.mark.asyncio
async def test_balance_change_keeps_local_notifications(monkeypatch, notification_run):
	monkeypatch.delenv('CHECKIN_NOTIFY_ALWAYS')
	run, sent = notification_run
	assert await run([(True, user_info(), user_info(11.0))], changed=True) == 0
	sent.assert_called_once()
