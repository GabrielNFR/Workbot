"""Deterministic gates applied before any model call.

Cheap rules keep token spend and latency down: only jobs that survive here are
worth an LLM call. Every rejection records a human-readable reason.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from ..config import GatesSettings
from ..i18n import t
from ..models import Job, RulesVerdict
from ..profile import Profile

_SEPARATORS = re.compile(r"[^0-9a-z+#]+")
TRUNCATION_RE = re.compile(r"(?:…|\.\.\.)\s*more\b", re.IGNORECASE)

_HARD_SECTION_LABELS = frozenset(
    {
        "must have",
        "minimum requirements",
        "minimum qualifications",
        "pre requisites",
        "prerequisites",
        "required skills",
        "requirements",
        "qualifications",
    }
)
_NON_HARD_SECTION_LABELS = frozenset(
    {
        "nice to have",
        "preferred",
        "preferred skills",
        "responsibilities",
        "benefits",
        "about",
        "about the job",
        "about you",
        "skills",
        "experience",
        "deliverables",
        "scope",
        "timeline",
        "project details",
    }
)
_GENERIC_REQUIREMENT_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "or",
        "the",
        "to",
        "for",
        "on",
        "in",
        "of",
        "with",
        "plus",
        "api",
        "apis",
        "backend",
        "back",
        "front",
        "frontend",
        "end",
        "web",
        "development",
        "software",
        "developer",
        "developers",
        "engineer",
        "engineers",
        "engineering",
        "full",
        "stack",
        "fullstack",
        "application",
        "applications",
        "programming",
        "coding",
        "experience",
        "years",
        "year",
        "knowledge",
        "familiarity",
        "strong",
        "good",
        "skills",
        "skill",
        "required",
        "requirements",
        "preferred",
        "nice",
        "have",
        "senior",
        "junior",
        "mid",
        "level",
    }
)
_GENERIC_REQUIREMENT_TOKEN = re.compile(r"^\d+\+?$")


def _fold_accents(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def normalize(text: str) -> str:
    return " ".join(_SEPARATORS.sub(" ", _fold_accents(text or "").lower()).split())


def contains(haystack: str, needle: str) -> bool:
    needle_norm = normalize(needle)
    if not needle_norm:
        return False
    pattern = r"(?<![0-9a-z+#])" + re.escape(needle_norm) + r"(?![0-9a-z+#])"
    return re.search(pattern, haystack) is not None


def is_truncated(description: str | None) -> bool:
    return bool(TRUNCATION_RE.search(description or ""))


def _heading_parts(line: str) -> tuple[str, str] | None:
    text = line.strip()
    if not text:
        return None
    text = re.sub(r"^[#>*_`~\-+]+\s*", "", text)
    if ":" in text:
        label, _, inline = text.partition(":")
    else:
        label, inline = text, ""
    label_norm = normalize(label)
    if not label_norm:
        return None
    return label_norm, inline.strip()


def _clean_item(text: str) -> str:
    item = text.strip()
    item = re.sub(r"^\s*(?:[-*•+]\s+|\d+[.)]\s+)", "", item).strip()
    return item.strip("*_` ").strip()


def _split_items(text: str) -> list[str]:
    cleaned = _clean_item(text)
    if not cleaned:
        return []
    return [part.strip() for part in re.split(r"[,;]", cleaned) if part.strip()]


def _is_generic_item(item: str) -> bool:
    tokens = normalize(item).split()
    if not tokens:
        return True
    return all(
        token in _GENERIC_REQUIREMENT_WORDS
        or _GENERIC_REQUIREMENT_TOKEN.match(token)
        for token in tokens
    )


def hard_requirement_items(description: str) -> list[str]:
    """Extract concrete items from explicit optional-requirement sections."""
    items: list[str] = []
    seen: set[str] = set()
    in_section = False

    def add(candidates: list[str]) -> None:
        for candidate in candidates:
            item = _clean_item(candidate)
            normalized = normalize(item)
            if not normalized or _is_generic_item(item) or normalized in seen:
                continue
            seen.add(normalized)
            items.append(item)

    for line in (description or "").splitlines():
        if not line.strip():
            in_section = False
            continue

        heading = _heading_parts(line)
        if heading is not None:
            label, inline = heading
            if label in _HARD_SECTION_LABELS:
                in_section = True
                if inline:
                    add(_split_items(inline))
                continue
            if label in _NON_HARD_SECTION_LABELS or line.rstrip().endswith(":"):
                in_section = False
                continue

        if in_section:
            add(_split_items(line))

    return items


def proposals_lower_bound(raw: str | None) -> int | None:
    if not raw:
        return None
    numbers = re.findall(r"[0-9]+", raw)
    return int(numbers[0]) if numbers else None


class Gatekeeper:
    def __init__(self, profile: Profile, gates: GatesSettings, language: str = "en") -> None:
        self.profile = profile
        self.gates = gates
        self.language = language

    def _t(self, key: str, **kwargs: object) -> str:
        return t(key, language=self.language, **kwargs)

    def evaluate(self, job: Job) -> RulesVerdict:
        reasons: list[str] = []
        signals: list[str] = []
        codes: list[str] = []
        text = normalize(job.index_text())

        core_hits = [skill for skill in self.profile.core_skills if contains(text, skill)]
        avoid_hits = [skill for skill in self.profile.avoid_skills if contains(text, skill)]
        dealbreakers = [
            phrase for phrase in self.profile.dealbreakers if contains(text, phrase)
        ]

        if dealbreakers:
            reasons.append(self._t("rules.dealbreaker", list="; ".join(dealbreakers)))
            codes.append("dealbreaker")
        if not core_hits:
            reasons.append(self._t("rules.no_core"))
            codes.append("no_core")
        if avoid_hits and not core_hits:
            reasons.append(self._t("rules.only_avoided", list=", ".join(avoid_hits)))
            codes.append("only_avoided")
        elif avoid_hits:
            signals.append(self._t("rules.avoided_signal", list=", ".join(avoid_hits)))
        if core_hits:
            signals.append(self._t("rules.core_signal", list=", ".join(core_hits)))

        if not is_truncated(job.description):
            hard_items = hard_requirement_items(job.description)
            if hard_items:
                hard_skills = tuple(self.profile.core_skills) + tuple(
                    self.profile.strong_skills
                )
                matched = any(
                    contains(normalize(item), skill)
                    for item in hard_items
                    for skill in hard_skills
                )
                if not matched:
                    reasons.append(
                        self._t(
                            "rules.hard_requirements",
                            list="; ".join(hard_items),
                        )
                    )
                    codes.append("hard_requirements")

        reasons.extend(self._budget_reasons(job, signals, codes))

        if self.gates.require_payment_verified:
            if job.client.payment_verified is False:
                reasons.append(self._t("rules.unverified"))
                codes.append("unverified")
            elif job.client.payment_verified is None:
                signals.append(self._t("rules.unknown_payment"))

        proposals = proposals_lower_bound(job.proposals_raw)
        if proposals is not None and proposals > self.gates.max_proposals:
            reasons.append(
                self._t(
                    "rules.proposals_cap",
                    count=proposals,
                    cap=self.gates.max_proposals,
                )
            )
            codes.append("proposals_cap")

        verdict = "reject" if reasons else "pass"
        return RulesVerdict(verdict=verdict, reasons=reasons, signals=signals, codes=codes)

    def _budget_reasons(
        self, job: Job, signals: list[str], codes: list[str]
    ) -> list[str]:
        kind = job.job_type
        if kind is None and job.budget_raw:
            lowered = job.budget_raw.lower()
            if "/hr" in lowered or "hourly" in lowered:
                kind = "hourly"
            elif "fixed" in lowered:
                kind = "fixed"

        if job.budget_max_usd is None:
            if self.gates.unknown_budget == "reject":
                codes.append("unknown_budget")
                return [self._t("rules.unknown_budget")]
            signals.append(self._t("rules.unknown_budget"))
            return []

        if kind == "hourly" and job.budget_max_usd < self.profile.rates.hourly_min_usd:
            codes.append("hourly_floor")
            return [
                self._t(
                    "rules.hourly_floor",
                    top=job.budget_max_usd,
                    floor=self.profile.rates.hourly_min_usd,
                )
            ]
        if kind == "fixed" and job.budget_max_usd < self.profile.rates.fixed_min_usd:
            codes.append("fixed_floor")
            return [
                self._t(
                    "rules.fixed_floor",
                    value=job.budget_max_usd,
                    floor=self.profile.rates.fixed_min_usd,
                )
            ]
        if kind is None:
            signals.append(self._t("rules.unknown_type"))
        else:
            signals.append(
                self._t(
                    "rules.budget_signal",
                    low=job.budget_min_usd or 0,
                    high=job.budget_max_usd,
                    kind=kind,
                )
            )
        return []


def stale(job: Job, max_age_hours: int, now: datetime | None = None) -> bool:
    age = job.age_hours(now)
    return age is not None and age > max_age_hours


def suspected_truncation(job: Job, verdict: RulesVerdict) -> bool:
    """True only when missing core skill is the sole reason and text is cut off."""
    if verdict.verdict != "reject" or verdict.codes != ["no_core"]:
        return False
    return is_truncated(job.description)
