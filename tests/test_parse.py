import unittest
from datetime import datetime, timedelta, timezone

from tests.helpers import FIXTURE_EMAIL
from workbot.analyze.rules import stale
from workbot.parse.extract import extract_posted_at
from workbot.parse.upwork_email import parse_email


class ParseFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.parsed = parse_email(FIXTURE_EMAIL.read_bytes())

    def test_finds_two_jobs(self) -> None:
        self.assertEqual(len(self.parsed.jobs), 2)
        self.assertEqual(self.parsed.notes, [])

    def test_first_job_fields(self) -> None:
        job = self.parsed.jobs[0]
        self.assertEqual(job.title, "Senior Python API Developer")
        self.assertEqual(job.canonical_url, "https://www.upwork.com/jobs/~01aaaaaaaaaaaaaaaa")
        self.assertEqual(job.job_type, "hourly")
        self.assertEqual((job.budget_min_usd, job.budget_max_usd), (40.0, 60.0))
        self.assertTrue(job.client.payment_verified)
        self.assertEqual(job.client.rating, 4.9)
        self.assertEqual(job.client.total_spent_usd, 12000.0)
        self.assertEqual(job.proposals_raw, "5 to 10")
        self.assertEqual(job.experience, "Expert")

    def test_posted_time_uses_email_date(self) -> None:
        job = self.parsed.jobs[0]
        assert self.parsed.received_at is not None
        self.assertIsNotNone(job.posted_at)
        assert job.posted_at is not None
        self.assertEqual(job.posted_at, self.parsed.received_at - timedelta(hours=2))
        self.assertEqual(job.posted_source, "relative_estimate")

    def test_processing_time_does_not_replace_received_at(self) -> None:
        received = self.parsed.received_at
        assert received is not None
        received_late = received + timedelta(days=2)
        job = parse_email(FIXTURE_EMAIL.read_bytes(), now=received_late).jobs[0]
        self.assertEqual(job.age_hours(received_late), 50.0)
        self.assertTrue(stale(job, 12, now=received_late))

    def test_date_only_rolls_back_at_year_boundary(self) -> None:
        received = datetime(2027, 1, 1, 9, tzinfo=timezone(timedelta(hours=-5)))
        posted, source = extract_posted_at("Posted Thu, Dec 31", now=received)
        self.assertIsNotNone(posted)
        assert posted is not None
        self.assertEqual(posted.date().isoformat(), "2026-12-31")
        self.assertEqual(posted.tzinfo, received.tzinfo)
        self.assertEqual(source, "absolute_date_estimate")

    def test_just_posted_banner_uses_received_time(self) -> None:
        received = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        self.assertEqual(
            extract_posted_at("This job was just posted", now=received),
            (received, "relative_estimate"),
        )

    def test_unknown_posting_time_uses_the_email_date(self) -> None:
        raw = FIXTURE_EMAIL.read_bytes().replace(b"Posted 2 hours ago", b"Date unknown")
        parsed = parse_email(raw)
        self.assertIsNotNone(parsed.received_at)
        self.assertEqual(parsed.jobs[0].posted_at, parsed.received_at)
        self.assertEqual(parsed.jobs[0].posted_source, "email_date")

    def test_absolute_date_is_stale_two_days_later(self) -> None:
        raw = (
            FIXTURE_EMAIL.read_bytes()
            .replace(
                b"Tue, 08 Dec 2026 22:00:00 +0000",
                b"Sun, 13 Dec 2026 22:00:00 +0000",
            )
            .replace(b"Posted 2 hours ago", b"Posted Sat, Dec 12")
        )
        checked = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        job = parse_email(raw, now=checked).jobs[0]
        assert job.posted_at is not None
        self.assertEqual(job.posted_at.date().isoformat(), "2026-12-12")
        self.assertEqual(job.posted_source, "absolute_date_estimate")
        self.assertTrue(stale(job, 12, now=checked))

    def test_second_job_is_fixed_and_unverified(self) -> None:
        job = self.parsed.jobs[1]
        self.assertEqual(job.job_type, "fixed")
        self.assertEqual(job.budget_max_usd, 80.0)
        self.assertFalse(job.client.payment_verified)
        self.assertEqual(job.proposals_raw, "20 to 30")

    def test_duplicate_anchors_do_not_duplicate_jobs(self) -> None:
        urls = [job.canonical_url for job in self.parsed.jobs]
        self.assertEqual(len(urls), len(set(urls)))


if __name__ == "__main__":
    unittest.main()
