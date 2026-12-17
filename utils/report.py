"""Structured check-in reports for exportable failure/log details."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BEIJING_TZ = timezone(timedelta(hours=8))


def run_url_from_env() -> str:
	server = os.getenv('GITHUB_SERVER_URL', 'https://github.com').strip() or 'https://github.com'
	repository = os.getenv('GITHUB_REPOSITORY', '').strip()
	run_id = os.getenv('GITHUB_RUN_ID', '').strip()
	if repository and run_id:
		return f'{server.rstrip("/")}/{repository}/actions/runs/{run_id}'
	return ''


def artifact_name_from_env(default_prefix: str = 'checkin-logs') -> str:
	prefix = os.getenv('CHECKIN_ARTIFACT_NAME', '').strip() or default_prefix
	run_id = os.getenv('GITHUB_RUN_ID', '').strip()
	run_attempt = os.getenv('GITHUB_RUN_ATTEMPT', '').strip()
	if not run_id:
		return ''
	return f'{prefix}-{run_id}' + (f'-{run_attempt}' if run_attempt else '')


def write_checkin_report(
	title: str,
	entries: list[dict[str, Any]],
	*,
	run_url: str = '',
	output_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
	"""Write JSON and Markdown detailed check-in report and return generated paths."""
	raw_dir = output_dir or os.getenv('CHECKIN_LOG_DIR', 'checkin_logs')
	base_dir = Path(raw_dir or 'checkin_logs')
	base_dir.mkdir(parents=True, exist_ok=True)
	timestamp = datetime.now(BEIJING_TZ).strftime('%Y-%m-%d %H:%M:%S %z')
	normalized: list[dict[str, str]] = []
	failures: list[dict[str, str]] = []
	for entry in entries:
		item = {
			'provider': str(entry.get('provider', '')),
			'domain': str(entry.get('domain', '')),
			'account': str(entry.get('account', entry.get('name', ''))),
			'status': str(entry.get('status', '')),
			'message': str(entry.get('message', '')),
		}
		normalized.append(item)
		if item['status'] == 'failed':
			failures.append(item)
	payload = {
		'generated_at': timestamp,
		'workflow': title,
		'run_url': run_url,
		'total': len(normalized),
		'failed': len(failures),
		'entries': normalized,
	}
	json_path = base_dir / 'checkin-report.json'
	md_path = base_dir / 'checkin-report.md'
	json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
	lines = [
		f'# {title} 明细报告',
		'',
		f'- 生成时间（北京时间）：{timestamp}',
		f'- 总计：{len(normalized)}，失败：{len(failures)}',
	]
	if run_url:
		lines.append(f'- 运行详情：{run_url}')
	lines.extend(['', '## 各站点结果', ''])
	for item in normalized:
		account = f' · {item["account"]}' if item['account'] else ''
		domain = f' ({item["domain"]})' if item['domain'] else ''
		lines.append(f'- [{item["status"]}] {item["provider"]}{domain}{account}：{item["message"]}')
	if failures:
		lines.extend(['', '## 失败明细', ''])
		for item in failures:
			account = f' · {item["account"]}' if item['account'] else ''
			domain = f' ({item["domain"]})' if item['domain'] else ''
			lines.append(f'- {item["provider"]}{domain}{account}：{item["message"]}')
	md_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
	return {'json': str(json_path), 'markdown': str(md_path)}


def failure_export_hint(
	entries: list[dict[str, Any]],
	*,
	report_paths: dict[str, str] | None = None,
	default_prefix: str = 'checkin-logs',
) -> str:
	"""Build a concise export hint when at least one entry failed."""
	if not any(entry.get('status') == 'failed' for entry in entries):
		return ''
	md_path = (report_paths or {}).get('markdown', 'checkin_logs/checkin-report.md')
	json_path = (report_paths or {}).get('json', 'checkin_logs/checkin-report.json')
	parts = [f'失败明细日志：{md_path}（JSON: {json_path}）']
	artifact = artifact_name_from_env(default_prefix)
	if artifact:
		parts.append(f'Actions Artifact: {artifact}')
	return '；'.join(parts)
