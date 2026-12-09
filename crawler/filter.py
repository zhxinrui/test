from __future__ import annotations

from datetime import datetime

from .config import Settings
from .models import KIND_INQUIRY, Notice

_EXCLUDE_TITLE_MARKERS = ("询价公告", "询比采购")


def _hit(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    haystack = text.casefold()
    return any(keyword.casefold() in haystack for keyword in keywords)


def in_window(notice: Notice, since: datetime) -> bool:
    if notice.published_at is None:
        return True
    return notice.published_at >= since


def is_tender_notice(notice: Notice) -> bool:
    if notice.kind == KIND_INQUIRY:
        return False
    title = notice.title or ""
    return not any(marker in title for marker in _EXCLUDE_TITLE_MARKERS)


def _excluded(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return False
    haystack = text.casefold()
    return any(keyword.casefold() in haystack for keyword in keywords)


def match_watch(notice: Notice, settings: Settings) -> bool:
    if "inquiry" not in settings.notice_kinds and not is_tender_notice(notice):
        return False
    if _excluded(notice.title, settings.exclude_title_keywords):
        return False
    return (
        _hit(notice.org, settings.org_keywords)
        and _hit(notice.title, settings.title_keywords)
        and _hit(notice.category, settings.category_keywords)
    )


def passes_scope(notice: Notice, settings: Settings) -> bool:
    """时间窗口之外的范围：公告类型、排除词、单位、项目类型。不含标题关键词。"""
    if notice.kind not in settings.notice_kinds:
        return False
    if "inquiry" not in settings.notice_kinds and not is_tender_notice(notice):
        return False
    if _excluded(notice.title, settings.exclude_title_keywords):
        return False
    return _hit(notice.org, settings.org_keywords) and _hit(notice.category, settings.category_keywords)


def prepare_candidates(notices: list[Notice], settings: Settings, since: datetime) -> list[Notice]:
    return [notice for notice in notices if in_window(notice, since) and passes_scope(notice, settings)]


def apply_filters(notices: list[Notice], settings: Settings, since: datetime) -> list[Notice]:
    return [
        notice
        for notice in notices
        if in_window(notice, since) and match_watch(notice, settings)
    ]
