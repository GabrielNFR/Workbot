"""Deterministic gates applied before any model call.

Cheap rules keep token spend and latency down: only jobs that survive here are
worth an LLM call. Every rejection records a human-readable reason.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from ..config import GatesSettings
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
    def __init__(self, profile: Profile, gates: GatesSettings) -> None:
        self.profile = profile
        self.gates = gates

    def evaluate(self, job: Job) -> RulesVerdict:
        reasons: list[str] = []
        signals: list[str] = []
        text = normalize(job.index_text())

        core_hits = [skill for skill in self.profile.core_skills if contains(text, skill)]
        avoid_hits = [skill for skill in self.profile.avoid_skills if contains(text, skill)]
        dealbreakers = [
            phrase for phrase in self.profile.dealbreakers if contains(text, phrase)
        ]

        if dealbreakers:
            reasons.append("dealbreaker: " + "; ".join(dealbreakers))
        if not core_hits:
            reasons.append("nenhuma skill core citada")
        if avoid_hits and not core_hits:
            reasons.append("somente stack evitada: " + ", ".join(avoid_hits))
        elif avoid_hits:
            signals.append("menciona stack evitada: " + ", ".join(avoid_hits))
        if core_hits:
            signals.append("skills: " + ", ".join(core_hits))

        reasons.extend(self._budget_reasons(job, signals))

        if self.gates.require_payment_verified:
            if job.client.payment_verified is False:
                reasons.append("cliente sem pagamento verificado")
            elif job.client.payment_verified is None:
                signals.append("pagamento do cliente desconhecido")

        proposals = proposals_lower_bound(job.proposals_raw)
        if proposals is not None and proposals > self.gates.max_proposals:
            reasons.append(f"propostas >= {proposals} (teto {self.gates.max_proposals})")

        verdict = "reject" if reasons else "pass"
        return RulesVerdict(verdict=verdict, reasons=reasons, signals=signals)

    def _budget_reasons(self, job: Job, signals: list[str]) -> list[str]:
        kind = job.job_type
        if kind is None and job.budget_raw:
            lowered = job.budget_raw.lower()
            if "/hr" in lowered or "hourly" in lowered:
                kind = "hourly"
            elif "fixed" in lowered:
                kind = "fixed"

        if job.budget_max_usd is None:
            if self.gates.unknown_budget == "reject":
                return ["budget desconhecido"]
            signals.append("budget desconhecido")
            return []

        if kind == "hourly" and job.budget_max_usd < self.profile.rates.hourly_min_usd:
            return [
                f"teto hourly US$ {job.budget_max_usd:.0f} abaixo do piso "
                f"US$ {self.profile.rates.hourly_min_usd:.0f}/h"
            ]
        if kind == "fixed" and job.budget_max_usd < self.profile.rates.fixed_min_usd:
            return [
                f"fixo US$ {job.budget_max_usd:.0f} abaixo do piso "
                f"US$ {self.profile.rates.fixed_min_usd:.0f}"
            ]
        if kind is None:
            signals.append("tipo de contrato desconhecido")
        else:
            signals.append(
                f"budget US$ {job.budget_min_usd or 0:.0f}-{job.budget_max_usd:.0f} ({kind})"
            )
        return []


def stale(job: Job, max_age_hours: int, now: datetime | None = None) -> bool:
    age = job.age_hours(now)
    return age is not None and age > max_age_hours
