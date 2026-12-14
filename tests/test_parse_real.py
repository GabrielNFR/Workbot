import unittest

from tests.helpers import PROJECT_ROOT
from workbot.parse.upwork_email import parse_email

FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "emails"


class RealAlertTests(unittest.TestCase):
    def test_hipaa_alert(self) -> None:
        parsed = parse_email((FIXTURES / "real_hipaa.eml").read_bytes())
        self.assertEqual(len(parsed.jobs), 1)
        job = parsed.jobs[0]

        self.assertIsNotNone(job.posted_at)
        self.assertEqual(job.posted_source, "absolute_date_estimate")
        self.assertIn("HIPAA", job.title)
        self.assertIn("\u2013", job.title)  # en dash survives the parser
        self.assertEqual(job.job_type, "fixed")
        self.assertEqual((job.budget_min_usd, job.budget_max_usd), (100.0, 100.0))
        self.assertTrue(job.client.payment_verified)
        self.assertEqual(job.client.rating, 5.0)
        self.assertEqual(job.client.total_spent_usd, 200.0)
        self.assertTrue(job.description.startswith("Backend Developer Needed"))
        self.assertNotIn("You received this email", job.description)

    def test_ai_review_alert(self) -> None:
        parsed = parse_email((FIXTURES / "real_ai_review.eml").read_bytes())
        self.assertEqual(len(parsed.jobs), 1)
        job = parsed.jobs[0]

        self.assertIsNotNone(job.posted_at)
        self.assertEqual(job.posted_source, "absolute_date_estimate")
        self.assertIn("Senior Software Engineer", job.title)
        self.assertEqual(job.job_type, "hourly")
        self.assertEqual((job.budget_min_usd, job.budget_max_usd), (20.0, 40.0))
        self.assertIn("$20.00", job.budget_raw or "")
        self.assertIn("$40.00", job.budget_raw or "")
        self.assertTrue(job.client.payment_verified)
        self.assertEqual(job.client.rating, 4.74)
        self.assertEqual(job.client.total_spent_usd, 20000.0)
        self.assertNotIn("You received this email", job.description)


if __name__ == "__main__":
    unittest.main()
