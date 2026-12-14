import unittest

from tests.helpers import cleanup_data_dir, make_data_dir, make_job, make_profile, make_settings
from workbot.review import review_rejected
from workbot.store import Store


class FakeNotifier:
    def __init__(self) -> None:
        self.texts = []
        self.alerts = []

    def send_alert(self, alert) -> None:
        self.alerts.append(alert)

    def send_digest(self, alerts) -> None:
        pass

    def send_text(self, text: str) -> None:
        self.texts.append(text)


class ReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.settings = make_settings(self.data_dir)
        self.profile = make_profile()
        self.notifier = FakeNotifier()

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _rejected(self, description: str, **overrides):
        job = make_job(
            title="Full-Stack Developer Needed to Build a Simple U…",
            description=description,
            **overrides,
        )
        self.store.save_job(job)
        self.store.set_status(job.canonical_url, "rejected")
        return job

    def test_truncated_no_core_rejection_moves_to_review(self) -> None:
        job = self._rejected(
            "We need a developer for a web app. The task involves creating a … more"
        )

        report = review_rejected(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.processed, 1)
        self.assertEqual(report.moved, 1)
        self.assertEqual(self.store.list_jobs(status="review")[0]["url"], job.canonical_url)
        self.assertEqual(len(self.notifier.texts), 1)
        self.assertIn(job.canonical_url, self.notifier.texts[0])

    def test_nontruncated_no_core_stays_rejected(self) -> None:
        job = self._rejected("We need a developer for a web app. No stack listed.")

        report = review_rejected(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.moved, 0)
        self.assertEqual(self.store.list_jobs(status="rejected")[0]["url"], job.canonical_url)
        self.assertEqual(self.notifier.texts, [])

    def test_truncated_with_other_rejection_stays_rejected(self) -> None:
        job = self._rejected(
            "We need a developer for a web app. The task involves creating a … more",
            job_type="fixed",
            budget_min_usd=50.0,
            budget_max_usd=50.0,
            budget_raw="$50",
        )

        report = review_rejected(
            self.store, self.profile, self.settings, self.notifier, latest=1
        )

        self.assertEqual(report.moved, 0)
        self.assertEqual(self.store.list_jobs(status="rejected")[0]["url"], job.canonical_url)

    def test_url_selects_only_one_job(self) -> None:
        first = self._rejected(
            "We need a developer for a web app. The task involves creating a … more"
        )
        self._rejected("We need a developer for a web app. The task involves creating a … more")

        report = review_rejected(
            self.store,
            self.profile,
            self.settings,
            self.notifier,
            url=first.canonical_url,
        )

        self.assertEqual(report.processed, 1)
        self.assertEqual(report.moved, 1)
        self.assertEqual(self.store.list_jobs(status="review")[0]["url"], first.canonical_url)


if __name__ == "__main__":
    unittest.main()
