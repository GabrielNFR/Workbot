"""Pipeline: dedupe, gate, score, dispatch."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .analyze.llm import LlmClient
from .analyze.rules import Gatekeeper, suspected_truncation
from .config import AppSettings
from .dispatch import DispatchTally
from .i18n import t
from .models import Job, utcnow
from .notify.base import Notifier
from .profile import Profile
from .store import Store
from .dispatch import Dispatcher

LOGGER = logging.getLogger(__name__)
LLM_FAILURES_KEY = "llm_consecutive_failures"


@dataclass
class RunReport:
    fetched: int = 0
    new: int = 0
    rejected: int = 0
    review: int = 0
    alerts: int = 0
    digests: int = 0
    held: int = 0
    skipped: int = 0
    duplicates: int = 0
    failed: int = 0
    retried: int = 0
    bootstrap: bool = False
    llm_provider: str | None = None
    llm_error: str | None = None
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "fetched": self.fetched,
            "new": self.new,
            "rejected": self.rejected,
            "review": self.review,
            "alerts": self.alerts,
            "digests": self.digests,
            "held": self.held,
            "skipped": self.skipped,
            "duplicates": self.duplicates,
            "failed": self.failed,
            "retried": self.retried,
            "bootstrap": self.bootstrap,
            "llm_provider": self.llm_provider,
            "llm_error": self.llm_error,
        }


class Pipeline:
    def __init__(
        self,
        settings: AppSettings,
        profile: Profile,
        store: Store,
        notifier: Notifier,
        llm: LlmClient | None = None,
    ) -> None:
        self.settings = settings
        self.profile = profile
        self.store = store
        self.notifier = notifier
        self.dispatcher = Dispatcher(notifier, store, settings)
        self.gatekeeper = Gatekeeper(profile, settings.gates, settings.language)
        self.llm = llm or LlmClient(settings.llm, language=settings.language)

    def run_once(self, source: Any) -> RunReport:
        jobs = source.fetch()
        bootstrap = self.store.kv_get("bootstrapped") is None
        retried = 0 if bootstrap else self.dispatcher.retry_pending()
        report = self.process(jobs, bootstrap=bootstrap)
        report.retried = retried
        if bootstrap:
            self.store.kv_set("bootstrapped", "1")
        return report

    def process(self, jobs: list[Job], *, bootstrap: bool = False, now: Any = None) -> RunReport:
        now = now or utcnow()
        report = RunReport(fetched=len(jobs), bootstrap=bootstrap)

        fresh: list[Job] = []
        for job in jobs:
            if self.store.save_job(job):
                fresh.append(job)
        report.new = len(fresh)

        if not fresh:
            self._touch(now)
            return report

        if bootstrap:
            for job in fresh:
                self.store.set_status(job.canonical_url, "seen")
            self.store.kv_set("bootstrapped", "1")
            self._touch(now)
            LOGGER.info("bootstrap: %d job(s) marked as seen", len(fresh))
            return report

        pending = []
        for job in fresh:
            verdict = self.gatekeeper.evaluate(job)
            self.store.save_rules(job.canonical_url, verdict)
            if verdict.rejected:
                if suspected_truncation(job, verdict):
                    self.store.set_status(job.canonical_url, "review")
                    self.notifier.send_text(
                        t(
                            "review.truncated",
                            language=self.settings.language,
                            title=job.title,
                            url=job.canonical_url,
                            reason="; ".join(verdict.reasons),
                        )
                    )
                    self.store.record_notification(job.canonical_url, "telegram", "review")
                    report.review += 1
                    LOGGER.info(
                        "review: %s (%s)", job.title[:60], "; ".join(verdict.reasons)
                    )
                else:
                    self.store.set_status(job.canonical_url, "rejected")
                    report.rejected += 1
                    LOGGER.info(
                        "rejected: %s (%s)", job.title[:60], "; ".join(verdict.reasons)
                    )
                continue
            pending.append((job, verdict))

        scores = {}
        for chunk in self._chunks([job for job, _ in pending]):
            outcome = self.llm.score(chunk, self.profile)
            if outcome.error:
                report.llm_error = outcome.error
                self._bump_llm_failures()
                LOGGER.warning("LLM unavailable: %s", outcome.error)
            else:
                self.store.kv_set(LLM_FAILURES_KEY, "0")
                report.llm_provider = outcome.provider
                LOGGER.info("LLM: %d score(s) via %s", len(outcome.scores), outcome.provider)
            scores.update(outcome.scores)

        tally = DispatchTally()
        for job, verdict in pending:
            score = scores.get(job.canonical_url)
            if score is not None:
                self.store.save_score(job.canonical_url, score)
            action = self.dispatcher.handle(job, score, verdict.signals)
            tally.add(action)

        report.alerts = tally.alerts
        report.skipped = tally.skipped
        report.duplicates = tally.duplicates
        report.held = tally.held
        report.failed = tally.failed
        report.digests = self.dispatcher.flush_digest()
        self._touch(now)
        return report

    # -- internals ---------------------------------------------------------

    def _chunks(self, jobs: list[Job]) -> list[list[Job]]:
        size = max(1, self.settings.llm.max_jobs_per_call)
        return [jobs[index : index + size] for index in range(0, len(jobs), size)]

    def _bump_llm_failures(self) -> None:
        current = int(self.store.kv_get(LLM_FAILURES_KEY) or 0)
        self.store.kv_set(LLM_FAILURES_KEY, str(current + 1))

    def _touch(self, now: Any) -> None:
        self.store.kv_set("last_poll_at", now.isoformat(timespec="seconds"))
