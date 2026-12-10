"""Multi-account check-in using each configured platform's dashboard API."""

import argparse
import json
import os
import re
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

import agentrouter_signin as agentrouter
from utils.newapi import execute_new_api_checkin

NEW_PATH = '/api/user/checkin'
AGENTROUTER_ORG_HOST = 'agentrouter.org'
BUILTINS = {
	'anyrouter': {'domain': 'https://anyrouter.top', 'kind': 'newapi'},
	'agentrouter': {'domain': agentrouter.SITE_ORIGIN, 'kind': 'profile'},
	'agentrouter-org': {'domain': f'https://{AGENTROUTER_ORG_HOST}', 'kind': 'profile'},
}


class CheckinError(ValueError):
	pass


def endpoint(path):
	if not isinstance(path, str) or not path.startswith('/') or path.startswith('//') or '\\' in path:
		raise CheckinError('接口路径须为本站以 / 开头的路径。')
	if any(c.isspace() or not c.isprintable() for c in path) or '#' in path:
		raise CheckinError('接口路径格式无效。')
	return path


@dataclass(frozen=True)
class Provider:
	name: str
	domain: str
	kind: str
	signin: str | None
	profile: str
	login: str
	user_header: str
	scheme: str


def provider_for(name, definitions):
	if not isinstance(name, str) or not re.fullmatch(r'[\w.-]{1,64}', name):
		raise CheckinError('provider 名称无效。')
	if name not in BUILTINS and name not in definitions:
		raise CheckinError('未在 PROVIDERS 中定义此站点。')
	override = definitions.get(name, {})
	if not isinstance(override, dict):
		raise CheckinError('站点配置须为 JSON 对象。')
	cfg = {**BUILTINS.get(name, {}), **override}
	domain = cfg.get('domain')
	if not isinstance(domain, str) or any(c.isspace() or not c.isprintable() or c == '\\' for c in domain):
		raise CheckinError('站点需要有效的 HTTPS 地址。')
	try:
		url = urlsplit(domain)
		valid = url.scheme == 'https' and url.hostname and url.username is None and not url.query and not url.fragment
		_ = url.port
	except ValueError:
		valid = False
	if not valid:
		raise CheckinError('站点需要无内嵌凭据的 HTTPS 地址。')
	domain = domain.rstrip('/')
	if name in BUILTINS and domain != BUILTINS[name]['domain']:
		raise CheckinError(f'{name} 固定使用 {BUILTINS[name]["domain"]}。请移除该域名覆盖并使用对应站点的凭据。')
	path = cfg.get('sign_in_path', NEW_PATH)
	kind = cfg.get('kind', 'profile' if path is None else 'newapi' if path == NEW_PATH else 'oneapi')
	if kind not in ('newapi', 'oneapi', 'profile'):
		raise CheckinError('kind 可选 newapi、oneapi 或 profile。')
	path = cfg.get('sign_in_path', {'newapi': NEW_PATH, 'oneapi': '/api/user/sign_in', 'profile': None}[kind])
	if (kind == 'profile') != (path is None):
		raise CheckinError('profile 使用空签到路径，其他模式需要签到路径。')
	header = cfg.get('api_user_key', 'New-API-User')
	if not isinstance(header, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]*', header):
		raise CheckinError('用户 ID 请求头名称无效。')
	if header.lower() in {
		'authorization',
		'proxy-authorization',
		'cookie',
		'host',
		'content-length',
		'transfer-encoding',
	}:
		raise CheckinError('用户 ID 请求头与 HTTP 协议头冲突。')
	scheme = cfg.get('token_scheme', 'raw' if kind == 'oneapi' else 'bearer')
	if scheme not in ('raw', 'bearer'):
		raise CheckinError('token_scheme 可选 raw 或 bearer。')
	return Provider(
		name,
		domain,
		kind,
		endpoint(path) if path is not None else None,
		endpoint(cfg.get('user_info_path', '/api/user/self')),
		endpoint(cfg.get('login_api_path', '/api/user/login')),
		header,
		scheme,
	)


@dataclass(frozen=True, repr=False)
class Credentials:
	method: str
	secret: str
	username: str = ''
	api_user: str = ''


