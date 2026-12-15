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
FAILED = "failed"


@dataclass
class DispatchTally:
    alerts: int = 0
    digests: int = 0
    skipped: int = 0
    duplicates: int = 0
    held: int = 0
    failed: int = 0

    def add(self, action: str) -> None:
        mapping = {
            ALERT: "alerts",
            DIGEST: "digests",
            SKIP: "skipped",
            HELD: "held",
            DUPLICATE: "duplicates",
            FAILED: "failed",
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

        if score is not None and score.hard_requirements_met is False:
            self.store.set_status(url, SKIP)
            return SKIP

        if _below_score_floor(score, self.settings.notify.min_score):
            self.store.set_status(url, SKIP)
            return SKIP

        if stale(job, self.settings.gates.max_job_age_hours):
            self.store.set_status(url, SKIP)
            return SKIP

        if self._throttled():
            self.store.set_status(url, HELD)
            return HELD
        return self._notify(job, score, signals, ALERT)

    def retry_pending(self) -> int:
        """Retry alert rows that were pending or failed transiently."""
        sent = 0
        for row in self.store.pending_alert_notifications():
            job = self.store.get_job(row["url"])
            if job is None:
                continue
            score = self.store.get_score(job.canonical_url)
            if _below_score_floor(score, self.settings.notify.min_score):
                self.store.set_notification_status(row["id"], "skipped")
                self.store.set_status(job.canonical_url, SKIP)
                continue
            try:
                self.notifier.send_alert(Alert(job=job, score=score))
            except Exception as exc:
                transient = _is_transient(exc)
                self.store.set_notification_status(
                    row["id"], "failed" if transient else "failed_permanent"
                )
                self.store.set_status(
                    job.canonical_url, "pending" if transient else "failed"
                )
                continue
            self.store.set_notification_status(row["id"], "sent")
            self.store.set_status(job.canonical_url, "notified")
            sent += 1
        return sent

    def flush_digest(self, *, force: bool = False) -> int:
        rows = self.store.list_jobs(limit=30, status=HELD)
        if not rows:
            return 0

        now = utcnow()
        delay = timedelta(minutes=self.settings.notify.digest_delay_min)
        ready = []
        for row in rows:
            if _below_score_floor(
                self.store.get_score(row["url"]),
                self.settings.notify.min_score,
            ):
                self.store.set_status(row["url"], SKIP)
                continue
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
        url = job.canonical_url
        notification_id = self.store.record_notification(
            url, "telegram", kind, status="pending"
        )
        self.store.set_status(url, "pending")
        try:
            self.notifier.send_alert(Alert(job=job, score=score, signals=signals))
        except Exception as exc:
            transient = _is_transient(exc)
            self.store.set_notification_status(
                notification_id, "failed" if transient else "failed_permanent"
            )
            self.store.set_status(url, "pending" if transient else "failed")
            return FAILED
        self.store.set_notification_status(notification_id, "sent")
        self.store.set_status(url, "notified")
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


def _below_score_floor(score: Score | None, minimum: int) -> bool:
    if score is None:
        return False
    if score.verdict == "skip":
        return True
    return score.score is not None and score.score < minimum


def _is_transient(exc: Exception) -> bool:
    status = getattr(exc, "status", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    return True
