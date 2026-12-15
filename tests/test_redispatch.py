import unittest
from datetime import timedelta

from tests.helpers import cleanup_data_dir, make_data_dir, make_job, make_profile, make_settings
from workbot.models import Score, utcnow
from workbot.redispatch import redispatch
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


class RedispatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.settings = make_settings(self.data_dir)
        self.profile = make_profile()
        self.notifier = FakeNotifier()

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _add(self, status: str, score: int = 71, **overrides):
        job = make_job(**overrides)
        self.store.save_job(job)
        self.store.save_score(job.canonical_url, Score(score, "apply"))
        self.store.set_status(job.canonical_url, status)
        return job

    def test_held_job_is_alerted(self) -> None:
        job = self._add("held")

        report = redispatch(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.processed, 1)
        self.assertEqual(report.alerts, 1)
        self.assertEqual(len(self.notifier.alerts), 1)
        self.assertEqual(self.store.list_jobs(status="notified")[0]["url"], job.canonical_url)

    def test_skipped_job_at_floor_is_alerted(self) -> None:
        self._add("skipped", score=55)

        report = redispatch(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.alerts, 1)
        self.assertEqual(len(self.notifier.alerts), 1)

    def test_skipped_below_floor_stays_skipped(self) -> None:
        self._add("skipped", score=35)

        report = redispatch(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.alerts, 0)
        self.assertEqual(report.skipped, 1)
        self.assertEqual(self.notifier.alerts, [])

    def test_url_selects_only_one_job(self) -> None:
        first = self._add("held")
        second = self._add("held")

        report = redispatch(
            self.store,
            self.profile,
            self.settings,
            self.notifier,
            url=first.canonical_url,
        )

        self.assertEqual(report.processed, 1)
        self.assertEqual(self.store.list_jobs(status="notified")[0]["url"], first.canonical_url)
        self.assertEqual(self.store.list_jobs(status="held")[0]["url"], second.canonical_url)

    def test_rejected_job_is_not_selected(self) -> None:
        self._add("rejected")

        report = redispatch(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.processed, 0)
        self.assertEqual(self.notifier.alerts, [])

    def test_stale_held_job_is_skipped(self) -> None:
        self._add("held", posted_at=utcnow() - timedelta(days=2))

        report = redispatch(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.processed, 1)
        self.assertEqual(report.skipped, 1)
        self.assertEqual(self.notifier.alerts, [])


if __name__ == "__main__":
    unittest.main()
