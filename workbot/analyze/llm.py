"""Scoring through an OpenAI-compatible endpoint, with a provider chain.

A free provider is tried first; the paid one is only used when the free call
fails objectively (HTTP error, timeout, invalid JSON, schema violation). A
suspiciously low score is not a failure and never escalates.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import LlmSettings, ProviderSettings, resolve_secret
from ..http import HttpError, request_json
from ..models import Score, canonicalize
from ..profile import Profile
from .prompt import build_messages

CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.MULTILINE)


@dataclass
class LlmOutcome:
    scores: dict[str, Score] = field(default_factory=dict)
    provider: str | None = None
    error: str | None = None


def _strip_fences(content: str) -> str:
    return CODE_FENCE.sub("", content or "").strip()


def _as_list(value: Any, limit: int = 5) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned = [str(item).strip() for item in value if str(item).strip()]
    return cleaned[:limit]


def _coerce_score(item: dict[str, Any]) -> Score:
    raw_score = item.get("score")
    score: int | None
    try:
        score = max(0, min(100, int(round(float(raw_score)))))
    except (TypeError, ValueError):
        score = None

    verdict = str(item.get("verdict") or "").strip().lower()
    if verdict not in {"apply", "maybe", "skip"}:
        if score is None:
            verdict = "unknown"
        elif score >= 70:
            verdict = "apply"
        elif score >= 55:
            verdict = "maybe"
        else:
            verdict = "skip"

    hard_requirements_met = item.get("hard_requirements_met")
    if not isinstance(hard_requirements_met, bool):
        hard_requirements_met = None

    return Score(
        score=score,
        verdict=verdict,
        fits=_as_list(item.get("fits")),
        gaps=_as_list(item.get("gaps")),
        risks=_as_list(item.get("risks")),
        angle=str(item.get("angle") or "").strip()[:240],
        hard_requirements_met=hard_requirements_met,
    )


def parse_scores(content: str, jobs: list[Any]) -> dict[str, Score]:
    data = json.loads(_strip_fences(content))
    results = data.get("results") if isinstance(data, dict) else data
    if not isinstance(results, list):
        raise ValueError("response without a results list")

    known = {job.canonical_url: job for job in jobs}
    scores: dict[str, Score] = {}
    for item in results:
        if not isinstance(item, dict):
            continue
        url = canonicalize(str(item.get("url") or ""))
        if url not in known:
            continue
        scores[url] = _coerce_score(item)
    return scores


class LlmClient:
    def __init__(
        self,
        settings: LlmSettings,
        *,
        request: Callable[..., Any] = request_json,
        language: str = "en",
    ) -> None:
        self.settings = settings
        self._request = request
        self.language = language

    def providers(self) -> list[ProviderSettings]:
        available = [
            provider
            for provider in self.settings.providers
            if resolve_secret(provider.api_key_env)
        ]
        if self.settings.strategy == "free_only":
            return available[:1]
        if self.settings.strategy == "paid_only":
            return available[-1:]
        return available

    def score(self, jobs: list[Any], profile: Profile) -> LlmOutcome:
        if not jobs:
            return LlmOutcome()
        if self.settings.strategy == "off":
            return LlmOutcome(error="LLM disabled")

        providers = self.providers()
        if not providers:
            return LlmOutcome(error="no provider with a configured key")

        errors: list[str] = []
        for provider in providers:
            try:
                content = self._call(provider, jobs, profile)
                scores = parse_scores(content, jobs)
                if not scores:
                    raise ValueError("no valid score in the response")
                missing = [
                    job.canonical_url
                    for job in jobs
                    if job.canonical_url not in scores
                    or scores[job.canonical_url].score is None
                ]
                if missing:
                    raise ValueError(
                        f"incomplete response: {len(jobs) - len(missing)}"
                        f"/{len(jobs)} job(s) scored"
                    )
                for score in scores.values():
                    score.model = provider.name
                return LlmOutcome(scores=scores, provider=provider.name)
            except (HttpError, ValueError, KeyError, IndexError, TypeError) as exc:
                errors.append(f"{provider.name}: {exc}")

        return LlmOutcome(error="; ".join(errors))

    def _call(self, provider: ProviderSettings, jobs: list[Any], profile: Profile) -> str:
        api_key = resolve_secret(provider.api_key_env)
        payload: dict[str, Any] = {
            "model": provider.model,
            "messages": build_messages(profile, jobs, self.language),
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        url = f"{provider.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"}

        try:
            response = self._request(
                url,
                method="POST",
                headers=headers,
                payload=payload,
                timeout=self.settings.timeout_s,
            )
        except HttpError as exc:
            if exc.status != 400:
                raise
            payload.pop("response_format", None)
            response = self._request(
                url,
                method="POST",
                headers=headers,
                payload=payload,
                timeout=self.settings.timeout_s,
            )
        return response["choices"][0]["message"]["content"]


def list_free_models(
    provider: ProviderSettings, *, request: Callable[..., Any] = request_json
) -> list[str]:
    api_key = resolve_secret(provider.api_key_env)
    data = request(
        f"{provider.base_url}/models",
        method="GET",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=30,
    )
    free: list[str] = []
    for model in (data or {}).get("data", []):
        pricing = model.get("pricing") or {}
        if str(pricing.get("prompt", "1")) in {"0", "0.0", "0.00"}:
            free.append(str(model.get("id")))
    return sorted(free)
