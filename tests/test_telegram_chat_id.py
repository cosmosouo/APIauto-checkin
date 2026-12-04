import json
from unittest.mock import MagicMock

import httpx
import pytest

from scripts import get_telegram_chat_id as lookup


def message(chat_id=12345, chat_type='private', text='verify-text'):
	return {'message': {'chat': {'id': chat_id, 'type': chat_type, 'first_name': 'PRIVATE_NAME'}, 'text': text}}


def test_find_chat_ids_only_returns_identifiers():
	assert lookup.find_chat_ids([message(), message(), message(-6789, 'supergroup')]) == [
		{'id': 12345, 'type': 'private'},
		{'id': -6789, 'type': 'supergroup'},
	]


def test_verification_text_filters_other_chat_messages():
	updates = [message(text='unrelated'), message(67890, text='verify-text')]
	assert lookup.find_chat_ids(updates, 'verify-text') == [{'id': 67890, 'type': 'private'}]


def test_channel_posts_are_supported():
	assert lookup.find_chat_ids([{'channel_post': message(-12345, 'channel')['message']}]) == [
		{'id': -12345, 'type': 'channel'}
	]


@pytest.mark.parametrize(
	'update', [None, [], {}, {'message': None}, message(True), message('123'), message(1, 'other')]
)
def test_malformed_updates_are_ignored(update):
	assert lookup.find_chat_ids([update]) == []


@pytest.fixture
def telegram_client(monkeypatch, tmp_path):
	monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'PRIVATE_TOKEN')
	monkeypatch.setenv('TELEGRAM_CHAT_ID_MATCH', 'verify-text')
	monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(tmp_path / 'summary.md'))
	client = MagicMock()
	factory = MagicMock()
	factory.return_value.__enter__.return_value = client
	monkeypatch.setattr(lookup.httpx, 'Client', factory)
	return client, factory


def test_lookup_uses_saved_token_without_consuming_or_sending_messages(telegram_client, capsys):
	client, factory = telegram_client
	client.post.side_effect = [
		httpx.Response(200, json={'ok': True, 'result': {'url': ''}}),
		httpx.Response(200, json={'ok': True, 'result': [message()]}),
	]
	assert lookup.main() == 0
	factory.assert_called_once_with(timeout=30.0, trust_env=False, follow_redirects=False)
	assert len(client.post.call_args_list) == 2
	assert client.post.call_args_list[1].args[0].endswith('/getUpdates')
	assert client.post.call_args_list[1].kwargs['json'] == {'limit': 100, 'timeout': 0}
	output = capsys.readouterr().out
	assert 'TELEGRAM_CHAT_IDS=' + json.dumps([{'id': 12345, 'type': 'private'}]) in output
	for private_value in ('PRIVATE_TOKEN', 'PRIVATE_NAME', 'verify-text'):
		assert private_value not in output


def test_webhook_configuration_is_preserved(telegram_client, capsys):
	client, _ = telegram_client
	client.post.return_value = httpx.Response(200, json={'ok': True, 'result': {'url': 'https://private.example'}})
	assert lookup.main() == 1
	client.post.assert_called_once()
	output = capsys.readouterr().out
	assert 'webhook' in output
	assert 'private.example' not in output


def test_missing_token_does_not_make_requests(monkeypatch, telegram_client):
	client, _ = telegram_client
	monkeypatch.delenv('TELEGRAM_BOT_TOKEN')
	assert lookup.main() == 2
	client.post.assert_not_called()


def test_network_errors_do_not_expose_token(telegram_client, capsys):
	client, _ = telegram_client
	client.post.side_effect = httpx.ConnectError('https://api.telegram.org/botPRIVATE_TOKEN/getUpdates')
	assert lookup.main() == 1
	output = capsys.readouterr().out
	assert 'ConnectError' in output
	assert 'PRIVATE_TOKEN' not in output


def test_no_matching_message_has_clear_result(telegram_client, capsys):
	client, _ = telegram_client
	client.post.side_effect = [
		httpx.Response(200, json={'ok': True, 'result': {'url': ''}}),
		httpx.Response(200, json={'ok': True, 'result': [message(text='unrelated')]}),
	]
	assert lookup.main() == 0
	assert 'TELEGRAM_CHAT_IDS=[]' in capsys.readouterr().out
