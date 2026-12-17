import json
import os
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from tests.helpers import (
    FIXTURE_EMAIL,
    cleanup_data_dir,
    make_data_dir,
    make_job,
    make_llm_providers,
    make_profile,
    make_settings,
)
from workbot.analyze.llm import LlmClient
from workbot.config import LlmSettings
from workbot.dispatch import Dispatcher
from workbot.http import HttpError
from workbot.parse.upwork_email import parse_email
from workbot.pipeline import Pipeline
from workbot.store import Store


class FakeNotifier:
    def __init__(self) -> None:
        self.alerts = []
        self.digests = []
        self.texts = []

    def send_alert(self, alert) -> None:
        self.alerts.append(alert)

    def send_digest(self, alerts) -> None:
        self.digests.append(alerts)

    def send_text(self, text) -> None:
        self.texts.append(text)


class FakeSource:
    def __init__(self, jobs) -> None:
        self.jobs = jobs

    def fetch(self):
        return list(self.jobs)


class FlakyNotifier(FakeNotifier):
    def __init__(self) -> None:
        super().__init__()
        self.attempts = 0

    def send_alert(self, alert) -> None:
        self.attempts += 1
        if self.attempts == 1:
            raise HttpError(429, "tente de novo")
        super().send_alert(alert)


def _chat_payload(payload, score=90):
    urls = [item["url"] for item in json.loads(payload["messages"][1]["content"])["jobs"]]
    content = json.dumps(
        {
            "results": [
                {"url": url, "score": score, "verdict": "apply", "fits": ["FastAPI"]}
                for url in urls
            ]
        }
    )
    return {"choices": [{"message": {"content": content}}]}


class PipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["TEST_FREE_KEY"] = "free-key"
        os.environ["TEST_PAID_KEY"] = "paid-key"
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.settings = make_settings(
            self.data_dir,
            llm=LlmSettings(strategy="free_then_paid", providers=make_llm_providers()),
        )
        self.profile = make_profile()
        self.notifier = FakeNotifier()

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)
        os.environ.pop("TEST_FREE_KEY", None)
        os.environ.pop("TEST_PAID_KEY", None)

    def _pipeline(self, request=None):
        request = request or (lambda url, **kwargs: _chat_payload(kwargs["payload"]))
        llm = LlmClient(self.settings.llm, request=request)
        return Pipeline(self.settings, self.profile, self.store, self.notifier, llm=llm)

    def test_failed_alert_is_retried_next_cycle(self) -> None:
        self.store.kv_set("bootstrapped", "1")
        notifier = FlakyNotifier()
        job = make_job()
        source = FakeSource([job])
        pipeline = Pipeline(
            self.settings,
            self.profile,
            self.store,
            notifier,
            llm=LlmClient(self.settings.llm, request=lambda url, **kwargs: _chat_payload(kwargs["payload"])),
        )

        first = pipeline.run_once(source)
        second = pipeline.run_once(source)

        self.assertEqual(first.failed, 1)
        self.assertEqual(second.retried, 1)
        self.assertEqual(notifier.attempts, 2)
        self.assertEqual(len(notifier.alerts), 1)
        self.assertEqual(
            self.store.list_jobs(status="notified")[0]["url"], job.canonical_url
        )

    def test_partial_llm_response_does_not_save_a_score(self) -> None:
        jobs = [make_job(), make_job()]

        def request(url, **kwargs):
            urls = [
                item["url"]
                for item in json.loads(kwargs["payload"]["messages"][1]["content"])["jobs"]
            ]
            return _chat_payload(urls[:1])

        report = self._pipeline(request=request).process(jobs)

        self.assertIsNotNone(report.llm_error)
        for job in jobs:
            self.assertIsNone(self.store.get_score(job.canonical_url))
        self.assertTrue(all(alert.score is None for alert in self.notifier.alerts))

    def test_truncated_no_core_job_goes_to_review(self) -> None:
        job = make_job(
            title="Full-Stack Developer Needed to Build a Simple U…",
            description="We need a developer for a web app. The task involves creating a … more",
        )
        pipeline = self._pipeline()
        report = pipeline.process([job])

        self.assertEqual(report.review, 1)
        self.assertEqual(report.rejected, 0)
        self.assertEqual(
            self.store.list_jobs(status="review")[0]["url"], job.canonical_url
        )
        self.assertEqual(len(self.notifier.texts), 1)
        self.assertIn(job.canonical_url, self.notifier.texts[0])
        self.assertEqual(self.notifier.alerts, [])

    def test_truncated_hard_requirement_goes_to_review_not_reject(self) -> None:
        job = make_job(
            title="Senior Developer",
            description="We need help. Must have: Kubernetes … more",
        )
        report = self._pipeline().process([job])

        self.assertEqual(report.review, 1)
        self.assertEqual(report.rejected, 0)
        self.assertEqual(
            self.store.list_jobs(status="review")[0]["url"], job.canonical_url
        )
        self.assertEqual(self.notifier.alerts, [])
        self.assertEqual(len(self.notifier.texts), 1)

    def test_nontruncated_hard_requirement_rejects_before_llm(self) -> None:
        job = make_job(
            title="Senior Python API Developer",
            description="We use Python.\nMust have: Kubernetes, Go",
        )

        def request(url, **kwargs):
            raise AssertionError("LLM should not be called for a hard-requirement reject")

        report = self._pipeline(request=request).process([job])

        self.assertEqual(report.rejected, 1)
        self.assertEqual(report.alerts, 0)
        self.assertIsNone(report.llm_error)
        self.assertEqual(self.notifier.alerts, [])

    def test_nontruncated_no_core_job_stays_rejected(self) -> None:
        job = make_job(
            title="Web Developer",
            description="We need a developer for a web app. No stack listed.",
        )
        report = self._pipeline().process([job])

        self.assertEqual(report.review, 0)
        self.assertEqual(report.rejected, 1)
        self.assertEqual(
            self.store.list_jobs(status="rejected")[0]["url"], job.canonical_url
        )
        self.assertEqual(self.notifier.texts, [])

    def test_truncated_with_other_rejection_is_not_reviewed(self) -> None:
        job = make_job(
            title="Web Developer",
            description="We need a developer for a web app. The task involves creating a … more",
            job_type="fixed",
            budget_min_usd=50.0,
            budget_max_usd=50.0,
            budget_raw="$50",
        )
        report = self._pipeline().process([job])

        self.assertEqual(report.review, 0)
        self.assertEqual(report.rejected, 1)
        self.assertEqual(
            self.store.list_jobs(status="rejected")[0]["url"], job.canonical_url
        )

    def test_unscored_jobs_obey_the_cap(self) -> None:
        settings = replace(self.settings, llm=LlmSettings(strategy="off"))
        pipeline = Pipeline(
            settings,
            self.profile,
            self.store,
            self.notifier,
            LlmClient(settings.llm),
        )

        report = pipeline.process([make_job() for _ in range(10)])

        self.assertEqual(report.alerts, 3)
        self.assertEqual(report.held, 7)
        self.assertEqual(len(self.notifier.alerts), 3)
        self.assertEqual(len(self.notifier.digests), 1)
        self.assertEqual(len(self.notifier.digests[0]), 7)

    def test_dated_alert_is_skipped_instead_of_notified(self) -> None:
        raw = FIXTURE_EMAIL.read_bytes().replace(
            b"Tue, 08 Dec 2026 22:00:00 +0000",
            b"Sun, 13 Dec 2026 22:00:00 +0000",
        ).replace(b"Posted 2 hours ago", b"Posted Sat, Dec 12")
        checked = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        self.settings = replace(
            self.settings, gates=replace(self.settings.gates, max_job_age_hours=12)
        )
        (job, _) = parse_email(raw, now=checked).jobs

        with patch("workbot.models.utcnow", return_value=checked):
            report = self._pipeline().process([job], now=checked)

        self.assertEqual(report.skipped, 1)
        self.assertEqual(report.alerts, 0)
        self.assertEqual(self.notifier.alerts, [])

    def test_first_run_bootstraps_without_notifying(self) -> None:
        report = self._pipeline().process([make_job()], bootstrap=True)
        self.assertTrue(report.bootstrap)
        self.assertEqual(report.alerts, 0)
        self.assertEqual(self.notifier.alerts, [])
        self.assertEqual(self.store.kv_get("bootstrapped"), "1")

    def test_second_run_skips_known_jobs(self) -> None:
        job = make_job()
        pipeline = self._pipeline()
        pipeline.process([job], bootstrap=True)
        report = pipeline.process([job])
        self.assertEqual(report.fetched, 1)
        self.assertEqual(report.new, 0)

    def test_new_job_is_scored_and_alerted(self) -> None:
        pipeline = self._pipeline()
        report = pipeline.process([make_job()])
        self.assertEqual(report.new, 1)
        self.assertEqual(report.alerts, 1)
        self.assertEqual(report.llm_provider, "free")
        self.assertEqual(len(self.notifier.alerts), 1)

    def test_rejected_job_is_not_scored(self) -> None:
        job = make_job(
            job_type="fixed", budget_min_usd=50.0, budget_max_usd=50.0, budget_raw="$50"
        )
        report = self._pipeline().process([job])
        self.assertEqual(report.rejected, 1)
        self.assertEqual(report.alerts, 0)
        self.assertIsNone(self.store.get_score(job.canonical_url))

    def test_llm_failure_falls_back_to_rules_only_alert(self) -> None:
        def request(url, **kwargs):
            raise HttpError(503, "indisponivel")

        report = self._pipeline(request=request).process([make_job()])
        self.assertIsNotNone(report.llm_error)
        self.assertEqual(report.alerts, 1)
        alert = self.notifier.alerts[0]
        self.assertIsNone(alert.score)
        self.assertEqual(self.store.kv_get("llm_consecutive_failures"), "1")

    def test_run_once_bootstraps_then_processes(self) -> None:
        job = make_job()
        pipeline = self._pipeline()
        first = pipeline.run_once(FakeSource([job]))
        self.assertTrue(first.bootstrap)
        second = pipeline.run_once(FakeSource([job, make_job()]))
        self.assertFalse(second.bootstrap)
        self.assertEqual(second.new, 1)
        self.assertEqual(second.alerts, 1)


if __name__ == "__main__":
    unittest.main()
