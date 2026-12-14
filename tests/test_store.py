import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from tests.helpers import cleanup_data_dir, make_data_dir, make_job
from workbot.models import RulesVerdict, Score
from workbot.store import Store


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def test_job_dedupe(self) -> None:
        job = make_job()
        self.assertTrue(self.store.save_job(job))
        self.assertFalse(self.store.save_job(job))

    def test_job_roundtrip(self) -> None:
        job = make_job()
        self.store.save_job(job)
        loaded = self.store.get_job(job.canonical_url)
        assert loaded is not None
        self.assertEqual(loaded.title, job.title)
        self.assertEqual(loaded.client.rating, 4.9)
        self.assertEqual(loaded.proposals_raw, "5 to 10")

    def test_email_dedupe_and_raw_roundtrip(self) -> None:
        raw = b"Subject: test\r\n\r\nbody"
        self.assertTrue(self.store.save_email("<1@x>", "1", "now", raw, 1))
        self.assertFalse(self.store.save_email("<1@x>", "1", "now", raw, 1))
        stored = list(self.store.iter_emails())
        self.assertEqual(stored[0][1], raw)

    def test_kv(self) -> None:
        self.assertIsNone(self.store.kv_get("a"))
        self.store.kv_set("a", "1")
        self.store.kv_set("a", "2")
        self.assertEqual(self.store.kv_get("a"), "2")

    def test_rules_and_scores(self) -> None:
        job = make_job()
        self.store.save_job(job)
        self.store.save_rules(job.canonical_url, RulesVerdict("reject", ["motivo"]))
        score = Score(score=80, verdict="apply", fits=["FastAPI"], model="fake")
        self.store.save_score(job.canonical_url, score)
        loaded = self.store.get_score(job.canonical_url)
        assert loaded is not None
        self.assertEqual(loaded.score, 80)
        self.assertEqual(loaded.fits, ["FastAPI"])
        self.assertEqual(self.store.stats()["rejected"], 1)

    def test_status_updates_updated_at(self) -> None:
        job = make_job()
        with patch(
            "workbot.store.utcnow",
            return_value=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ):
            self.store.save_job(job)
        first = self.store.list_jobs(limit=1)[0]["updated_at"]

        with patch(
            "workbot.store.utcnow",
            return_value=datetime(2026, 1, 2, tzinfo=timezone.utc),
        ):
            self.store.set_status(job.canonical_url, "held")

        second = self.store.list_jobs(limit=1)[0]["updated_at"]
        self.assertEqual(first, "2026-01-01T00:00:00Z")
        self.assertEqual(second, "2026-01-02T00:00:00Z")

    def test_notifications_and_feedback(self) -> None:
        job = make_job()
        self.store.save_job(job)
        self.store.record_notification(job.canonical_url, "telegram", "alert")
        self.assertTrue(self.store.already_notified(job.canonical_url, "alert"))
        self.assertFalse(self.store.already_notified(job.canonical_url, "digest"))
        self.store.save_score(job.canonical_url, Score(score=80, verdict="apply"))
        self.store.add_feedback(job.canonical_url, "up")
        self.store.add_feedback(job.canonical_url, "down")

        self.assertEqual(self.store.feedback_summary(), {"down": 1})
        rows = self.store.feedback_jobs()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["signal"], "down")
        self.assertEqual(rows[0]["score"], 80)
        self.assertEqual(rows[0]["title"], job.title)


if __name__ == "__main__":
    unittest.main()
