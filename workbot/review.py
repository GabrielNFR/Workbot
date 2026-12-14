"""Move already-stored rejections to review when truncation is suspected.

`reparse` only recalculates stored data; this command applies the review rule
to jobs that were rejected before the rule existed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .analyze.rules import Gatekeeper, suspected_truncation
from .config import AppSettings
from .i18n import t
from .models import Job, canonicalize
from .notify.base import Notifier
from .profile import Profile
from .store import Store


@dataclass
class ReviewReport:
    processed: int = 0
    moved: int = 0

    def as_dict(self) -> dict[str, int]:
        return {"processed": self.processed, "moved": self.moved}


def review_rejected(
    store: Store,
    profile: Profile,
    settings: AppSettings,
    notifier: Notifier,
    *,
    latest: int | None = None,
    url: str | None = None,
) -> ReviewReport:
    target = canonicalize(url) if url else None
    rows = store.rejected_jobs(latest=latest, url=target)
    gate = Gatekeeper(profile, settings.gates, settings.language)
    report = ReviewReport()

    for row in rows:
        job = Job.from_row(row)
        verdict = gate.evaluate(job)
        store.save_rules(job.canonical_url, verdict)
        report.processed += 1
        if not suspected_truncation(job, verdict):
            continue

        store.set_status(job.canonical_url, "review")
        notifier.send_text(
            t(
                "review.truncated",
                language=settings.language,
                title=job.title,
                url=job.canonical_url,
                reason="; ".join(verdict.reasons),
            )
        )
        store.record_notification(job.canonical_url, "telegram", "review")
        report.moved += 1

    return report
