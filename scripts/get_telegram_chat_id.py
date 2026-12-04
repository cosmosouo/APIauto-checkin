import json
import os
from pathlib import Path

import httpx


class TelegramLookupError(ValueError):
	pass


def request_telegram(client: httpx.Client, token: str, method: str, data: dict | None = None):
	response = client.post(f'https://api.telegram.org/bot{token}/{method}', json=data or {})
	if response.status_code == 401:
		raise TelegramLookupError('TELEGRAM_BOT_TOKEN 无效，请在仓库 Secrets 中更新。')
	if response.status_code == 409:
		raise TelegramLookupError('机器人正在由其他程序接收消息，请从该程序查看 Chat ID。')
	if response.status_code != 200:
		raise TelegramLookupError(f'Telegram 请求失败，HTTP {response.status_code}。')
	try:
		payload = response.json()
	except ValueError:
		raise TelegramLookupError('Telegram 返回了无法识别的响应。') from None
	if not isinstance(payload, dict) or payload.get('ok') is not True:
		raise TelegramLookupError('Telegram 未确认请求成功，请检查机器人配置。')
	return payload.get('result')


def find_chat_ids(updates: list, verification_text: str = '') -> list[dict]:
	chats = {}
	for update in updates:
		if not isinstance(update, dict):
			continue
		for key in ('message', 'edited_message', 'channel_post', 'edited_channel_post'):
			message = update.get(key)
			if not isinstance(message, dict):
				continue
			if verification_text and message.get('text') != verification_text:
				continue
			chat = message.get('chat')
			if not isinstance(chat, dict):
				continue
			chat_id = chat.get('id')
			chat_type = chat.get('type')
			if type(chat_id) is int and chat_type in {'private', 'group', 'supergroup', 'channel'}:
				chats[chat_id] = {'id': chat_id, 'type': chat_type}
	return list(chats.values())


def main() -> int:
	token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
	if not token:
		print('请先在仓库 Secrets 中设置 TELEGRAM_BOT_TOKEN。')
		return 2
	try:
		with httpx.Client(timeout=30.0, trust_env=False, follow_redirects=False) as client:
			webhook = request_telegram(client, token, 'getWebhookInfo')
			if not isinstance(webhook, dict):
				raise TelegramLookupError('无法确认机器人消息接收方式，请检查配置。')
			if webhook.get('url'):
				raise TelegramLookupError('机器人已启用 webhook，请从原消息接收程序取得 Chat ID。')
			updates = request_telegram(client, token, 'getUpdates', {'limit': 100, 'timeout': 0})
			if not isinstance(updates, list):
				raise TelegramLookupError('Telegram 返回的消息列表格式不正确。')
		chats = find_chat_ids(updates, os.getenv('TELEGRAM_CHAT_ID_MATCH', '').strip())
	except TelegramLookupError as error:
		print(str(error))
		return 1
	except Exception as error:
		print(f'获取聊天 ID 失败（{type(error).__name__}），请检查 Telegram 网络连接。')
		return 1
	print('TELEGRAM_CHAT_IDS=' + json.dumps(chats, ensure_ascii=False))
	if not chats:
		print('尚未找到匹配消息，请给机器人发送验证文字或 /start 后重新运行。')
	else:
		print('已获取聊天 ID；匹配多个聊天时，请确认要接收通知的会话。')
	summary_path = os.getenv('GITHUB_STEP_SUMMARY', '')
	if summary_path:
		lines = ['Telegram Chat ID 查询结果', '', '| Chat ID | 类型 |', '| --- | --- |']
		lines.extend(f'| `{chat["id"]}` | {chat["type"]} |' for chat in chats)
		if not chats:
			lines.append('尚未找到匹配消息，请先给机器人发送消息。')
		with Path(summary_path).open('a', encoding='utf-8') as summary:
			summary.write('\n'.join(lines) + '\n')
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
