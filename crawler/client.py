from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote

import httpx

from .config import Settings
from .models import KIND_INQUIRY, KIND_TENDER, Notice

logger = logging.getLogger(__name__)

TENDER_LIST = "/isp/portal/tenderNotice/getMainPageInfoByIsp"
TENDER_DETAIL = "/isp/portal/tenderNotice/getMainPageInfoByNum"
INQUIRY_LIST = "/isp/portal/plogin/getIndexDb"


def tender_notice_url(base_url: str, business_num: str) -> str:
    base = base_url.rstrip("/")
    return (
        f"{base}/ten_notice_preview_content"
        f"?noticeCode={quote(str(business_num), safe='')}"
        f"&ggTypeName={quote('招标公告')}"
    )


def portal_home_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/home"


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


class PortalClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = httpx.Client(
            base_url=settings.base_url.rstrip("/"),
            timeout=20.0,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                "Accept": "application/json, text/plain, */*",
                "Referer": f"{settings.base_url.rstrip('/')}/home",
            },
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PortalClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _sleep(self) -> None:
        time.sleep(self.settings.request_interval_sec)

    def _request(self, method: str, path: str, params: dict[str, Any]) -> Any:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.request(method, path, params=params)
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                logger.warning("请求失败 %s %s（第 %s 次）：%s", method, path, attempt + 1, exc)
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"请求失败：{method} {path}") from last_error

    def fetch_tenders_since(self, since: datetime) -> list[Notice]:
        notices: list[Notice] = []
        for page in range(1, self.settings.max_pages + 1):
            payload = self._request(
                "GET",
                TENDER_LIST,
                {"current": page, "size": self.settings.page_size},
            )
            records = ((payload or {}).get("data") or {}).get("records") or []
            if not records:
                break
            page_notices = [self._tender_notice(item) for item in records]
            notices.extend(page_notices)
            oldest = min((item.published_at for item in page_notices if item.published_at), default=None)
            logger.info("招标第 %s 页 %s 条，最旧 %s", page, len(page_notices), oldest)
            if oldest is not None and oldest < since:
                break
            self._sleep()
        return notices

    def fetch_inquiries_since(self, since: datetime) -> list[Notice]:
        notices: list[Notice] = []
        for page in range(1, self.settings.max_pages + 1):
            payload = self._request(
                "POST",
                INQUIRY_LIST,
                {
                    "type": "",
                    "supplierId": "",
                    "sourceNum": "",
                    "pageNo": page,
                    "pageSize": self.settings.page_size,
                },
            )
            records = (payload or {}).get("data") or []
            if not records:
                break
            page_notices = [self._inquiry_notice(item) for item in records]
            notices.extend(page_notices)
            oldest = min((item.published_at for item in page_notices if item.published_at), default=None)
            logger.info("询价第 %s 页 %s 条，最旧 %s", page, len(page_notices), oldest)
            if oldest is not None and oldest < since:
                break
            self._sleep()
        return notices

    def fetch_tender_detail(self, business_num: str) -> dict[str, Any]:
        payload = self._request(
            "GET",
            TENDER_DETAIL,
            {"businessNum": business_num, "infoType": "BID_PREVIEW"},
        )
        data = (payload or {}).get("data")
        return data if isinstance(data, dict) else {}

    def _tender_notice(self, item: dict[str, Any]) -> Notice:
        info_id = item.get("infoId")
        number = str(item.get("businessNum") or "").strip()
        return Notice(
            uid=f"tender:{info_id}",
            kind=KIND_TENDER,
            org=str(item.get("attribute2") or "").strip(),
            title=str(item.get("infoTitle") or "").strip(),
            number=number,
            category=str(item.get("attribute3") or "").strip(),
            published_at=parse_dt(item.get("noticeSendTime")),
            deadline=parse_dt(item.get("bidDocReferEndTime")),
            url=tender_notice_url(self.settings.base_url, number),
            login_url=portal_home_url(self.settings.base_url),
            extra={"info_id": info_id},
        )

    def _inquiry_notice(self, item: dict[str, Any]) -> Notice:
        source_id = item.get("sourceId")
        return Notice(
            uid=f"inquiry:{source_id}",
            kind=KIND_INQUIRY,
            org=str(item.get("orgName") or "").strip(),
            title=str(item.get("sourceTitle") or "").strip(),
            number=str(item.get("sourceNum") or "").strip(),
            category=str(item.get("sourceMethods") or item.get("sourceStatusMean") or "").strip(),
            published_at=parse_dt(item.get("publishDate")),
            deadline=parse_dt(item.get("quotationDate")),
            url=f"{self.settings.base_url.rstrip('/')}/source_detail?sourceId={source_id}",
            login_url=portal_home_url(self.settings.base_url),
            extra={
                "source_id": source_id,
                "status": item.get("sourceStatusMean"),
            },
        )


def fill_tender_details(settings: Settings, notices: list[Notice], log: Callable[[str], None] | None = None) -> None:
    tenders = [item for item in notices if item.kind == KIND_TENDER and item.number]
    if not tenders:
        return
    with PortalClient(settings) as client:
        for index, notice in enumerate(tenders):
            try:
                detail = client.fetch_tender_detail(notice.number)
            except Exception as exc:
                logger.warning("招标详情失败 %s：%s", notice.number, exc)
                detail = {}
            html = str(detail.get("infoContent") or "").strip()
            if html:
                notice.content_html = html
            if log:
                state = "已拉取招标详情" if notice.content_html else "未取到招标正文"
                log(f"{state} {notice.number}（{index + 1}/{len(tenders)}）")
            if index < len(tenders) - 1:
                client._sleep()


def collect(settings: Settings, since: datetime, log: Callable[[str], None] | None = None) -> list[Notice]:
    notices: list[Notice] = []
    with PortalClient(settings) as client:
        if "tender" in settings.notice_kinds:
            tenders = client.fetch_tenders_since(since)
            notices.extend(tenders)
            if log:
                log(f"招标公告采集 {len(tenders)} 条")
        if "inquiry" in settings.notice_kinds:
            inquiries = client.fetch_inquiries_since(since)
            notices.extend(inquiries)
            if log:
                log(f"询价公告采集 {len(inquiries)} 条")
    return notices
