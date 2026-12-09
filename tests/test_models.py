import unittest
from datetime import timedelta

from workbot.models import Job, canonicalize, extract_job_id, utcnow


class CanonicalizeTests(unittest.TestCase):
    def test_strips_tracking_and_keeps_job_id(self) -> None:
        url = "https://www.upwork.com/jobs/~0123456789abcdef?utm_source=email&ref=alert"
        self.assertEqual(
            canonicalize(url), "https://www.upwork.com/jobs/~0123456789abcdef"
        )

    def test_extracts_job_uid_from_query(self) -> None:
        url = "https://www.upwork.com/ab/proposals/job?jobUid=022075807186994196858"
        self.assertEqual(extract_job_id(url), "022075807186994196858")

    def test_keeps_unknown_url_without_tracking(self) -> None:
        url = "https://example.com/jobs/123?utm_source=x&page=2"
        self.assertEqual(canonicalize(url), "https://example.com/jobs/123?page=2")

    def test_empty_url(self) -> None:
        self.assertEqual(canonicalize(""), "")


class JobTests(unittest.TestCase):
    def test_job_sets_canonical_url_and_ext_id(self) -> None:
        job = Job(
            source="test",
            url="https://www.upwork.com/jobs/~01aaaaaaaaaaaaaaaa?utm_source=x",
            title="Titulo",
        )
        self.assertEqual(job.canonical_url, "https://www.upwork.com/jobs/~01aaaaaaaaaaaaaaaa")
        self.assertEqual(job.ext_id, "01aaaaaaaaaaaaaaaa")

    def test_age_hours(self) -> None:
        posted = utcnow() - timedelta(hours=3)
        job = Job(source="test", url="https://www.upwork.com/jobs/~01bbbbbbbbbbbbbbbb", title="T", posted_at=posted)
        self.assertAlmostEqual(job.age_hours() or 0, 3, delta=0.1)

    def test_age_unknown(self) -> None:
        job = Job(source="test", url="https://www.upwork.com/jobs/~01cccccccccccccccc", title="T")
        self.assertIsNone(job.age_hours())


if __name__ == "__main__":
    unittest.main()
