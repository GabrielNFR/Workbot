"""Map a raw alert e-mail to structured jobs."""

from __future__ import annotations

import email
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

from ..models import Job
from .extract import (
    choose_title,
    extract_budget,
    extract_client,
    extract_experience,
    extract_posted_at,
    extract_proposals,
)
from .htmltext import Segment, segments_from_html, segments_from_text

PARSE_VERSION = 3
DESCRIPTION_STOP = re.compile(
    r"\b(?:View job details|You received this email|Unsubscribe|This email was sent)\b",
    re.IGNORECASE,
)


def _clean_description(text: str) -> str:
    return DESCRIPTION_STOP.split(text, maxsplit=1)[0].strip()


@dataclass
class ParsedEmail:
    subject: str
    sender: str
    received_at: datetime | None
    jobs: list[Job] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _decode_header(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:  # pragma: no cover - malformed headers are rare
        return value


def _collect_bodies(message: email.message.Message) -> tuple[str, str]:
    html_parts: list[str] = []
    text_parts: list[str] = []

    for part in message.walk():
        content_type = part.get_content_type()
        if content_type not in {"text/html", "text/plain"}:
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        try:
            decoded = payload.decode(charset, errors="replace")
        except LookupError:
            decoded = payload.decode("utf-8", errors="replace")
        if content_type == "text/html":
            html_parts.append(decoded)
        else:
            text_parts.append(decoded)

    return "\n".join(html_parts), "\n".join(text_parts)


def _received_at(message: email.message.Message) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(message.get("Date"))
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_email(raw: bytes, *, now: datetime | None = None) -> ParsedEmail:
    message = email.message_from_bytes(raw)
    subject = _decode_header(message.get("Subject"))
    sender = parseaddr(_decode_header(message.get("From")))[1]
    received_at = _received_at(message)

    html, text = _collect_bodies(message)
    html_segments = segments_from_html(html) if html.strip() else []
    text_segments = segments_from_text(text) if text.strip() else []
    segments = html_segments or text_segments
    one_job = len({segment.url for segment in segments}) == 1
    text_by_url: dict[str, list[str]] = {}
    # Plain-text job links may come before or after their date labels. Do not
    # use a second MIME part to assign dates across multiple jobs.
    if html_segments and one_job:
        for text_segment in text_segments:
            text_by_url.setdefault(text_segment.url, []).append(text_segment.text)

    notes: list[str] = []
    if not segments:
        notes.append("no job link found in the e-mail body")

    jobs: list[Job] = []
    by_url: dict[str, Job] = {}
    for segment in segments:
        posting_context = tuple(text_by_url.get(segment.url, ()))
        if one_job and segment.preamble:
            posting_context += (segment.preamble,)
        job = job_from_segment(segment, received_at, now=now, posting_context=posting_context)
        if job is None:
            continue
        existing = by_url.get(job.canonical_url)
        if existing is not None:
            if len(job.description) > len(existing.description):
                existing.description = job.description
            continue
        by_url[job.canonical_url] = job
        jobs.append(job)

    return ParsedEmail(
        subject=subject,
        sender=sender,
        received_at=received_at,
        jobs=jobs,
        notes=notes,
    )


def job_from_segment(
    segment: Segment,
    received_at: datetime | None,
    *,
    now: datetime | None = None,
    posting_context: tuple[str, ...] = (),
) -> Job | None:
    structured = segment.text
    lines = [line.strip() for line in structured.splitlines() if line.strip()]
    if not lines:
        return None

    body = _clean_description(" ".join(lines))
    title = choose_title(lines)
    budget_min, budget_max, job_type, budget_raw = extract_budget(structured)
    posted_at, posted_source = extract_posted_at(structured, now=received_at or now)
    for fallback_text in posting_context:
        if posted_at is not None:
            break
        posted_at, posted_source = extract_posted_at(fallback_text, now=received_at or now)
    if posted_at is None and received_at is not None:
        posted_at, posted_source = received_at, "email_date"

    return Job(
        source="imap_alert",
        url=segment.url,
        title=title,
        description=body,
        job_type=job_type,
        budget_raw=budget_raw,
        budget_min_usd=budget_min,
        budget_max_usd=budget_max,
        experience=extract_experience(structured),
        client=extract_client(structured),
        proposals_raw=extract_proposals(structured),
        posted_at=posted_at,
        posted_source=posted_source,
        fetched_at=received_at or datetime.now(timezone.utc),
        parse_version=PARSE_VERSION,
    )
