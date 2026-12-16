import unittest
from datetime import datetime, timezone

from tests.helpers import (
    FIXTURE_EMAIL,
    PROJECT_ROOT,
    cleanup_data_dir,
    make_data_dir,
    make_profile,
    make_settings,
)
from workbot.analyze.llm import LlmOutcome
from workbot.models import Score
from workbot.parse.upwork_email import PARSE_VERSION, parse_email
from workbot.reparse import reparse
from workbot.store import Store

FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "emails"


class FakeLlm:
    def __init__(self, value: int = 90, error: str | None = None) -> None:
        self.value = value
        self.error = error

    def score(self, jobs, profile):
        if self.error:
            return LlmOutcome(error=self.error)
        return LlmOutcome(
            scores={job.canonical_url: Score(self.value, "apply") for job in jobs},
            provider="fake",
        )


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

    def test_latest_processes_newest_mail_only(self) -> None:
        newer_raw = (FIXTURES / "real_ai_review.eml").read_bytes()
        self.store.save_email("<old@x>", "1", "2026-12-12", self.raw, 1)
        self.store.save_email("<new@x>", "2", "2026-12-13", newer_raw, 1)

        report = reparse(self.store, latest=1)

        self.assertEqual(report.emails, 1)
        self.assertIsNotNone(
            self.store.get_job(parse_email(newer_raw).jobs[0].canonical_url)
        )
        self.assertIsNone(self.store.get_job(self.job_url))

    def test_oldest_stops_after_n_emails(self) -> None:
        self._save_email("<one@x>", "2026-12-12")
        self._save_email("<two@x>", "2026-12-13")

        report = reparse(self.store, oldest=1)

        self.assertEqual(report.emails, 1)

    def test_non_job_email_does_not_fail(self) -> None:
        self.store.save_email("<marketing@x>", "2", "2026-12-12", b"Subject: hi\r\n\r\nbody", 1)

        report = reparse(self.store)

        self.assertEqual(report.emails, 1)
        self.assertEqual(report.failed, 0)
        self.assertEqual(report.inserted, 0)

    def test_rescore_updates_scores(self) -> None:
        raw = (FIXTURES / "real_ai_review.eml").read_bytes()
        self.store.save_email("<ai@x>", "1", "2026-12-12", raw, 1)
        url = parse_email(raw).jobs[0].canonical_url

        report = reparse(
            self.store,
            rescore=True,
            profile=make_profile(),
            settings=make_settings(self.data_dir),
            llm=FakeLlm(91),
        )

        self.assertEqual(report.rescored, 1)
        self.assertEqual(report.rejected, 0)
        score = self.store.get_score(url)
        assert score is not None
        self.assertEqual(score.score, 91)
        self.assertEqual(
            self.store.count_notifications(
                since=datetime(2000, 1, 1, tzinfo=timezone.utc), kind="alert"
            ),
            0,
        )

    def test_rescore_removes_score_when_rules_reject(self) -> None:
        raw = FIXTURE_EMAIL.read_bytes()
        self.store.save_email("<sample@x>", "3", "2026-12-12", raw, 1)
        reparse(self.store)
        rejected_url = parse_email(raw).jobs[1].canonical_url
        self.store.save_score(rejected_url, Score(70, "maybe"))

        report = reparse(
            self.store,
            rescore=True,
            profile=make_profile(),
            settings=make_settings(self.data_dir),
            llm=FakeLlm(80),
        )

        self.assertEqual(report.rejected, 1)
        self.assertIsNone(self.store.get_score(rejected_url))

    def test_rescore_requires_profile_and_settings(self) -> None:
        with self.assertRaises(ValueError):
            reparse(self.store, rescore=True)


if __name__ == "__main__":
    unittest.main()
