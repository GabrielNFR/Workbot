import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import timedelta

from tests.helpers import PROJECT_ROOT, cleanup_data_dir, make_data_dir, make_job
from workbot.cli import main
from workbot.models import RulesVerdict, Score, to_iso, utcnow
from workbot.store import Store


class InspectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.config = self.data_dir / "config.toml"
        self.config.write_text(
            "[app]\n"
            f"data_dir = {json.dumps(self.data_dir.as_posix())}\n"
            "[llm]\n"
            'strategy = "off"\n',
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _run(self, *args: str) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(
                [
                    "--config",
                    str(self.config),
                    "--profile",
                    str(PROJECT_ROOT / "profile.example.toml"),
                    *args,
                ]
            )
        return code, out.getvalue(), err.getvalue()

    def _rejected(
        self,
        suffix: str,
        *,
        days_ago: int = 0,
        status: str = "rejected",
        reason: str = "no core",
    ):
        job = make_job(
            url=f"https://www.upwork.com/jobs/~{suffix}",
            title=f"Job {suffix}",
        )
        self.store.save_job(job)
        self.store.save_rules(
            job.canonical_url, RulesVerdict("reject", [reason])
        )
        self.store.set_status(job.canonical_url, status)
        if days_ago:
            self.store._conn.execute(
                "UPDATE rules SET created_at = ? WHERE url = ?",
                (to_iso(utcnow() - timedelta(days=days_ago)), job.canonical_url),
            )
            self.store._conn.commit()
        return job

    def _skipped(self, suffix: str, *, days_ago: int = 0, score: int = 35):
        job = make_job(
            url=f"https://www.upwork.com/jobs/~{suffix}",
            title=f"Job {suffix}",
        )
        self.store.save_job(job)
        self.store.save_rules(job.canonical_url, RulesVerdict("pass", []))
        self.store.save_score(job.canonical_url, Score(score, "skip"))
        self.store.set_status(job.canonical_url, "skip")
        if days_ago:
            self.store._conn.execute(
                "UPDATE rules SET created_at = ? WHERE url = ?",
                (to_iso(utcnow() - timedelta(days=days_ago)), job.canonical_url),
            )
            self.store._conn.commit()
        return job

    def test_show_rejected_job_includes_rules_and_reasons(self) -> None:
        job = self._rejected("rejected000000000001")

        code, out, err = self._run("show", job.canonical_url)

        self.assertEqual(code, 0, err)
        self.assertIn(job.title, out)
        self.assertIn("rejected", out)
        self.assertIn("no core", out)
        self.assertIn("Reasons", out)

    def test_show_scored_and_notified_job_includes_all_sections(self) -> None:
        job = make_job(
            url="https://www.upwork.com/jobs/~scored0000000000001",
            title="Scored job",
        )
        self.store.save_job(job)
        self.store.save_score(
            job.canonical_url,
            Score(
                71,
                "apply",
                fits=["Python"],
                gaps=["Gap"],
                risks=["Risk"],
                angle="Angle",
                model="fake",
            ),
        )
        self.store.record_notification(job.canonical_url, "telegram", "alert")
        self.store.add_feedback(job.canonical_url, "down")
        self.store.set_status(job.canonical_url, "notified")

        code, out, err = self._run("show", job.canonical_url)

        self.assertEqual(code, 0, err)
        for expected in (
            "71",
            "apply",
            "fake",
            "Python",
            "Gap",
            "Risk",
            "Angle",
            "telegram",
            "alert",
            "down",
        ):
            self.assertIn(expected, out)

    def test_show_unknown_url_exits_2(self) -> None:
        code, out, err = self._run("show", "https://www.upwork.com/jobs/~missing")

        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("No job found", err)

    def test_show_canonicalizes_tracking_url(self) -> None:
        job = self._rejected("tracking000000000001")

        code, out, err = self._run(
            "show", job.canonical_url + "?utm_source=mailgun&n=null"
        )

        self.assertEqual(code, 0, err)
        self.assertIn(job.title, out)

    def test_rejected_window_default_zero_and_negative(self) -> None:
        recent = self._rejected("recent000000000001", days_ago=1)
        recent_skip = self._skipped("skiprecent00000001", days_ago=1)
        old = self._rejected("old0000000000000001", days_ago=30)
        old_skip = self._skipped("skipold000000000001", days_ago=30)
        review = self._rejected(
            "review0000000000001", days_ago=2, status="review", reason="truncated"
        )

        code, out, err = self._run("rejected")
        self.assertEqual(code, 0, err)
        self.assertIn(recent.title, out)
        self.assertIn(recent_skip.title, out)
        self.assertIn("[skip", out)
        self.assertIn("score too low", out)
        self.assertNotIn(review.title, out)
        self.assertNotIn(old.title, out)
        self.assertNotIn(old_skip.title, out)

        code, out, err = self._run("rejected", "--days", "0")
        self.assertEqual(code, 0, err)
        self.assertIn(recent.title, out)
        self.assertIn(recent_skip.title, out)
        self.assertIn(old.title, out)
        self.assertIn(old_skip.title, out)
        self.assertNotIn(review.title, out)

        code, out, err = self._run("rejected", "--days", "-1")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("--days", err)

    def test_show_skip_job_includes_reason(self) -> None:
        job = self._skipped("skipshow0000000001", score=35)

        code, out, err = self._run("show", job.canonical_url)

        self.assertEqual(code, 0, err)
        self.assertIn("Skip reason", out)
        self.assertIn("score too low", out)

    def test_status_latest_jobs_keep_review_status(self) -> None:
        job = self._rejected(
            "statusreview000001", status="review", reason="truncated"
        )

        code, out, err = self._run("status")

        self.assertEqual(code, 0, err)
        self.assertIn("[review", out)
        self.assertIn(job.title, out)

    def test_show_and_rejected_are_read_only(self) -> None:
        job = self._rejected("readonly00000000001")
        self.store.save_score(job.canonical_url, Score(50, "skip"))
        self.store.record_notification(job.canonical_url, "telegram", "alert")
        self.store.add_feedback(job.canonical_url, "down")
        before = self._snapshot()

        self._run("show", job.canonical_url)
        self._run("rejected", "--days", "0")

        self.assertEqual(self._snapshot(), before)

    def _snapshot(self):
        result = {}
        for table in ("jobs", "rules", "scores", "notifications", "feedback"):
            result[table] = [
                tuple(row)
                for row in self.store._conn.execute(
                    f"SELECT * FROM {table} ORDER BY rowid"
                )
            ]
        return result


if __name__ == "__main__":
    unittest.main()
