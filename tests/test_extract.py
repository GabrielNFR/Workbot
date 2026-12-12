import unittest
from datetime import datetime, timedelta, timezone

from workbot.parse.extract import (
    choose_title,
    extract_budget,
    extract_client,
    extract_posted_at,
    extract_proposals,
)


class BudgetTests(unittest.TestCase):
    def test_hourly_range_with_label(self) -> None:
        low, high, kind, raw = extract_budget("Budget: $40.00-$60.00/hr\nExpert")
        self.assertEqual((low, high, kind), (40.0, 60.0, "hourly"))
        self.assertIn("40", raw or "")

    def test_fixed_single_value(self) -> None:
        low, high, kind, _ = extract_budget("Fixed-price: $500")
        self.assertEqual((low, high, kind), (500.0, 500.0, "fixed"))

    def test_hourly_without_slash(self) -> None:
        low, high, kind, _ = extract_budget("Hourly Range: $25.00 - $50.00\nProposals: 5")
        self.assertEqual((low, high, kind), (25.0, 50.0, "hourly"))

    def test_missing_budget(self) -> None:
        low, high, kind, raw = extract_budget("We need a developer soon")
        self.assertEqual((low, high, kind, raw), (None, None, None, None))

    def test_thousands_suffix(self) -> None:
        low, _, kind, _ = extract_budget("Fixed-price: $5k")
        self.assertEqual((low, kind), (5000.0, "fixed"))


class ClientTests(unittest.TestCase):
    def test_verified_rating_and_spend(self) -> None:
        client = extract_client("Payment verified · 4.9★ · $12k spent")
        self.assertTrue(client.payment_verified)
        self.assertEqual(client.rating, 4.9)
        self.assertEqual(client.total_spent_usd, 12000.0)

    def test_unverified(self) -> None:
        client = extract_client("Payment unverified · 20 to 30 proposals")
        self.assertFalse(client.payment_verified)

    def test_rating_after_payment_line(self) -> None:
        client = extract_client("Payment verified • 5.0 • $200 spent • Austria")
        self.assertEqual(client.rating, 5.0)

    def test_budget_split_across_lines(self) -> None:
        low, high, kind, raw = extract_budget(
            "Fixed-price\n•\n$100.00\nWe are looking for an experienced backend developer"
        )
        self.assertEqual((low, high, kind), (100.0, 100.0, "fixed"))
        self.assertEqual(raw, "$100.00")

    def test_rating_with_two_decimals(self) -> None:
        client = extract_client("Payment verified • 4.74 • $20K spent • United States")
        self.assertEqual(client.rating, 4.74)

    def test_unknown(self) -> None:
        client = extract_client("no signals here")
        self.assertIsNone(client.payment_verified)


class ProposalsTests(unittest.TestCase):
    def test_labeled_range(self) -> None:
        self.assertEqual(extract_proposals("Proposals: 5 to 10"), "5 to 10")

    def test_trailing_range(self) -> None:
        self.assertEqual(extract_proposals("Payment unverified · 20 to 30 proposals"), "20 to 30")

    def test_plus(self) -> None:
        self.assertEqual(extract_proposals("Proposals: 50+"), "50+")

    def test_missing(self) -> None:
        self.assertIsNone(extract_proposals("nothing"))


class PostedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 8, 22, 0, tzinfo=timezone.utc)

    def test_hours_ago(self) -> None:
        posted, source = extract_posted_at("Posted 2 hours ago", now=self.now)
        self.assertEqual(posted, self.now - timedelta(hours=2))
        self.assertEqual(source, "relative_estimate")

    def test_yesterday(self) -> None:
        posted, _ = extract_posted_at("Posted yesterday", now=self.now)
        self.assertEqual(posted, self.now - timedelta(days=1))

    def test_unknown(self) -> None:
        posted, source = extract_posted_at("nova vaga", now=self.now)
        self.assertIsNone(posted)
        self.assertEqual(source, "unknown")


class TitleTests(unittest.TestCase):
    def test_skips_noise_lines(self) -> None:
        lines = ["Posted 2 hours ago", "Senior Python API Developer", "Budget: $40/hr"]
        self.assertEqual(choose_title(lines), "Senior Python API Developer")


if __name__ == "__main__":
    unittest.main()
