"""Shared fixtures for the test suite. Everything runs offline."""

from __future__ import annotations

import shutil
import uuid
from datetime import timedelta
from pathlib import Path

from workbot.config import (
    PROJECT_ROOT,
    AppSettings,
    GatesSettings,
    LlmSettings,
    NotifySettings,
    ProviderSettings,
)
from workbot.models import Client, Job, utcnow
from workbot.profile import Profile, Rates

FIXTURE_EMAIL = PROJECT_ROOT / "tests" / "fixtures" / "emails" / "sample_alert.eml"
CI_TMP = PROJECT_ROOT / ".ci-tmp"


def make_data_dir() -> Path:
    """TemporaryDirectory() creates 0o700 dirs that the sandboxed sqlite cannot
    open, so tests allocate a plain directory under the workspace instead."""
    CI_TMP.mkdir(exist_ok=True)
    path = CI_TMP / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def cleanup_data_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def make_settings(data_dir: Path, **overrides) -> AppSettings:
    defaults = dict(
        data_dir=data_dir,
        imap=None,
        telegram=None,
        llm=LlmSettings(strategy="off"),
        notify=NotifySettings(dry_run=True),
        gates=GatesSettings(),
    )
    defaults.update(overrides)
    return AppSettings(**defaults)


def make_profile() -> Profile:
    return Profile(
        rates=Rates(hourly_min_usd=20.0, fixed_min_usd=100.0),
        core_skills=("Python", "FastAPI", "React", "TypeScript"),
        strong_skills=("Postgres", "Docker"),
        avoid_skills=("WordPress", "PHP"),
        dealbreakers=("unpaid test", "teste gratis", "agencia apenas"),
        headline="Dev full-stack",
    )


def make_job(**overrides) -> Job:
    defaults = dict(
        source="test",
        url=f"https://www.upwork.com/jobs/~{uuid.uuid4().hex[:16]}",
        title="Senior Python API Developer",
        description="We need a FastAPI service with Postgres and a small React dashboard.",
        job_type="hourly",
        budget_raw="$40.00-$60.00/hr",
        budget_min_usd=40.0,
        budget_max_usd=60.0,
        experience="Expert",
        client=Client(payment_verified=True, rating=4.9, total_spent_usd=12000.0),
        proposals_raw="5 to 10",
        posted_at=utcnow() - timedelta(hours=1),
        posted_source="relative_estimate",
    )
    defaults.update(overrides)
    return Job(**defaults)


def make_llm_providers() -> tuple[ProviderSettings, ...]:
    return (
        ProviderSettings(
            name="free",
            base_url="https://free.example.com/v1",
            model="free-model",
            api_key_env="TEST_FREE_KEY",
        ),
        ProviderSettings(
            name="paid",
            base_url="https://paid.example.com/v1",
            model="paid-model",
            api_key_env="TEST_PAID_KEY",
        ),
    )
