"""Domain models shared by every pipeline stage."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

JOB_ID_RE = re.compile(r"(?:~|%7e)([0-9A-Za-z]{8,})", re.IGNORECASE)
TRACKING_PREFIXES = ("utm_", "ref", "source", "campaign", "aff", "src")

MAX_DESCRIPTION_CHARS = 8000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def extract_job_id(url: str) -> str | None:
    if not url:
        return None
    match = JOB_ID_RE.search(url)
    if match:
        return match.group(1)
    parts = urlsplit(url)
    for key, value in parse_qsl(parts.query):
        if key.lower() in {"jobuid", "job_id", "jobid", "uid"} and len(value) >= 8:
            candidate = re.sub(r"[^0-9A-Za-z]", "", value)
            if len(candidate) >= 8:
                return candidate
    return None


def canonicalize(url: str) -> str:
    """Stable identity for a posting, independent of tracking parameters."""
    if not url:
        return ""
    job_id = extract_job_id(url)
    if job_id:
        return f"https://www.upwork.com/jobs/~{job_id}"
    parts = urlsplit(url)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query)
        if not key.lower().startswith(TRACKING_PREFIXES)
    ]
    return urlunsplit(
        (parts.scheme or "https", parts.netloc, parts.path, urlencode(query), "")
    )


@dataclass
class Client:
    payment_verified: bool | None = None
    rating: float | None = None
    total_spent_usd: float | None = None
    country: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "payment_verified": self.payment_verified,
            "rating": self.rating,
            "total_spent_usd": self.total_spent_usd,
            "country": self.country,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Client":
        data = data or {}
        return cls(
            payment_verified=data.get("payment_verified"),
            rating=data.get("rating"),
            total_spent_usd=data.get("total_spent_usd"),
            country=data.get("country"),
        )


@dataclass
class Job:
    source: str
    url: str
    title: str
    description: str = ""
    ext_id: str = ""
    job_type: str | None = None
    budget_raw: str | None = None
    budget_min_usd: float | None = None
    budget_max_usd: float | None = None
    experience: str | None = None
    skills: list[str] = field(default_factory=list)
    client: Client = field(default_factory=Client)
    proposals_raw: str | None = None
    posted_at: datetime | None = None
    posted_source: str = "unknown"
    fetched_at: datetime = field(default_factory=utcnow)
    parse_version: int = 0
    rowid: int | None = None

    def __post_init__(self) -> None:
        self.canonical_url = canonicalize(self.url) or self.url
        if not self.ext_id:
            self.ext_id = extract_job_id(self.url) or self.canonical_url
        if len(self.description) > MAX_DESCRIPTION_CHARS:
            self.description = self.description[:MAX_DESCRIPTION_CHARS]

    def age_hours(self, now: datetime | None = None) -> float | None:
        if self.posted_at is None:
            return None
        now = now or utcnow()
        posted = self.posted_at
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        return (now - posted).total_seconds() / 3600.0

    def to_row(self) -> dict[str, Any]:
        import json

        return {
            "url": self.canonical_url,
            "source": self.source,
            "ext_id": self.ext_id,
            "title": self.title,
            "description": self.description,
            "job_type": self.job_type,
            "budget_raw": self.budget_raw,
            "budget_min_usd": self.budget_min_usd,
            "budget_max_usd": self.budget_max_usd,
            "experience": self.experience,
            "skills_json": json.dumps(self.skills, ensure_ascii=False),
            "client_json": json.dumps(self.client.to_dict(), ensure_ascii=False),
            "proposals_raw": self.proposals_raw,
            "posted_at": to_iso(self.posted_at),
            "posted_source": self.posted_source,
            "fetched_at": to_iso(self.fetched_at),
            "parse_version": self.parse_version,
        }

    @classmethod
    def from_row(cls, row: Any) -> "Job":
        import json

        client = Client.from_dict(json.loads(row["client_json"] or "{}"))
        rowid = row["rowid"] if "rowid" in row.keys() else None
        return cls(
            source=row["source"],
            url=row["url"],
            title=row["title"],
            description=row["description"] or "",
            ext_id=row["ext_id"] or "",
            job_type=row["job_type"],
            budget_raw=row["budget_raw"],
            budget_min_usd=row["budget_min_usd"],
            budget_max_usd=row["budget_max_usd"],
            experience=row["experience"],
            skills=json.loads(row["skills_json"] or "[]"),
            client=client,
            proposals_raw=row["proposals_raw"],
            posted_at=from_iso(row["posted_at"]),
            posted_source=row["posted_source"] or "unknown",
            fetched_at=from_iso(row["fetched_at"]) or utcnow(),
            parse_version=row["parse_version"] or 0,
            rowid=rowid,
        )

    def index_text(self) -> str:
        """Lowercased blob used by deterministic skill/dealbreaker matching."""
        skills = " ".join(self.skills)
        return " ".join(
            part
            for part in (self.title, self.description, skills, self.experience or "")
            if part
        ).lower()


@dataclass
class RulesVerdict:
    verdict: str  # pass | review | reject
    reasons: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    codes: list[str] = field(default_factory=list)

    @property
    def rejected(self) -> bool:
        return self.verdict == "reject"


@dataclass
class Score:
    score: int | None
    verdict: str  # apply | maybe | skip | unknown
    fits: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    angle: str = ""
    model: str = "rules-only"
    hard_requirements_met: bool | None = None
