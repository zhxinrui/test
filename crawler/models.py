from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


KIND_TENDER = "tender"
KIND_INQUIRY = "inquiry"

KIND_LABELS = {
    KIND_TENDER: "招标公告",
    KIND_INQUIRY: "询价公告",
}


@dataclass(slots=True)
class Notice:
    uid: str
    kind: str
    org: str
    title: str
    number: str
    category: str
    published_at: datetime | None
    deadline: datetime | None
    url: str
    login_url: str = ""
    content_html: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def kind_label(self) -> str:
        return KIND_LABELS.get(self.kind, self.kind)
