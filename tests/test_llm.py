import json
import os
import unittest

from tests.helpers import make_job, make_llm_providers, make_profile
from workbot.analyze.llm import LlmClient, list_free_models, parse_scores
from workbot.config import LlmSettings
from workbot.http import HttpError


def _chat_payload(urls, score=90):
    content = json.dumps(
        {
            "results": [
                {
                    "url": url,
                    "score": score,
                    "verdict": "apply",
                    "fits": ["FastAPI"],
                    "gaps": [],
                    "risks": ["prazo curto"],
                    "angle": "mostrar caso parecido",
                }
                for url in urls
            ]
        }
    )
    return {"choices": [{"message": {"content": content}}]}


class ParseScoresTests(unittest.TestCase):
    def test_parses_fenced_json_and_clamps_score(self) -> None:
        job = make_job()
        content = "```json\n" + json.dumps(
            {"results": [{"url": job.canonical_url, "score": 140, "verdict": "apply"}]}
        ) + "\n```"
        scores = parse_scores(content, [job])
        self.assertEqual(scores[job.canonical_url].score, 100)

    def test_ignores_unknown_urls(self) -> None:
        job = make_job()
        content = json.dumps(
            {"results": [{"url": "https://www.upwork.com/jobs/~deadbeefdeadbeef", "score": 90}]}
        )
        self.assertEqual(parse_scores(content, [job]), {})

    def test_invalid_json_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_scores("not json", [])

    def test_parses_hard_requirements_flag(self) -> None:
        job = make_job()
        content = json.dumps(
            {
                "results": [
                    {
                        "url": job.canonical_url,
                        "score": 10,
                        "verdict": "skip",
                        "hard_requirements_met": False,
                    }
                ]
            }
        )
        scores = parse_scores(content, [job])
        self.assertIs(scores[job.canonical_url].hard_requirements_met, False)


class ProviderChainTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["TEST_FREE_KEY"] = "free-key"
        os.environ["TEST_PAID_KEY"] = "paid-key"
        self.job = make_job()
        self.settings = LlmSettings(
            strategy="free_then_paid", providers=make_llm_providers()
        )

    def tearDown(self) -> None:
        for key in ("TEST_FREE_KEY", "TEST_PAID_KEY"):
            os.environ.pop(key, None)

    def test_falls_back_to_paid_on_free_failure(self) -> None:
        calls = []

        def request(url, **kwargs):
            calls.append(url)
            if "free.example" in url:
                raise HttpError(429, "rate limited")
            return _chat_payload([self.job.canonical_url])

        outcome = LlmClient(self.settings, request=request).score([self.job], make_profile())
        self.assertEqual(outcome.provider, "paid")
        self.assertEqual(outcome.scores[self.job.canonical_url].score, 90)
        self.assertEqual(len(calls), 2)

    def test_returns_error_when_all_providers_fail(self) -> None:
        def request(url, **kwargs):
            raise HttpError(500, "boom")

        outcome = LlmClient(self.settings, request=request).score([self.job], make_profile())
        self.assertEqual(outcome.scores, {})
        self.assertIn("free", outcome.error or "")
        self.assertIn("paid", outcome.error or "")

    def test_free_only_does_not_escalate(self) -> None:
        settings = LlmSettings(strategy="free_only", providers=make_llm_providers())

        def request(url, **kwargs):
            raise HttpError(429, "rate limited")

        outcome = LlmClient(settings, request=request).score([self.job], make_profile())
        self.assertEqual(outcome.provider, None)
        self.assertIn("free", outcome.error or "")

    def test_invalid_json_falls_back(self) -> None:
        def request(url, **kwargs):
            if "free.example" in url:
                return {"choices": [{"message": {"content": "not json"}}]}
            return _chat_payload([self.job.canonical_url])

        outcome = LlmClient(self.settings, request=request).score([self.job], make_profile())
        self.assertEqual(outcome.provider, "paid")

    def test_incomplete_response_falls_back(self) -> None:
        jobs = [make_job(), make_job()]

        def request(url, **kwargs):
            urls = [
                item["url"]
                for item in json.loads(kwargs["payload"]["messages"][1]["content"])["jobs"]
            ]
            return _chat_payload(urls[:1] if "free.example" in url else urls)

        outcome = LlmClient(self.settings, request=request).score(jobs, make_profile())

        self.assertEqual(outcome.provider, "paid")
        self.assertEqual(len(outcome.scores), 2)

    def test_incomplete_response_is_a_provider_error(self) -> None:
        jobs = [make_job(), make_job()]
        settings = LlmSettings(strategy="free_only", providers=make_llm_providers())

        def request(url, **kwargs):
            urls = [
                item["url"]
                for item in json.loads(kwargs["payload"]["messages"][1]["content"])["jobs"]
            ]
            return _chat_payload(urls[:1])

        outcome = LlmClient(settings, request=request).score(jobs, make_profile())

        self.assertEqual(outcome.scores, {})
        self.assertIn("incomplete response", outcome.error or "")


class FreeModelsTests(unittest.TestCase):
    def test_lists_only_zero_priced_models(self) -> None:
        os.environ["TEST_FREE_KEY"] = "free-key"
        try:
            def request(url, **kwargs):
                return {
                    "data": [
                        {"id": "free-1", "pricing": {"prompt": "0"}},
                        {"id": "paid-1", "pricing": {"prompt": "0.2"}},
                    ]
                }

            provider = make_llm_providers()[0]
            self.assertEqual(list_free_models(provider, request=request), ["free-1"])
        finally:
            os.environ.pop("TEST_FREE_KEY", None)


if __name__ == "__main__":
    unittest.main()
