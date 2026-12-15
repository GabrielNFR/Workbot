import unittest
from datetime import timedelta

from tests.helpers import cleanup_data_dir, make_data_dir, make_job, make_settings
from workbot.config import NotifySettings
from workbot.dispatch import Dispatcher
from workbot.http import HttpError
from workbot.models import Score, utcnow
from workbot.store import Store


class FakeNotifier:
    def __init__(self) -> None:
        self.alerts = []
        self.digests = []
        self.texts = []

    def send_alert(self, alert) -> None:
        self.alerts.append(alert)

    def send_digest(self, alerts) -> None:
        self.digests.append(alerts)

    def send_text(self, text) -> None:
        self.texts.append(text)


class FlakyNotifier(FakeNotifier):
    def __init__(self, status: int = 429, failures: int = 1) -> None:
        super().__init__()
        self.status = status
        self.failures = failures
        self.attempts = 0

    def send_alert(self, alert) -> None:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise HttpError(self.status, "falha")
        super().send_alert(alert)


class DispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.settings = make_settings(self.data_dir, notify=NotifySettings(dry_run=True))
        self.notifier = FakeNotifier()
        self.dispatcher = Dispatcher(self.notifier, self.store, self.settings)

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _persist(self, job) -> None:
        self.store.save_job(job)

    def test_transient_send_failure_is_retried(self) -> None:
        notifier = FlakyNotifier(status=429, failures=1)
        dispatcher = Dispatcher(notifier, self.store, self.settings)
        job = make_job()
        self._persist(job)

        self.assertEqual(dispatcher.handle(job, Score(80, "apply"), []), "failed")
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM notifications WHERE url = ?", (job.canonical_url,)
            ).fetchone()["status"],
            "failed",
        )
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM jobs WHERE url = ?", (job.canonical_url,)
            ).fetchone()["status"],
            "pending",
        )

        self.assertEqual(dispatcher.retry_pending(), 1)
        self.assertEqual(notifier.attempts, 2)
        self.assertEqual(len(notifier.alerts), 1)
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM notifications WHERE url = ?", (job.canonical_url,)
            ).fetchone()["status"],
            "sent",
        )
        self.assertEqual(self.store.list_jobs(status="notified")[0]["url"], job.canonical_url)
        self.assertEqual(dispatcher.retry_pending(), 0)

    def test_permanent_send_failure_is_not_retried(self) -> None:
        notifier = FlakyNotifier(status=400, failures=1)
        dispatcher = Dispatcher(notifier, self.store, self.settings)
        job = make_job()
        self._persist(job)

        self.assertEqual(dispatcher.handle(job, Score(80, "apply"), []), "failed")
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM notifications WHERE url = ?", (job.canonical_url,)
            ).fetchone()["status"],
            "failed_permanent",
        )
        self.assertEqual(
            self.store._conn.execute(
                "SELECT status FROM jobs WHERE url = ?", (job.canonical_url,)
            ).fetchone()["status"],
            "failed",
        )
        self.assertEqual(dispatcher.retry_pending(), 0)
        self.assertEqual(notifier.attempts, 1)

    def test_high_score_alerts(self) -> None:
        job = make_job()
        self._persist(job)
        action = self.dispatcher.handle(job, Score(85, "apply"), ["skills: Python"])
        self.assertEqual(action, "alert")
        self.assertEqual(len(self.notifier.alerts), 1)

    def test_duplicate_is_ignored(self) -> None:
        job = make_job()
        self._persist(job)
        self.dispatcher.handle(job, Score(85, "apply"), [])
        self.assertEqual(self.dispatcher.handle(job, Score(85, "apply"), []), "duplicate")

    def test_missing_hard_requirement_is_skipped(self) -> None:
        job = make_job()
        self._persist(job)
        score = Score(20, "skip", model="fake", hard_requirements_met=False)
        self.assertEqual(self.dispatcher.handle(job, score, []), "skip")
        self.assertEqual(self.notifier.alerts, [])

    def test_at_min_score_alerts(self) -> None:
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(55, "maybe"), []), "alert")

    def test_below_min_score_is_skipped(self) -> None:
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(50, "skip"), []), "skip")
        self.assertEqual(self.notifier.alerts, [])

    def test_skip_verdict_is_skipped_even_with_high_score(self) -> None:
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(80, "skip"), []), "skip")
        self.assertEqual(self.notifier.alerts, [])

    def test_mid_score_alerts_immediately(self) -> None:
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(60, "maybe"), []), "alert")
        self.assertEqual(len(self.notifier.alerts), 1)
        self.assertEqual(self.notifier.digests, [])

    def test_throttled_job_goes_to_digest(self) -> None:
        for index in range(6):
            self.store.record_notification(
                f"https://www.upwork.com/jobs/~digest{index:010d}",
                "telegram",
                "alert",
            )
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(60, "maybe"), []), "held")
        self.assertEqual(self.dispatcher.flush_digest(force=True), 1)
        self.assertEqual(len(self.notifier.digests), 1)

    def test_stale_job_is_skipped(self) -> None:
        job = make_job(posted_at=utcnow() - timedelta(days=2))
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(90, "apply"), []), "skip")

    def test_rate_cap_holds_alert(self) -> None:
        for index in range(6):
            self.store.record_notification(
                f"https://www.upwork.com/jobs/~cap{index:013d}", "telegram", "alert"
            )
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, Score(90, "apply"), []), "held")

    def test_unscored_job_is_held_when_rate_capped(self) -> None:
        for index in range(6):
            self.store.record_notification(
                f"https://www.upwork.com/jobs/~old{index:012d}",
                "telegram",
                "alert",
            )
        job = make_job()
        self._persist(job)

        self.assertEqual(self.dispatcher.handle(job, None, []), "held")
        self.assertEqual(len(self.notifier.alerts), 0)

    def test_rules_only_alert_when_no_score(self) -> None:
        job = make_job()
        self._persist(job)
        self.assertEqual(self.dispatcher.handle(job, None, ["budget desconhecido"]), "alert")
        self.assertEqual(len(self.notifier.alerts), 1)


if __name__ == "__main__":
    unittest.main()
