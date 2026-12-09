from __future__ import annotations

import argparse
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS = ROOT / "config" / "settings.yaml"
DEFAULT_ENV = ROOT / ".env"


_SPLIT_KEYWORDS = re.compile(r"[,，、]")


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in _SPLIT_KEYWORDS.split(value) if part.strip()]
    if isinstance(value, Iterable) and not isinstance(value, (bytes, bytearray, dict)):
        items: list[str] = []
        for part in value:
            items.extend(_as_list(part))
        return items
    text = str(value).strip()
    return [text] if text else []


def _as_int(value: Any, default: int) -> int:
    if value is None or value == "":
        return default
    return int(value)


def _as_float(value: Any, default: float) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _as_bool(value: Any, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _profile_path(value: Any) -> Path:
    text = str(value or "资质.md").strip() or "资质.md"
    path = Path(text)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _dig(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    cur: Any = data
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


@dataclass
class Settings:
    base_url: str = "https://www.gdydb2b.com"
    site_user: str = ""
    site_password: str = ""
    org_keywords: list[str] = field(default_factory=list)
    title_keywords: list[str] = field(default_factory=list)
    exclude_title_keywords: list[str] = field(default_factory=list)
    notice_kinds: list[str] = field(default_factory=lambda: ["tender", "inquiry"])
    category_keywords: list[str] = field(default_factory=list)
    lookback_days: int = 3
    lookback_hours: int = 72
    max_pages: int = 8
    page_size: int = 50
    request_interval_sec: float = 1.2
    schedule_hour: int = 8
    schedule_minute: int = 0
    timezone: str = "Asia/Shanghai"
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = ""
    mail_to: list[str] = field(default_factory=list)
    mail_use_ssl: bool = True
    send_empty: bool = True
    send_mail: bool = False
    match_mode: str = "keyword"
    profile_path: Path = field(default_factory=lambda: ROOT / "资质.md")
    match_max_notices: int = 80
    match_content_chars: int = 1800
    match_batch_size: int = 8
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_api_key: str = ""
    data_dir: Path = field(default_factory=lambda: ROOT / "data")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "notices.db"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "crawler.log"

    def require_mail(self) -> None:
        missing = []
        if not self.smtp_user:
            missing.append("SMTP_USER")
        if not self.smtp_password:
            missing.append("SMTP_PASSWORD")
        if not self.mail_to:
            missing.append("MAIL_TO")
        if missing:
            raise SystemExit(
                "发信配置不完整："
                + "、".join(missing)
                + "。请写入 .env，或用 --mail-to / --smtp-user / --smtp-password 传入。"
            )

    def require_llm(self) -> None:
        if not self.llm_api_key:
            raise SystemExit(
                "语义推荐需要模型密钥。请在 .env 增加一行 LLM_API_KEY=你的密钥。"
                "接口地址和模型名在 config/settings.yaml 的 llm 段，默认是 DeepSeek。"
            )


def load_settings(args: argparse.Namespace | None = None) -> Settings:
    load_dotenv(DEFAULT_ENV)
    raw: dict[str, Any] = {}
    settings_path = Path(getattr(args, "config", None) or DEFAULT_SETTINGS)
    if settings_path.exists():
        loaded = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        if not isinstance(loaded, dict):
            raise SystemExit(f"配置文件格式错误：{settings_path}")
        raw = loaded

    settings = Settings(
        base_url=_dig(raw, "site", "base_url", default="https://www.gdydb2b.com"),
        site_user=os.getenv("GDYD_USER", ""),
        site_password=os.getenv("GDYD_PASSWORD", ""),
        org_keywords=_as_list(_dig(raw, "watch", "orgs", default=[])),
        title_keywords=_as_list(_dig(raw, "watch", "titles", default=[])),
        exclude_title_keywords=_as_list(_dig(raw, "watch", "exclude_titles", default=[])),
        notice_kinds=_as_list(_dig(raw, "watch", "kinds", default=["tender", "inquiry"])),
        category_keywords=_as_list(_dig(raw, "watch", "categories", default=[])),
        lookback_days=_as_int(_dig(raw, "collect", "lookback_days"), 3),
        lookback_hours=_as_int(_dig(raw, "collect", "lookback_hours"), 0),
        max_pages=_as_int(_dig(raw, "collect", "max_pages"), 8),
        page_size=_as_int(_dig(raw, "collect", "page_size"), 50),
        request_interval_sec=_as_float(_dig(raw, "collect", "request_interval_sec"), 1.2),
        schedule_hour=_as_int(_dig(raw, "schedule", "hour"), 8),
        schedule_minute=_as_int(_dig(raw, "schedule", "minute"), 0),
        timezone=str(_dig(raw, "schedule", "timezone", default="Asia/Shanghai")),
        smtp_host=os.getenv("SMTP_HOST") or str(_dig(raw, "mail", "smtp_host", default="smtp.qq.com")),
        smtp_port=_as_int(os.getenv("SMTP_PORT") or _dig(raw, "mail", "smtp_port"), 465),
        smtp_user=os.getenv("SMTP_USER", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        mail_from=os.getenv("MAIL_FROM", ""),
        mail_to=_as_list(os.getenv("MAIL_TO", "")),
        mail_use_ssl=_as_bool(_dig(raw, "mail", "use_ssl"), True),
        send_empty=_as_bool(_dig(raw, "mail", "send_empty"), True),
        send_mail=_as_bool(_dig(raw, "mail", "send"), False),
        match_mode=str(_dig(raw, "match", "mode", default="keyword") or "keyword").strip().lower(),
        profile_path=_profile_path(_dig(raw, "match", "profile", default="资质.md")),
        match_max_notices=_as_int(_dig(raw, "match", "max_notices"), 80),
        match_content_chars=_as_int(_dig(raw, "match", "content_chars"), 1800),
        match_batch_size=_as_int(_dig(raw, "match", "batch_size"), 8),
        llm_base_url=os.getenv("LLM_BASE_URL")
        or str(_dig(raw, "llm", "base_url", default="https://api.deepseek.com")),
        llm_model=os.getenv("LLM_MODEL") or str(_dig(raw, "llm", "model", default="deepseek-chat")),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
    )

    if os.getenv("ORG_KEYWORDS"):
        settings.org_keywords = _as_list(os.getenv("ORG_KEYWORDS"))
    if os.getenv("TITLE_KEYWORDS"):
        settings.title_keywords = _as_list(os.getenv("TITLE_KEYWORDS"))
    if os.getenv("EXCLUDE_TITLE_KEYWORDS"):
        settings.exclude_title_keywords = _as_list(os.getenv("EXCLUDE_TITLE_KEYWORDS"))
    if os.getenv("NOTICE_KINDS"):
        settings.notice_kinds = _as_list(os.getenv("NOTICE_KINDS"))
    if os.getenv("CATEGORY_KEYWORDS"):
        settings.category_keywords = _as_list(os.getenv("CATEGORY_KEYWORDS"))
    if os.getenv("LOOKBACK_DAYS"):
        settings.lookback_days = _as_int(os.getenv("LOOKBACK_DAYS"), settings.lookback_days)
    if os.getenv("MATCH_MODE"):
        settings.match_mode = os.getenv("MATCH_MODE", "").strip().lower()

    if args is not None:
        if getattr(args, "orgs", None):
            settings.org_keywords = _as_list(args.orgs)
        if getattr(args, "titles", None):
            settings.title_keywords = _as_list(args.titles)
        if getattr(args, "exclude_titles", None):
            settings.exclude_title_keywords = _as_list(args.exclude_titles)
        if getattr(args, "kinds", None):
            settings.notice_kinds = _as_list(args.kinds)
        if getattr(args, "categories", None):
            settings.category_keywords = _as_list(args.categories)
        if getattr(args, "days", None) is not None:
            settings.lookback_days = int(args.days)
        if getattr(args, "mail_to", None):
            settings.mail_to = _as_list(args.mail_to)
        if getattr(args, "user", None):
            settings.site_user = args.user
        if getattr(args, "password", None):
            settings.site_password = args.password
        if getattr(args, "smtp_user", None):
            settings.smtp_user = args.smtp_user
        if getattr(args, "smtp_password", None):
            settings.smtp_password = args.smtp_password
        if getattr(args, "since_hours", None) is not None:
            settings.lookback_hours = int(args.since_hours)
        if getattr(args, "send", False):
            settings.send_mail = True
        if getattr(args, "dry_run", False):
            settings.send_mail = False

    since_hours = getattr(args, "since_hours", None) if args is not None else None
    if since_hours is None:
        settings.lookback_hours = max(1, settings.lookback_days) * 24
    else:
        settings.lookback_days = max(1, (int(since_hours) + 23) // 24)
    settings.notice_kinds = [kind.lower() for kind in settings.notice_kinds]
    if settings.match_mode not in {"keyword", "semantic"}:
        raise SystemExit(f"不支持的匹配方式：{settings.match_mode}。可选 keyword、semantic。")
    if settings.match_batch_size < 1:
        settings.match_batch_size = 1
    if settings.match_max_notices < 1:
        settings.match_max_notices = 1
    unknown = [kind for kind in settings.notice_kinds if kind not in {"tender", "inquiry"}]
    if unknown:
        raise SystemExit(f"不支持的公告类型：{', '.join(unknown)}。可选 tender、inquiry。")
    if not settings.mail_from:
        settings.mail_from = settings.smtp_user
    return settings
