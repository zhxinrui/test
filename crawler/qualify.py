"""按资质说明理解招标标题和公开正文，推荐可承接的项目。"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime

import httpx

from .config import Settings
from .models import Notice

logger = logging.getLogger(__name__)

_TAG = re.compile(r"(?is)<(script|style).*?>.*?</\1>|<[^>]+>")
_SPACE = re.compile(r"\s+")
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def load_profile(settings: Settings) -> list[str]:
    path = settings.profile_path
    if not path.is_file():
        raise SystemExit(f"找不到资质说明：{path}")
    lines = []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            lines.append(line)
    if not lines:
        raise SystemExit(f"资质说明是空的：{path}")
    return lines


def html_to_text(raw: str, limit: int) -> str:
    text = html.unescape(_TAG.sub(" ", raw or ""))
    text = _SPACE.sub(" ", text).strip()
    if limit > 0 and len(text) > limit:
        return text[:limit]
    return text


def parse_recommendations(text: str) -> list[dict]:
    raw = (text or "").strip()
    fence = _FENCE.search(raw)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("模型没有返回 JSON")
        data = json.loads(raw[start : end + 1])
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("recommendations") or data.get("items") or []
    else:
        items = []
    if not isinstance(items, list):
        raise ValueError("推荐结果不是列表")
    return [item for item in items if isinstance(item, dict)]


def canon_qualification(text: str, lines: list[str]) -> str | None:
    folded = _SPACE.sub("", text or "")
    if not folded:
        return None
    if folded in lines:
        return folded
    hits = [line for line in lines if line in folded or (len(folded) >= 4 and folded in line)]
    if not hits:
        return None
    return max(hits, key=len)


def cap_notices(notices: list[Notice], limit: int) -> tuple[list[Notice], int]:
    """招标和询价按发布时间一起保留。超出上限时丢掉较旧的，并返回丢掉的条数。"""
    ordered = sorted(notices, key=lambda notice: notice.published_at or datetime.min, reverse=True)
    if len(ordered) <= limit:
        return ordered, 0
    return ordered[:limit], len(ordered) - len(ordered[:limit])


def _chat_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _payload(notice: Notice, short_id: str, settings: Settings) -> dict[str, str]:
    if notice.content_html:
        content = html_to_text(notice.content_html, settings.match_content_chars)
    else:
        content = "（没有公开正文。请只根据标题判断，标题已写明的工作属于某项资质时必须推荐。）"
    return {
        "id": short_id,
        "kind": notice.kind_label,
        "org": notice.org,
        "title": notice.title,
        "category": notice.category,
        "content": content,
    }


def _messages(profile: list[str], batch: list[dict[str, str]]) -> list[dict[str, str]]:
    qualifications = "\n".join(f"- {line}" for line in profile)
    payload = json.dumps(batch, ensure_ascii=False)
    return [
        {
            "role": "system",
            "content": (
                "你是施工企业的公告筛选助手。招标公告和询价公告使用同一标准。"
                "只要公告里的工作属于给定资质中的任何一项，就推荐，不能因为类型是询价公告而排除。"
                "按工作内容的意思判断，不要因为标题没写资质全称就排除。"
                "施工、安装、制作安装、整治、改造都要推荐；与资质对应的设备或工程的维护、保养、检修、修理、维保也同样推荐。"
                "询价公告通常没有正文，只看标题。标题已经写明工作内容的，必须推荐，不能因为缺少正文或因为是询价而放弃。"
                "与这些资质无关的纯货物、备件、材料采购，以及办公、后勤类公告，不要推荐。"
                "只输出一个 JSON 对象，不要 Markdown。"
                '格式：{"recommendations":[{"id":"1","qualification":"资质原文中的一条","reason":"一句话说明哪部分工作对应哪项资质"}]}'
            ),
        },
        {
            "role": "user",
            "content": f"企业资质：\n{qualifications}\n\n公告列表：\n{payload}",
        },
    ]


def _complete(settings: Settings, messages: list[dict[str, str]]) -> list[dict]:
    url = _chat_url(settings.llm_base_url)
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }
    body = {
        "model": settings.llm_model,
        "temperature": 0,
        "max_tokens": 2500,
        "messages": messages,
    }
    last_error: Exception | None = None
    with httpx.Client(timeout=120.0) as client:
        for attempt in range(2):
            try:
                response = client.post(url, headers=headers, json=body)
                response.raise_for_status()
                data = response.json()
                text = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            except httpx.HTTPStatusError as exc:
                detail = (exc.response.text or "")[:300]
                last_error = RuntimeError(f"HTTP {exc.response.status_code} {detail}")
                logger.warning("模型请求失败（第 %s 次）：%s", attempt + 1, last_error)
                continue
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                last_error = exc
                logger.warning("模型请求失败（第 %s 次）：%s", attempt + 1, exc)
                continue
            try:
                return parse_recommendations(text)
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                logger.warning("模型结果无法解析（第 %s 次）：%s", attempt + 1, exc)
                body = {
                    **body,
                    "messages": messages
                    + [
                        {"role": "assistant", "content": text[:4000]},
                        {
                            "role": "user",
                            "content": '只输出合法 JSON：{"recommendations":[]}。不要 Markdown。',
                        },
                    ],
                }
    raise SystemExit(f"语义推荐失败：{last_error}")


def recommend(settings: Settings, notices: list[Notice]) -> list[Notice]:
    if not notices:
        return []
    profile = load_profile(settings)
    settings.require_llm()
    chosen: list[Notice] = []
    size = settings.match_batch_size
    for offset in range(0, len(notices), size):
        batch = notices[offset : offset + size]
        payload = [_payload(notice, str(index + 1), settings) for index, notice in enumerate(batch)]
        logger.info("语义判断 %s-%s / %s", offset + 1, offset + len(batch), len(notices))
        items = _complete(settings, _messages(profile, payload))
        by_id = {str(item.get("id")).strip(): item for item in items if item.get("id") is not None}
        for index, notice in enumerate(batch):
            item = by_id.get(str(index + 1))
            if not item or item.get("match") is False:
                continue
            qualification = canon_qualification(str(item.get("qualification") or ""), profile)
            reason = str(item.get("reason") or "").strip()
            if not qualification or not reason:
                logger.info("丢弃无法对应资质的结果：%s", notice.title)
                continue
            notice.extra["qualification"] = qualification
            notice.extra["reason"] = reason
            chosen.append(notice)
    return chosen
