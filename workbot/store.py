"""SQLite persistence: raw emails, jobs, rule verdicts, scores, notifications."""

from __future__ import annotations

import json
import sqlite3
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Job, RulesVerdict, Score, to_iso, utcnow

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS emails (
    message_id TEXT PRIMARY KEY,
    uid TEXT,
    received_at TEXT,
    raw_zlib BLOB NOT NULL,
    parse_version INTEGER NOT NULL,
    parsed_jobs INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS jobs (
    url TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    ext_id TEXT,
    title TEXT NOT NULL,
    description TEXT,
    job_type TEXT,
    budget_raw TEXT,
    budget_min_usd REAL,
    budget_max_usd REAL,
    experience TEXT,
    skills_json TEXT NOT NULL DEFAULT '[]',
    client_json TEXT NOT NULL DEFAULT '{}',
    proposals_raw TEXT,
    posted_at TEXT,
    posted_source TEXT NOT NULL DEFAULT 'unknown',
    fetched_at TEXT NOT NULL,
    parse_version INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS rules (
    url TEXT PRIMARY KEY REFERENCES jobs(url) ON DELETE CASCADE,
    verdict TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scores (
    url TEXT PRIMARY KEY REFERENCES jobs(url) ON DELETE CASCADE,
    score INTEGER,
    verdict TEXT,
    fits_json TEXT,
    gaps_json TEXT,
    risks_json TEXT,
    angle TEXT,
    model TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    channel TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notifications_created_at
    ON notifications(created_at);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    signal TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Store:
    SCHEMA_VERSION = 2

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def migrate(self) -> None:
        current = int(self._conn.execute("PRAGMA user_version").fetchone()[0])
        if current >= self.SCHEMA_VERSION:
            return
        with self._conn:
            if current < 2:
                columns = {
                    row["name"] for row in self._conn.execute("PRAGMA table_info(jobs)")
                }
                if columns and "updated_at" not in columns:
                    self._conn.execute("ALTER TABLE jobs ADD COLUMN updated_at TEXT")
                if columns:
                    self._conn.execute(
                        "UPDATE jobs SET updated_at = created_at "
                        "WHERE updated_at IS NULL OR updated_at = ''"
                    )
            self._conn.executescript(SCHEMA)
            self._conn.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")

    # -- key/value ---------------------------------------------------------

    def kv_get(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def kv_set(self, key: str, value: str) -> None:
        self.kv_set_many({key: value})

    def kv_set_many(self, values: dict[str, str]) -> None:
        """Update related metadata together in one transaction."""
        with self._conn:
            self._conn.executemany(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                values.items(),
            )

    # -- emails ------------------------------------------------------------

    def save_email(
        self,
        message_id: str,
        uid: str,
        received_at: str | None,
        raw: bytes,
        parse_version: int,
    ) -> bool:
        try:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO emails(message_id, uid, received_at, raw_zlib, parse_version) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (message_id, uid, received_at, zlib.compress(raw), parse_version),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def set_email_job_count(self, message_id: str, count: int) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE emails SET parsed_jobs = ? WHERE message_id = ?",
                (count, message_id),
            )

    def iter_emails(
        self, *, newest_first: bool = False, limit: int | None = None
    ) -> Iterable[tuple[str, bytes, int]]:
        order = "DESC" if newest_first else "ASC"
        query = (
            "SELECT message_id, raw_zlib, parse_version FROM emails "
            f"ORDER BY received_at {order}"
        )
        params: tuple[int, ...] = ()
        if limit is not None:
            query += " LIMIT ?"
            params = (limit,)
        cursor = self._conn.execute(query, params)
        for row in cursor:
            yield row["message_id"], zlib.decompress(row["raw_zlib"]), row["parse_version"]

    # -- jobs --------------------------------------------------------------

    def save_job(self, job: Job) -> bool:
        row = job.to_row()
        row["created_at"] = to_iso(utcnow())
        row["updated_at"] = row["created_at"]
        columns = ", ".join(row.keys())
        placeholders = ", ".join("?" for _ in row)
        try:
            with self._conn:
                cursor = self._conn.execute(
                    f"INSERT INTO jobs({columns}) VALUES({placeholders})",
                    tuple(row.values()),
                )
            job.rowid = cursor.lastrowid
            return True
        except sqlite3.IntegrityError:
            return False

    def get_job_row(self, url: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT rowid, * FROM jobs WHERE url = ?", (url,)
        ).fetchone()

    def get_job(self, url: str) -> Job | None:
        row = self.get_job_row(url)
        return Job.from_row(row) if row else None

    def get_job_by_rowid(self, rowid: int) -> Job | None:
        row = self._conn.execute(
            "SELECT rowid, * FROM jobs WHERE rowid = ?", (rowid,)
        ).fetchone()
        return Job.from_row(row) if row else None

    def upsert_job(self, job: Job) -> str:
        """Insert a parsed job or refresh its parsed fields.

        Status, notifications, scores and feedback are left untouched, so a
        reparse never re-alerts or rewrites a decision.
        """
        row = job.to_row()
        existing = self.get_job(job.canonical_url)
        if existing is None:
            row["created_at"] = to_iso(utcnow())
            row["updated_at"] = row["created_at"]
            columns = ", ".join(row.keys())
            placeholders = ", ".join("?" for _ in row)
            with self._conn:
                cursor = self._conn.execute(
                    f"INSERT INTO jobs({columns}) VALUES({placeholders})",
                    tuple(row.values()),
                )
            job.rowid = cursor.lastrowid
            return "inserted"

        row.pop("fetched_at", None)
        row["updated_at"] = to_iso(utcnow())
        assignments = ", ".join(f"{key} = ?" for key in row if key != "url")
        values = [value for key, value in row.items() if key != "url"]
        with self._conn:
            self._conn.execute(
                f"UPDATE jobs SET {assignments} WHERE url = ?",
                (*values, job.canonical_url),
            )
        return "updated"

    def set_email_parse(
        self, message_id: str, parse_version: int, job_count: int
    ) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE emails SET parse_version = ?, parsed_jobs = ? WHERE message_id = ?",
                (parse_version, job_count, message_id),
            )

    def set_status(self, url: str, status: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE url = ?",
                (status, to_iso(utcnow()), url),
            )

    def rejected_jobs(
        self, *, latest: int | None = None, url: str | None = None
    ) -> list[sqlite3.Row]:
        """Stored rejections eligible for the truncation-review check."""
        if url:
            cursor = self._conn.execute(
                "SELECT rowid, * FROM jobs WHERE url = ? AND status = 'rejected'",
                (url,),
            )
            return list(cursor)
        query = (
            "SELECT rowid, * FROM jobs WHERE status = 'rejected' "
            "ORDER BY created_at DESC"
        )
        params: tuple[int, ...] = ()
        if latest is not None:
            query += " LIMIT ?"
            params = (latest,)
        return list(self._conn.execute(query, params))

    def redispatch_jobs(
        self, *, latest: int | None = None, url: str | None = None
    ) -> list[sqlite3.Row]:
        """Held/skipped jobs that can be sent again under the current policy."""
        if url:
            cursor = self._conn.execute(
                "SELECT rowid, * FROM jobs WHERE url = ? AND status IN ('held', 'skipped')",
                (url,),
            )
            return list(cursor)
        query = (
            "SELECT rowid, * FROM jobs WHERE status IN ('held', 'skipped') "
            "ORDER BY created_at DESC"
        )
        params: tuple[int, ...] = ()
        if latest is not None:
            query += " LIMIT ?"
            params = (latest,)
        return list(self._conn.execute(query, params))

    def list_jobs(self, limit: int = 20, status: str | None = None) -> list[sqlite3.Row]:
        if status:
            cursor = self._conn.execute(
                "SELECT rowid, * FROM jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            )
        else:
            cursor = self._conn.execute(
                "SELECT rowid, * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            )
        return list(cursor)

    # -- rules / scores ----------------------------------------------------

    def get_rules(self, url: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM rules WHERE url = ?", (url,)
        ).fetchone()

    def notifications_for(self, url: str) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM notifications WHERE url = ? "
                "ORDER BY created_at DESC, id DESC",
                (url,),
            )
        )

    def latest_feedback(self, url: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM feedback WHERE url = ? ORDER BY id DESC LIMIT 1",
            (url,),
        ).fetchone()

    def rejected_with_reasons(self, since: str | None = None) -> list[sqlite3.Row]:
        query = (
            "SELECT j.url AS url, j.title AS title, j.status AS status, "
            "s.score AS score, s.verdict AS score_verdict, "
            "r.verdict AS verdict, "
            "r.reasons_json AS reasons_json, "
            "COALESCE(r.created_at, j.updated_at) AS rejected_at "
            "FROM jobs j LEFT JOIN rules r ON r.url = j.url "
            "LEFT JOIN scores s ON s.url = r.url "
            "WHERE j.status IN ('rejected', 'skip')"
        )
        params: tuple[str, ...] = ()
        if since:
            query += " AND COALESCE(r.created_at, j.updated_at) >= ?"
            params = (since,)
        query += " ORDER BY COALESCE(r.created_at, j.updated_at) DESC, j.url ASC"
        return list(self._conn.execute(query, params))

    def save_rules(self, url: str, verdict: RulesVerdict) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO rules(url, verdict, reasons_json, created_at) VALUES(?, ?, ?, ?) "
                "ON CONFLICT(url) DO UPDATE SET verdict = excluded.verdict, "
                "reasons_json = excluded.reasons_json, created_at = excluded.created_at",
                (
                    url,
                    verdict.verdict,
                    json.dumps(verdict.reasons, ensure_ascii=False),
                    to_iso(utcnow()),
                ),
            )

    def save_score(self, url: str, score: Score) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO scores(url, score, verdict, fits_json, gaps_json, risks_json, "
                "angle, model, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(url) DO UPDATE SET score = excluded.score, "
                "verdict = excluded.verdict, fits_json = excluded.fits_json, "
                "gaps_json = excluded.gaps_json, risks_json = excluded.risks_json, "
                "angle = excluded.angle, model = excluded.model, "
                "created_at = excluded.created_at",
                (
                    url,
                    score.score,
                    score.verdict,
                    json.dumps(score.fits, ensure_ascii=False),
                    json.dumps(score.gaps, ensure_ascii=False),
                    json.dumps(score.risks, ensure_ascii=False),
                    score.angle,
                    score.model,
                    to_iso(utcnow()),
                ),
            )

    def get_score(self, url: str) -> Score | None:
        row = self._conn.execute("SELECT * FROM scores WHERE url = ?", (url,)).fetchone()
        if not row:
            return None
        return Score(
            score=row["score"],
            verdict=row["verdict"] or "unknown",
            fits=json.loads(row["fits_json"] or "[]"),
            gaps=json.loads(row["gaps_json"] or "[]"),
            risks=json.loads(row["risks_json"] or "[]"),
            angle=row["angle"] or "",
            model=row["model"] or "",
        )

    def delete_score(self, url: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM scores WHERE url = ?", (url,))

    # -- notifications -----------------------------------------------------

    def record_notification(
        self, url: str, channel: str, kind: str, status: str = "sent"
    ) -> int:
        with self._conn:
            cursor = self._conn.execute(
                "INSERT INTO notifications(url, channel, kind, status, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (url, channel, kind, status, to_iso(utcnow())),
            )
        return int(cursor.lastrowid)

    def set_notification_status(self, notification_id: int, status: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE notifications SET status = ? WHERE id = ?",
                (status, notification_id),
            )

    def pending_alert_notifications(self) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT n.id, n.url, n.status FROM notifications n "
                "JOIN jobs j ON j.url = n.url "
                "WHERE n.kind = 'alert' AND n.status IN ('pending', 'failed') "
                "AND j.status IN ('new', 'pending') ORDER BY n.id ASC"
            )
        )

    def count_notifications(
        self, since: datetime, kind: str | None = None, channel: str | None = None
    ) -> int:
        clauses = ["created_at >= ?", "status = 'sent'"]
        params: list[Any] = [to_iso(since)]
        if kind:
            clauses.append("kind = ?")
            params.append(kind)
        if channel:
            clauses.append("channel = ?")
            params.append(channel)
        query = f"SELECT COUNT(*) AS total FROM notifications WHERE {' AND '.join(clauses)}"
        return int(self._conn.execute(query, params).fetchone()["total"])

    def already_notified(self, url: str, kind: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM notifications WHERE url = ? AND kind = ? LIMIT 1",
            (url, kind),
        ).fetchone()
        return row is not None

    def last_notification_at(self) -> datetime | None:
        row = self._conn.execute(
            "SELECT created_at FROM notifications ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        return datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))

    # -- feedback ----------------------------------------------------------

    def add_feedback(self, url: str, signal: str) -> None:
        """Store the latest vote for a job; a new vote replaces the old one."""
        with self._conn:
            self._conn.execute("DELETE FROM feedback WHERE url = ?", (url,))
            self._conn.execute(
                "INSERT INTO feedback(url, signal, created_at) VALUES(?, ?, ?)",
                (url, signal, to_iso(utcnow())),
            )

    def feedback_summary(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT signal, COUNT(*) AS total FROM feedback GROUP BY signal"
        ).fetchall()
        return {row["signal"]: int(row["total"]) for row in rows}

    def feedback_jobs(self, since: str | None = None) -> list[sqlite3.Row]:
        """Latest feedback per job, joined with its score."""
        query = """
            SELECT j.*, s.score AS score, f.signal AS signal,
                   f.created_at AS feedback_at
            FROM feedback f
            JOIN jobs j ON j.url = f.url
            LEFT JOIN scores s ON s.url = j.url
            WHERE f.id IN (SELECT MAX(id) FROM feedback GROUP BY url)
        """
        params: tuple[str, ...] = ()
        if since:
            query += " AND f.created_at >= ?"
            params = (since,)
        query += " ORDER BY f.created_at ASC"
        return list(self._conn.execute(query, params))

    def stats(self) -> dict[str, int]:
        def scalar(query: str) -> int:
            return int(self._conn.execute(query).fetchone()[0])

        return {
            "jobs": scalar("SELECT COUNT(*) FROM jobs"),
            "alerts": scalar(
                "SELECT COUNT(*) FROM notifications "
                "WHERE kind = 'alert' AND status = 'sent'"
            ),
            "digests": scalar(
                "SELECT COUNT(*) FROM notifications "
                "WHERE kind = 'digest' AND status = 'sent'"
            ),
            "rejected": scalar("SELECT COUNT(*) FROM rules WHERE verdict = 'reject'"),
            "scored": scalar("SELECT COUNT(*) FROM scores WHERE score IS NOT NULL"),
        }
