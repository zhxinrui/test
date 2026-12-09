from __future__ import annotations

import argparse
import logging
import sys

from .config import load_settings
from .pipeline import run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="粤电商务网招标/询价公告采集")
    sub = parser.add_subparsers(dest="command")

    run_parser = sub.add_parser("run", help="执行一次采集")
    run_parser.add_argument("--config", help="YAML 配置路径，默认 config/settings.yaml")
    run_parser.add_argument("--orgs", help="关注单位，逗号分隔，覆盖配置")
    run_parser.add_argument("--titles", help="项目名称包含关键词才保留，逗号分隔")
    run_parser.add_argument("--exclude-titles", help="项目名称包含关键词则排除，逗号分隔")
    run_parser.add_argument("--kinds", help="公告类型：tender=招标，inquiry=询价")
    run_parser.add_argument("--categories", help="项目类型关键词，如 自愿招标,粤采易公告")
    run_parser.add_argument("--mail-to", help="收件邮箱，逗号分隔")
    run_parser.add_argument("--user", help="商务网账号，本期公开列表可不填")
    run_parser.add_argument("--password", help="商务网密码，本期公开列表可不填")
    run_parser.add_argument("--smtp-user", help="发信邮箱，一般是 QQ 邮箱")
    run_parser.add_argument("--smtp-password", help="QQ 邮箱授权码")
    run_parser.add_argument("--days", type=int, help="近几天，覆盖配置 lookback_days")
    run_parser.add_argument("--since-hours", type=int, help="回溯小时数，覆盖天数")
    run_parser.add_argument("--dry-run", action="store_true", help="只预览邮件，不发信")
    run_parser.add_argument("--send", action="store_true", help="真正发信；测试阶段不要加这个参数")
    return parser


def setup_logging(log_path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path, encoding="utf-8"),
        ],
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "run":
        parser.print_help()
        return 0
    settings = load_settings(args)
    setup_logging(settings.log_path)
    return run(settings)


if __name__ == "__main__":
    raise SystemExit(main())
