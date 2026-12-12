import unittest
from datetime import datetime, timezone

from tests.helpers import PROJECT_ROOT, cleanup_data_dir, make_data_dir
from workbot.parse.upwork_email import PARSE_VERSION, parse_email
from workbot.reparse import reparse
from workbot.store import Store

FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "emails"


class ReparseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.raw = (FIXTURES / "real_hipaa.eml").read_bytes()
        self.job_url = parse_email(self.raw).jobs[0].canonical_url

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _save_email(self, message_id: str = "<reparse@x>", received: str = "2026-12-12") -> None:
        self.store.save_email(message_id, "1", received, self.raw, 1)

    def test_inserts_jobs_from_stored_mail(self) -> None:
        self._save_email()
        report = reparse(self.store)

        self.assertEqual(report.emails, 1)
        self.assertEqual(report.inserted, 1)
        self.assertEqual(report.updated, 0)
        self.assertEqual(report.failed, 0)

        job = self.store.get_job(self.job_url)
        assert job is not None
        self.assertIn("HIPAA", job.title)
        self.assertEqual(job.parse_version, PARSE_VERSION)
        self.assertEqual(job.client.rating, 5.0)

        stored = list(self.store.iter_emails())
        self.assertEqual(stored[0][2], PARSE_VERSION)

    def test_preserves_status_and_notifications(self) -> None:
        self._save_email()
        reparse(self.store)
        self.store.set_status(self.job_url, "notified")
        self.store.record_notification(self.job_url, "telegram", "alert")

        report = reparse(self.store)

        self.assertEqual(report.updated, 1)
        job = self.store.get_job(self.job_url)
        assert job is not None
        self.assertEqual(self.store.list_jobs(status="notified")[0]["url"], self.job_url)
        self.assertEqual(
            self.store.count_notifications(
                since=datetime(2000, 1, 1, tzinfo=timezone.utc), kind="alert"
            ),
            1,
        )

    def test_limit_stops_after_n_emails(self) -> None:
        self._save_email("<one@x>", "2026-12-12")
        self._save_email("<two@x>", "2026-12-13")

        report = reparse(self.store, limit=1)

        self.assertEqual(report.emails, 1)

    def test_non_job_email_does_not_fail(self) -> None:
        self.store.save_email("<marketing@x>", "2", "2026-12-12", b"Subject: hi\r\n\r\nbody", 1)

        report = reparse(self.store)

        self.assertEqual(report.emails, 1)
        self.assertEqual(report.failed, 0)
        self.assertEqual(report.inserted, 0)


if __name__ == "__main__":
    unittest.main()
