from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from .models import Notice


class NoticeStore:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "NoticeStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _init(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notices (
                uid TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                org TEXT,
                title TEXT,
                number TEXT,
                category TEXT,
                published_at TEXT,
                deadline TEXT,
                url TEXT,
                notified_at TEXT
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                fetched INTEGER DEFAULT 0,
                matched INTEGER DEFAULT 0,
                notified INTEGER DEFAULT 0,
                dry_run INTEGER DEFAULT 0,
                note TEXT
            );
            """
        )
        self._conn.commit()

    def unseen(self, notices: list[Notice]) -> list[Notice]:
        fresh: list[Notice] = []
        for notice in notices:
            row = self._conn.execute(
                "SELECT uid FROM notices WHERE uid = ?",
                (notice.uid,),
            ).fetchone()
            if row is None:
                fresh.append(notice)
        return fresh

    def mark_notified(self, notices: list[Notice], notified_at: datetime) -> None:
        stamp = notified_at.strftime("%Y-%m-%d %H:%M:%S")
        for notice in notices:
            self._conn.execute(
                """
                INSERT INTO notices (
                    uid, kind, org, title, number, category,
                    published_at, deadline, url, notified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET notified_at = excluded.notified_at
                """,
                (
                    notice.uid,
                    notice.kind,
                    notice.org,
                    notice.title,
                    notice.number,
                    notice.category,
                    notice.published_at.strftime("%Y-%m-%d %H:%M:%S") if notice.published_at else "",
                    notice.deadline.strftime("%Y-%m-%d %H:%M:%S") if notice.deadline else "",
                    notice.url,
                    stamp,
                ),
            )
        self._conn.commit()

    def record_run(
        self,
        started_at: datetime,
        fetched: int,
        matched: int,
        notified: int,
        dry_run: bool,
        note: str = "",
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO runs (started_at, finished_at, fetched, matched, notified, dry_run, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                started_at.strftime("%Y-%m-%d %H:%M:%S"),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                fetched,
                matched,
                notified,
                1 if dry_run else 0,
                note,
            ),
        )
        self._conn.commit()