def credentials(row):
	identifier = '' if row.get('api_user') is None else str(row['api_user']).strip()
	if identifier and not re.fullmatch(r'[0-9]+', identifier):
		raise CheckinError('api_user 应为账号的数字 ID。')
	token = row.get('token') or row.get('access_token')
	if token:
		if not isinstance(token, str):
			raise CheckinError('token 格式无效。')
		token = re.sub(r'^Bearer +', '', token.strip(), flags=re.I)
		if not re.fullmatch(r'[\x21-\x7e]+', token):
			raise CheckinError('token 格式无效。')
		return Credentials('token', token, api_user=identifier)
	cookies = row.get('cookies')
	session = row.get('session')
	if not session and isinstance(cookies, dict):
		session = cookies.get('session')
	elif not session and isinstance(cookies, str):
		parsed: SimpleCookie = SimpleCookie()
		try:
			parsed.load(cookies)
		except CookieError:
			raise CheckinError('session Cookie 格式无效。') from None
		session = parsed['session'].value if 'session' in parsed else None
	if session:
		if not isinstance(session, str) or not re.fullmatch(r'[\x21-\x7e]+', session) or ';' in session:
			raise CheckinError('session 格式无效。')
		return Credentials('session', session, api_user=identifier)
	user, password = row.get('username') or row.get('email'), row.get('password')
	if isinstance(user, str) and user.strip() and isinstance(password, str) and password:
		return Credentials('password', password, user.strip(), identifier)
	raise CheckinError('请配置面板访问令牌、session 或网页登录账号和密码。')


def legacy_checkin(client, url, headers):
	response = client.post(url, headers=headers)
	if response.status_code in (404, 405):
		raise CheckinError('站点未提供所配置的签到接口，请核对站点文档。')
	if response.status_code != 200:
		raise CheckinError(f'签到接口返回 HTTP {response.status_code}。')
	if (
		'html' in response.headers.get('content-type', '').lower()
		or response.headers.get('cf-mitigated') == 'challenge'
	):
		raise CheckinError('站点要求网页操作。')
	try:
		data = response.json()
	except ValueError:
		raise CheckinError('签到接口未返回 JSON。') from None
	if not isinstance(data, dict):
		raise CheckinError('签到响应格式异常。')
	msg = str(data.get('message') or data.get('msg') or '').casefold()
	already = (
		'今日已签到',
		'今天已签到',
		'已经签到',
		'已签到',
		'重复签到',
		'already checked in',
		'already signed in',
		'you have already checked in',
		'you have already signed in',
	)
	if msg.strip().startswith(already):
		return '今日已签到（站点返回）。'
	checks = []
	for key, expected in [('success', True), ('code', 0), ('ret', 1)]:
		if key in data:
			checks.append(type(data[key]) is type(expected) and data[key] == expected)
	if checks and all(checks):
		return '站点已确认签到。'
	raise CheckinError('站点未确认签到，请核对站点记录。')


def check_account(client, site, auth):
	headers = {}
	identifier = auth.api_user
	if auth.method == 'password':
		if (
			site.name == 'agentrouter'
			and site.kind == 'profile'
			and site.profile == '/api/user/self'
			and site.login == '/api/user/login'
			and site.user_header.lower() == 'new-api-user'
		):
			unit = agentrouter.site_quota_unit(client)
			return agentrouter.signin_account(
				client, agentrouter.Account('', auth.username, auth.secret), unit, expected_id=identifier
			)
		profile = agentrouter.request_data(
			client,
			'POST',
			site.domain + site.login,
			'面板登录',
			json={'username': auth.username, 'password': auth.secret},
		)
		actual = agentrouter.user_id(profile, '面板登录')
		if (identifier and identifier != actual) or not any(
			c.name == 'session' and c.value for c in client.cookies.jar
		):
			raise CheckinError('登录会话或账号 ID 未获确认，请检查账号与站点验证要求。')
		identifier = actual
	elif auth.method == 'token':
		headers['Authorization'] = ('Bearer ' if site.scheme == 'bearer' else '') + auth.secret
	else:
		client.cookies.set('session', auth.secret)
	if identifier:
		headers[site.user_header] = identifier
	if site.kind == 'profile':
		profile = agentrouter.request_data(client, 'GET', site.domain + site.profile, '账号资料', headers=headers)
		actual = agentrouter.user_id(profile, '账号资料')
		if identifier and identifier != actual:
			raise CheckinError('站点返回的账号与配置不符。')
		return '站点已确认账号访问，奖励以站点记录为准。'
	if site.signin is None:
		raise CheckinError('缺少签到接口路径。')
	url = site.domain + site.signin
	if site.kind == 'newapi':
		result = execute_new_api_checkin(client, url, headers)
		if not result.success:
			raise CheckinError(result.message)
		return result.message
	return legacy_checkin(client, url, headers)


