from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .client import collect, fill_tender_details
from .config import Settings
from .filter import apply_filters, prepare_candidates
from .models import KIND_TENDER
from .notify import build_email, format_email_preview, send_mail, write_preview
from .qualify import cap_notices, load_profile, recommend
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
        "开始采集：mode=%s kinds=%s days=%s orgs=%s titles=%s exclude_titles=%s since=%s send_mail=%s",
        settings.match_mode,
        settings.notice_kinds,
        settings.lookback_days,
        settings.org_keywords or "不限",
        "按资质语义" if settings.match_mode == "semantic" else (settings.title_keywords or "不限"),
        settings.exclude_title_keywords or "无",
        since.strftime("%Y-%m-%d %H:%M:%S"),
        settings.send_mail,
    )
    if settings.match_mode == "semantic":
        settings.require_llm()
        load_profile(settings)

    fetched = collect(settings, since, log=logger.info)
    if settings.match_mode == "semantic":
        candidates = prepare_candidates(fetched, settings, since)
        candidates, skipped = cap_notices(candidates, settings.match_max_notices)
        if skipped:
            logger.info("候选 %s 条，超出上限，本次只判断最新 %s 条", skipped + len(candidates), len(candidates))
        tenders = [notice for notice in candidates if notice.kind == KIND_TENDER]
        fill_tender_details(settings, tenders, log=logger.info)
        matched = recommend(settings, candidates)
        logger.info("语义推荐 %s 条", len(matched))
    else:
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
