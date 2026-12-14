"""Re-send existing held/skipped jobs under the current dispatch policy.

This does not reparse or rescore: it reloads stored jobs, applies the gate
again, and hands the survivors to the dispatcher with their current score.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .analyze.rules import Gatekeeper
from .config import AppSettings
from .dispatch import DispatchTally, Dispatcher
from .models import Job, canonicalize
from .notify.base import Notifier
from .profile import Profile
from .store import Store


@dataclass
class RedispatchReport:
    processed: int = 0
    alerts: int = 0
    held: int = 0
    skipped: int = 0
    rejected: int = 0
    duplicates: int = 0
    failed: int = 0
    digests: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "processed": self.processed,
            "alerts": self.alerts,
            "held": self.held,
            "skipped": self.skipped,
            "rejected": self.rejected,
            "duplicates": self.duplicates,
            "failed": self.failed,
            "digests": self.digests,
        }


def redispatch(
    store: Store,
    profile: Profile,
    settings: AppSettings,
    notifier: Notifier,
    *,
    latest: int | None = None,
    url: str | None = None,
) -> RedispatchReport:
    target = canonicalize(url) if url else None
    rows = store.redispatch_jobs(latest=latest, url=target)
    gate = Gatekeeper(profile, settings.gates, settings.language)
    dispatcher = Dispatcher(notifier, store, settings)
    tally = DispatchTally()
    report = RedispatchReport()

    for row in rows:
        job = Job.from_row(row)
        verdict = gate.evaluate(job)
        store.save_rules(job.canonical_url, verdict)
        report.processed += 1
        if verdict.rejected:
            store.set_status(job.canonical_url, "rejected")
            report.rejected += 1
            continue
        score = store.get_score(job.canonical_url)
        action = dispatcher.handle(job, score, verdict.signals)
        tally.add(action)

    report.alerts = tally.alerts
    report.held = tally.held
    report.skipped = tally.skipped
    report.duplicates = tally.duplicates
    report.failed = tally.failed
    report.digests = dispatcher.flush_digest()
    return report
