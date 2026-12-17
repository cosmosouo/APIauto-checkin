from unittest.mock import MagicMock

import httpx
import pytest

from scripts import test_telegram as telegram_test
from utils.notify import NotificationKit


def test_telegram_escapes_account_names_and_error_messages(monkeypatch):
	monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token')
	monkeypatch.setenv('TELEGRAM_CHAT_ID', '123456')
	kit = NotificationKit()
	post = MagicMock()
	monkeypatch.setattr(kit, '_post_json', post)
	kit.send_telegram('签到 <结果>', '账号 A&B\n错误 <403>')
	post.assert_called_once_with(
		'Telegram',
		'https://api.telegram.org/bottest-token/sendMessage',
		{
			'chat_id': '123456',
			'text': '<b>签到 &lt;结果&gt;</b>\n\n账号 A&amp;B\n错误 &lt;403&gt;',
			'parse_mode': 'HTML',
		},
	)


def test_telegram_rejected_message_is_reported(monkeypatch):
	monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token')
	monkeypatch.setenv('TELEGRAM_CHAT_ID', '123456')
	client = MagicMock()
	client.post.return_value = httpx.Response(200, json={'ok': False, 'description': 'chat not found'})
	factory = MagicMock()
	factory.return_value.__enter__.return_value = client
	monkeypatch.setattr(httpx, 'Client', factory)
	with pytest.raises(RuntimeError, match='chat not found'):
		NotificationKit().send_telegram('test', 'test')


@pytest.mark.parametrize('missing_name', ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID'])
def test_notification_test_requires_both_secrets(monkeypatch, missing_name, capsys):
	monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'private-test-token')
	monkeypatch.setenv('TELEGRAM_CHAT_ID', '123456')
	monkeypatch.delenv(missing_name)
	post = MagicMock()
	monkeypatch.setattr(httpx, 'Client', post)
	assert telegram_test.main() == 2
	post.assert_not_called()
	assert 'private-test-token' not in capsys.readouterr().out


def test_notification_test_sends_telegram_only(monkeypatch, capsys):
	kit = MagicMock()
	monkeypatch.setattr(telegram_test, 'NotificationKit', lambda: kit)
	monkeypatch.setenv('GITHUB_REPOSITORY', 'owner/checkin')
	monkeypatch.setenv('GITHUB_RUN_ID', '12345')
	assert telegram_test.main() == 0
	kit.send_telegram.assert_called_once()
	kit.push_message.assert_not_called()
	assert 'https://github.com/owner/checkin/actions/runs/12345' in kit.send_telegram.call_args.args[1]
	assert '发送成功' in capsys.readouterr().out


def test_notification_test_does_not_log_token_on_network_failure(monkeypatch, capsys):
	kit = MagicMock()
	kit.send_telegram.side_effect = httpx.ConnectError('https://api.telegram.org/botPRIVATE_TOKEN/sendMessage')
	monkeypatch.setattr(telegram_test, 'NotificationKit', lambda: kit)
	assert telegram_test.main() == 1
	output = capsys.readouterr().out
	assert 'ConnectError' in output
	assert 'PRIVATE_TOKEN' not in output


def test_telegram_splits_long_messages_without_breaking_html_entities(monkeypatch):
	monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token')
	monkeypatch.setenv('TELEGRAM_CHAT_ID', '123456')
	kit = NotificationKit()
	sent_texts = []
	monkeypatch.setattr(kit, '_post_json', lambda service, url, data: sent_texts.append(data['text']))
	content = '\n'.join(f'账号<{i}> & ' + ('a' * 120) for i in range(40))
	kit.send_telegram('多平台签到', content)
	assert len(sent_texts) >= 2
	assert all(len(text) <= 3800 for text in sent_texts)
	assert sent_texts[0].startswith('<b>多平台签到 (1/')
	assert '&lt;0&gt; &amp;' in sent_texts[0]
	assert '&lt;39&gt; &amp;' in sent_texts[-1]
