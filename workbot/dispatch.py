"""Decide what deserves a push: thresholds, batching, and rate caps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .analyze.rules import stale
from .config import AppSettings
from .models import Job, Score, utcnow
from .notify.base import Alert, Notifier
from .store import Store

ALERT = "alert"
DIGEST = "digest"
SKIP = "skip"
HELD = "held"
DUPLICATE = "duplicate"


@dataclass
class DispatchTally:
    alerts: int = 0
    digests: int = 0
    skipped: int = 0
    duplicates: int = 0
    held: int = 0

    def add(self, action: str) -> None:
        mapping = {
            ALERT: "alerts",
            DIGEST: "digests",
            SKIP: "skipped",
            HELD: "held",
            DUPLICATE: "duplicates",
        }
        attribute = mapping.get(action)
        if attribute:
            setattr(self, attribute, getattr(self, attribute) + 1)


class Dispatcher:
    def __init__(self, notifier: Notifier, store: Store, settings: AppSettings) -> None:
        self.notifier = notifier
        self.store = store
        self.settings = settings

    def handle(self, job: Job, score: Score | None, signals: list[str]) -> str:
        url = job.canonical_url
        if self.store.already_notified(url, ALERT) or self.store.already_notified(url, DIGEST):
            return DUPLICATE

        if stale(job, self.settings.gates.max_job_age_hours):
            self.store.set_status(url, HELD)
            return HELD

        value = score.score if score and score.score is not None else None

        if value is None:
            return self._notify(job, score, signals, ALERT)

        if value >= self.settings.notify.alert_min:
            if self._throttled():
                self.store.set_status(url, HELD)
                return HELD
            return self._notify(job, score, signals, ALERT)

        if value >= self.settings.notify.digest_min:
            self.store.set_status(url, HELD)
            return HELD

        self.store.set_status(url, SKIP)
        return SKIP

    def flush_digest(self, *, force: bool = False) -> int:
        rows = self.store.list_jobs(limit=30, status=HELD)
        if not rows:
            return 0

        now = utcnow()
        delay = timedelta(minutes=self.settings.notify.digest_delay_min)
        ready = []
        for row in rows:
            created = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
            if force or len(rows) >= 3 or now - created >= delay:
                ready.append(row)

        if not ready:
            return 0

        alerts: list[Alert] = []
        for row in ready[:10]:
            job = Job.from_row(row)
            if self.store.already_notified(job.canonical_url, DIGEST):
                continue
            alerts.append(Alert(job=job, score=self.store.get_score(job.canonical_url)))

        if not alerts:
            return 0

        self.notifier.send_digest(alerts)
        for alert in alerts:
            self.store.record_notification(alert.job.canonical_url, "telegram", DIGEST)
            self.store.set_status(alert.job.canonical_url, "digested")
        return len(alerts)

    # -- internals ---------------------------------------------------------

    def _notify(
        self, job: Job, score: Score | None, signals: list[str], kind: str
    ) -> str:
        self.notifier.send_alert(Alert(job=job, score=score, signals=signals))
        self.store.record_notification(job.canonical_url, "telegram", kind)
        self.store.set_status(job.canonical_url, "notified")
        return kind

    def _throttled(self) -> bool:
        now = utcnow()
        last_hour = self.store.count_notifications(
            now - timedelta(hours=1), kind=ALERT
        )
        if last_hour >= self.settings.notify.max_per_hour:
            return True
        burst = self.store.count_notifications(
            now - timedelta(minutes=self.settings.notify.burst_window_min), kind=ALERT
        )
        return burst >= self.settings.notify.burst_count
