"""Write a fallback check-in report when the main check-in step failed before producing one."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

if __package__ in (None, ''):
	sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.report import run_url_from_env, write_checkin_report


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(description='确保工作流始终导出可下载的失败明细报告。')
	parser.add_argument('--title', required=True, help='报告标题，例如 多平台签到。')
	parser.add_argument('--status', default='failure', help='签到步骤结果，例如 success、failure、skipped。')
	parser.add_argument('--step', default='签到程序', help='发生异常的步骤名称。')
	parser.add_argument('--notify', action='store_true', help='生成回退报告时通过已配置渠道推送 Telegram 通知。')
	args = parser.parse_args(argv)

	log_dir = Path(os.getenv('CHECKIN_LOG_DIR', 'checkin_logs') or 'checkin_logs')
	if (log_dir / 'checkin-report.json').is_file():
		print('已存在签到程序生成的明细报告，无需生成回退报告。')
		return 0

	run_url = run_url_from_env()
	status = args.status.strip() or 'failure'
	if status == 'success':
		message = f'{args.step}已完成，但未生成签到明细报告，请查看 Actions 运行日志。'
		entry_status = 'success'
	else:
		message = f'{args.step}未完成（结果: {status}），签到程序可能未运行或提前退出，请查看 Actions 运行日志。'
		entry_status = 'failed'
	entries = [
		{
			'provider': 'workflow',
			'domain': '',
			'account': args.step,
			'status': entry_status,
			'message': message,
		}
	]
	paths = write_checkin_report(args.title, entries, run_url=run_url, output_dir=log_dir)
	print(f'已生成回退明细报告：{paths["markdown"]}（JSON: {paths["json"]}）')
	if args.notify:
		from utils.notify import NotificationKit

		lines = [f'{args.title} · 工作流异常', message]
		if run_url:
			lines.append(f'运行详情：{run_url}')
		try:
			NotificationKit().send_telegram(args.title, '\n'.join(lines))
		except Exception as error:
			print(f'Telegram 回退通知未送达（{type(error).__name__}）。')
	return 0


if __name__ == '__main__':
	raise SystemExit(main())
