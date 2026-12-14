"""Best-effort field extraction from unstructured alert text.

Alert e-mails are not a stable API: layouts change, localisation changes, and
some fields are simply absent. Every extractor here returns ``None`` instead of
guessing, so the pipeline can decide what to do with missing data.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from ..models import Client, utcnow

MONEY = re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM]?)")
MONEY_SUFFIX = {"k": 1_000.0, "m": 1_000_000.0}
BUDGET_LABEL = re.compile(
    r"(?:budget|hourly range|hourly rate|hourly|fixed[- ]price|contract type)\s*:?\s*([\s\S]{0,120})",
    re.IGNORECASE,
)
BUDGET_STOP = re.compile(
    r"\b(?:expert|intermediate|entry level|proposals?|payment|posted|skills?)\b",
    re.IGNORECASE,
)
HOUR_HINT = re.compile(r"(?:/\s*hr\b|per hour|hourly)", re.IGNORECASE)
FIXED_HINT = re.compile(r"fixed[- ]price|fixed price|fixed", re.IGNORECASE)
SPENT_HINT = re.compile(r"spent", re.IGNORECASE)
RATING = [
    re.compile(r"([0-9]\.[0-9]{1,2})\s*★"),
    re.compile(r"★\s*([0-9]\.[0-9]{1,2})"),
    re.compile(r"([0-9]\.[0-9]{1,2})\s*(?:stars?|rating)", re.IGNORECASE),
    # Upwork alert e-mails show "Payment verified • 5.0 • $200 spent".
    re.compile(
        r"payment (?:un)?verified[\s\S]{0,40}?([0-9]\.[0-9]{1,2})", re.IGNORECASE
    ),
]
PROPOSALS = re.compile(
    r"(?:proposals?\s*:?\s*(less\s+than\s*\d+|\d+\s*(?:to|-|–)\s*\d+|\d+\+))"
    r"|(?:less\s+than\s*)?(\d+\s*(?:to|-|–)\s*\d+)\s+proposals?"
    r"|(\d+\+?)\s+proposals?",
    re.IGNORECASE,
)
EXPERIENCE = re.compile(r"\b(entry level|intermediate|expert)\b", re.IGNORECASE)
POSTED_RELATIVE = re.compile(
    r"posted\s+(?:about\s+)?([0-9]+)\s*(minute|hour|day|week)s?\s*ago", re.IGNORECASE
)
POSTED_DATE = re.compile(
    r"\bposted\s+(?:(?:mon|tue|wed|thu|fri|sat|sun),?\s+)?"
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+([0-9]{1,2})\b",
    re.IGNORECASE,
)
POSTED_MONTHS = {
    name: number
    for number, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)
}
POSTED_KEYWORDS = [
    (re.compile(r"posted\s+(just\s+now|moments?\s+ago)", re.IGNORECASE), timedelta(minutes=1)),
    (re.compile(r"posted\s+yesterday", re.IGNORECASE), timedelta(days=1)),
]

TITLE_NOISE = re.compile(
    r"^(?:posted|new|view job|apply now|open job|hourly|fixed[- ]price|contract|expert|"
    r"intermediate|entry level|proposals?|payment|budget|less than|more than|\$|★)",
    re.IGNORECASE,
)


def money_to_usd(amount: str, suffix: str) -> float:
    value = float(amount.replace(",", ""))
    return value * MONEY_SUFFIX.get(suffix.lower(), 1.0)


def _money_tokens(window: str) -> list[float]:
    values: list[float] = []
    for match in MONEY.finditer(window):
        trailing = window[match.end() : match.end() + 12]
        if SPENT_HINT.search(trailing):
            continue
        values.append(money_to_usd(match.group(1), match.group(2)))
    return values


def extract_budget(text: str) -> tuple[float | None, float | None, str | None, str | None]:
    """Return (min, max, kind, raw) where kind is hourly|fixed|None."""
    window = ""
    label_match = BUDGET_LABEL.search(text)
    if label_match:
        window = BUDGET_STOP.split(label_match.group(1))[0].strip()

    kind: str | None = None
    if HOUR_HINT.search(text):
        kind = "hourly"
    elif FIXED_HINT.search(text):
        kind = "fixed"

    values = _money_tokens(window) or _money_tokens(text[:600])
    if not values:
        return None, None, kind, window.strip() or None

    if len(values) >= 2:
        low, high = sorted(values[:2])
    else:
        low = high = values[0]

    money_matches = list(MONEY.finditer(window))
    if money_matches:
        first = money_matches[0]
        last = money_matches[min(1, len(money_matches) - 1)]
        raw = window[first.start() : last.end()].strip()
    else:
        raw = window.strip()
    return low, high, kind, raw or None


def extract_client(text: str) -> Client:
    lowered = text.lower()
    verified: bool | None = None
    if "payment unverified" in lowered or "payment not verified" in lowered:
        verified = False
    elif "payment verified" in lowered or "verified payment" in lowered:
        verified = True

    rating: float | None = None
    for pattern in RATING:
        match = pattern.search(text)
        if match:
            try:
                rating = float(match.group(1))
            except ValueError:
                rating = None
            if rating is not None:
                break

    spent: float | None = None
    spent_match = re.search(
        r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM]?)\s*(?:spent|total spent)",
        text,
        re.IGNORECASE,
    )
    if spent_match:
        spent = money_to_usd(spent_match.group(1), spent_match.group(2))

    return Client(payment_verified=verified, rating=rating, total_spent_usd=spent)


def extract_proposals(text: str) -> str | None:
    match = PROPOSALS.search(text)
    if not match:
        return None
    for group in match.groups():
        if group:
            return group.strip()
    return None


def extract_experience(text: str) -> str | None:
    match = EXPERIENCE.search(text)
    return match.group(1).title() if match else None


def extract_posted_at(text: str, now: datetime | None = None) -> tuple[datetime | None, str]:
    now = now or utcnow()
    match = POSTED_RELATIVE.search(text)
    if match:
        amount = int(match.group(1))
        unit = match.group(2).lower()
        delta = {
            "minute": timedelta(minutes=amount),
            "hour": timedelta(hours=amount),
            "day": timedelta(days=amount),
            "week": timedelta(weeks=amount),
        }[unit]
        return now - delta, "relative_estimate"

    for pattern, delta in POSTED_KEYWORDS:
        if pattern.search(text):
            return now - delta, "relative_estimate"

    match = POSTED_DATE.search(text)
    if match:
        month = POSTED_MONTHS[match.group(1).lower()]
        day = int(match.group(2))
        year = now.year - int((month, day) > (now.month, now.day))
        try:
            # A calendar date has no clock time. Use the latest possible
            # instant on that local date so an uncertain age cannot hold early.
            end_of_day = now.replace(
                year=year, month=month, day=day, hour=23, minute=59, second=59,
                microsecond=999999,
            )
        except ValueError:
            pass
        else:
            return min(end_of_day, now), "absolute_date_estimate"

    if re.search(r"\bthis job was just posted\b", text, re.IGNORECASE):
        return now, "relative_estimate"

    return None, "unknown"


def choose_title(lines: list[str]) -> str:
    for line in lines:
        candidate = line.strip()
        if len(candidate) >= 6 and not TITLE_NOISE.match(candidate):
            return candidate[:200]
    for line in lines:
        if line.strip():
            return line.strip()[:200]
    return "(sem titulo)"


__all__ = [
    "choose_title",
    "extract_budget",
    "extract_client",
    "extract_experience",
    "extract_posted_at",
    "extract_proposals",
]