def read_config(key, expected):
	raw = os.getenv(key, '').strip()
	if not raw:
		return expected()
	try:
		value = json.loads(raw)
	except ValueError:
		raise CheckinError(f'{key} 不是有效 JSON。') from None
	if not isinstance(value, expected):
		raise CheckinError(f'{key} 的 JSON 类型不正确。')
	return value


def run_accounts(*, scheduled=False, transport=None):
	lines, seen = [], set()
	failed = False
	try:
		definitions = read_config('PROVIDERS', dict)
	except CheckinError as error:
		return [str(error)], True
	for key, default in [('AGENTROUTER_ACCOUNTS', 'agentrouter'), ('ANYROUTER_ACCOUNTS', 'anyrouter')]:
		try:
			accounts = read_config(key, list)
		except CheckinError as error:
			lines.append(str(error))
			failed = True
			continue
		for index, row in enumerate(accounts, 1):
			label = f'{key}[{index}]'
			try:
				if not isinstance(row, dict):
					raise CheckinError('账号必须为 JSON 对象。')
				name = row.get('provider', default)
				if key == 'AGENTROUTER_ACCOUNTS' and name != 'agentrouter':
					raise CheckinError('专用账号配置只接受 agentrouter。')
				site = provider_for(name, definitions)
				label = f'{site.name} · {key}[{index}]'
				if (
					scheduled
					and name in ('agentrouter', 'agentrouter-org')
					and os.getenv('AGENTROUTER_SCHEDULE_ENABLED', '').lower() == 'false'
				):
					lines.append(f'[跳过] {label}：该站点已暂停定时运行。')
					continue
				if httpx.URL(site.domain).host.rstrip('.') == AGENTROUTER_ORG_HOST:
					lines.append(f'[跳过] {label}：{AGENTROUTER_ORG_HOST} 需要代理，当前工作流仅支持直连。')
					failed = True
					continue
				auth = credentials(row)
				display = row.get('name')
				if isinstance(display, str) and display.strip():
					display = display.replace(auth.secret, '***')
					label += ' · ' + ' '.join(''.join(c if c.isprintable() else ' ' for c in display).split())[:64]
				identity = (
					site.domain,
					site.signin or site.profile,
					auth.api_user or (auth.method, auth.username or auth.secret),
				)
				if identity in seen:
					lines.append(f'[跳过] {label}：重复账号配置。')
					continue
				seen.add(identity)
				with httpx.Client(
					base_url=site.domain,
					headers={
						'Accept': 'application/json',
						'Origin': str(httpx.URL(site.domain).copy_with(path='/')).rstrip('/'),
					},
					timeout=httpx.Timeout(20.0, connect=8.0),
					follow_redirects=False,
					trust_env=False,
					transport=transport,
				) as client:
					message = check_account(client, site, auth)
				lines.append(f'[完成] {label}：{message}')
			except (CheckinError, agentrouter.AgentRouterError) as error:
				failed = True
				lines.append(f'[失败] {label}：{error}')
			except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
				failed = True
				lines.append(f'[失败] {label}：网络或请求格式异常，请核对站点记录。')
	return lines, failed


def main(argv=None):
	parser = argparse.ArgumentParser(description='AgentRouter、New API 和 One API 多平台签到')
	parser.add_argument('--scheduled', action='store_true', help='应用定时任务开关')
	parser.add_argument('--no-notify', action='store_true', help='关闭 Telegram 通知')
	args = parser.parse_args(argv)
	load_dotenv()
	lines, failed = run_accounts(scheduled=args.scheduled)
	if not lines:
		print('未配置账号，请设置 ANYROUTER_ACCOUNTS 或 AGENTROUTER_ACCOUNTS。')
		return int(not args.scheduled)
	print('\n'.join(lines))
	if not args.no_notify and os.getenv('TELEGRAM_BOT_TOKEN') and os.getenv('TELEGRAM_CHAT_ID'):
		try:
			from utils.notify import notify

			message = ''
			for line in lines:
				if message and len(message) + len(line) > 1800:
					notify.send_telegram('多平台签到', message)
					message = ''
				message = (message + '\n' + line).lstrip('\n')
			if message:
				notify.send_telegram('多平台签到', message)
		except Exception:
			print('Telegram 通知未送达，请检查通知配置。')
	return int(failed)


if __name__ == '__main__':
	raise SystemExit(main())
