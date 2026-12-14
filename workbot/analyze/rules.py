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


TRUNCATION_RE = re.compile(r"(?:…|\.\.\.)\s*more\b", re.IGNORECASE)


def suspected_truncation(job: Job, verdict: RulesVerdict) -> bool:
    """True only when missing core skill is the sole reason and text is cut off."""
    if verdict.verdict != "reject" or verdict.codes != ["no_core"]:
        return False
    return bool(TRUNCATION_RE.search(job.description or ""))
