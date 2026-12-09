from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .client import collect
from .config import Settings
from .filter import apply_filters
from .notify import build_email, format_email_preview, send_mail, write_preview
from .store import NoticeStore

logger = logging.getLogger(__name__)


def _now(settings: Settings) -> datetime:
    try:
        tz = ZoneInfo(settings.timezone)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).replace(tzinfo=None)


def run(settings: Settings) -> int:
    started = _now(settings)
    since = started - timedelta(hours=settings.lookback_hours)
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    logger.info(
        "开始采集：kinds=%s days=%s orgs=%s titles=%s exclude_titles=%s since=%s send_mail=%s",
        settings.notice_kinds,
        settings.lookback_days,
        settings.org_keywords or "不限",
        settings.title_keywords or "不限",
        settings.exclude_title_keywords or "无",
        since.strftime("%Y-%m-%d %H:%M:%S"),
        settings.send_mail,
    )

    fetched = collect(settings, since, log=logger.info)
    matched = apply_filters(fetched, settings, since)

    with NoticeStore(settings.db_path) as store:
        fresh = store.unseen(matched)
        logger.info("窗口内命中 %s 条公告，其中未通知 %s 条", len(matched), len(fresh))
        # 测试预览看窗口内全部命中；真正发信只发未通知的
        preview_notices = matched if not settings.send_mail else fresh
        subject, body = build_email(settings, preview_notices, started)
        preview_path = settings.data_dir / "preview_latest.html"
        write_preview(preview_path, subject, body)
        print(format_email_preview(subject, preview_notices))
        print(f"\n邮件预览已写入：{preview_path}")

        if not settings.send_mail:
            store.record_run(started, len(fetched), len(matched), 0, True, "preview")
            logger.info("测试预览结束，未发信、未写入已通知记录。")
            return 0

        if not fresh and not settings.send_empty:
            store.record_run(started, len(fetched), len(matched), 0, False, "no-new")
            return 0

        settings.require_mail()
        send_mail(settings, subject, body)
        if fresh:
            store.mark_notified(fresh, started)
        store.record_run(started, len(fetched), len(matched), len(fresh), False, "sent")
        logger.info("已发信到 %s，新公告 %s 条", ",".join(settings.mail_to), len(fresh))
    return 0
