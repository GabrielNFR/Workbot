import unittest
from datetime import timedelta

from tests.helpers import FIXTURE_EMAIL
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
