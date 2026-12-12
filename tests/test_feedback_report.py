import unittest
from datetime import timedelta

from tests.helpers import cleanup_data_dir, make_data_dir, make_job
from workbot.feedback import feedback_report
from workbot.models import Score, to_iso, utcnow
from workbot.store import Store


class FeedbackReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _add(self, suffix: str, score: int | None, signal: str, title: str = "") -> str:
        job = make_job(
            url=f"https://www.upwork.com/jobs/~{suffix}",
            title=title or f"Job {suffix}",
        )
        self.store.save_job(job)
        if score is not None:
            self.store.save_score(job.canonical_url, Score(score, "apply"))
        self.store.add_feedback(job.canonical_url, signal)
        return job.canonical_url

    def test_empty_report(self) -> None:
        report = feedback_report(self.store)

        self.assertEqual(report.total, 0)
        self.assertIsNone(report.precision)
        self.assertEqual(report.bad_jobs, [])
        self.assertTrue(all(not counts["up"] and not counts["down"] for counts in report.bands.values()))

    def test_counts_precision_and_bands(self) -> None:
        self._add("aaaaaaaaaaaaaaaa", 80, "up")
        self._add("bbbbbbbbbbbbbbbb", 90, "up")
        self._add("cccccccccccccccc", 85, "down", title="Bad fit")

        report = feedback_report(self.store)

        self.assertEqual((report.total, report.up, report.down), (3, 2, 1))
        self.assertAlmostEqual(report.precision or 0, 2 / 3)
        self.assertEqual(report.score_up, 85)
        self.assertEqual(report.score_down, 85)
        self.assertEqual(report.bands["80-89"], {"up": 1, "down": 1})
        self.assertEqual(report.bands["90-100"], {"up": 1, "down": 0})
        self.assertEqual(len(report.bad_jobs), 1)
        self.assertEqual(report.bad_jobs[0]["title"], "Bad fit")
        self.assertEqual(report.bad_jobs[0]["score"], 85)

    def test_unknown_score_goes_to_unknown_band(self) -> None:
        self._add("dddddddddddddddd", None, "up")

        report = feedback_report(self.store)

        self.assertEqual(report.bands["unknown"], {"up": 1, "down": 0})
        self.assertIsNone(report.score_up)

    def test_latest_vote_wins(self) -> None:
        url = self._add("eeeeeeeeeeeeeeee", 80, "up")
        self.store.add_feedback(url, "down")

        report = feedback_report(self.store)

        self.assertEqual((report.total, report.up, report.down), (1, 0, 1))

    def test_days_filter(self) -> None:
        self._add("ffffffffffffffff", 80, "up")
        old = to_iso(utcnow() - timedelta(days=100))
        with self.store._conn:
            self.store._conn.execute("UPDATE feedback SET created_at = ?", (old,))

        self.assertEqual(feedback_report(self.store).total, 1)
        self.assertEqual(feedback_report(self.store, days=30).total, 0)

    def test_json_shape(self) -> None:
        self._add("1111111111111111", 72, "down")

        data = feedback_report(self.store).as_dict()

        for key in ("total", "up", "down", "precision", "score_up", "score_down", "bands", "bad_jobs", "days"):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main()
