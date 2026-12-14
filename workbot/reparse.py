"""Reprocess stored raw e-mails with the current parser.

Used after a parser fix: the MIME payload is already in SQLite, so there is no
need to talk to IMAP again. Jobs are inserted or refreshed, never re-notified.

With ``rescore=True`` the rules and the LLM run again over the refreshed jobs.
Scores change; status, notifications and feedback do not.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from .analyze.llm import LlmClient
from .analyze.rules import Gatekeeper
from .config import AppSettings
from .models import Job
from .parse.upwork_email import PARSE_VERSION, parse_email
from .profile import Profile
from .store import Store

LOGGER = logging.getLogger(__name__)


@dataclass
class ReparseReport:
    emails: int = 0
    inserted: int = 0
    updated: int = 0
    failed: int = 0
    rescored: int = 0
    rejected: int = 0
    llm_error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "emails": self.emails,
            "inserted": self.inserted,
            "updated": self.updated,
            "failed": self.failed,
            "rescored": self.rescored,
            "rejected": self.rejected,
            "llm_error": self.llm_error,
        }


def reparse(
    store: Store,
    oldest: int | None = None,
    *,
    latest: int | None = None,
    rescore: bool = False,
    profile: Profile | None = None,
    settings: AppSettings | None = None,
    llm: Any = None,
) -> ReparseReport:
    if rescore and (profile is None or settings is None):
        raise ValueError("rescore requires profile and settings")

    gate = (
        Gatekeeper(profile, settings.gates, settings.language) if rescore else None
    )
    client = llm
    if rescore and client is None:
        client = LlmClient(settings.llm, language=settings.language)

    report = ReparseReport()
    pending: dict[str, Job] = {}

    for message_id, raw, _version in store.iter_emails(
        newest_first=latest is not None,
        limit=latest if latest is not None else oldest,
    ):
        try:
            parsed = parse_email(raw)
            for job in parsed.jobs:
                action = store.upsert_job(job)
                if action == "inserted":
                    report.inserted += 1
                else:
                    report.updated += 1
                if rescore:
                    pending[job.canonical_url] = job
            store.set_email_parse(message_id, PARSE_VERSION, len(parsed.jobs))
        except Exception:
            report.failed += 1
            LOGGER.exception("reparse failed for e-mail %s", message_id)
        report.emails += 1
        if oldest is not None and report.emails >= oldest:
            break

    if rescore and pending:
        _rescore(store, gate, client, profile, settings, list(pending.values()), report)

    return report


def _rescore(
    store: Store,
    gate: Gatekeeper,
    llm: Any,
    profile: Profile,
    settings: AppSettings,
    jobs: list[Job],
    report: ReparseReport,
) -> None:
    to_score: list[Job] = []
    for job in jobs:
        verdict = gate.evaluate(job)
        store.save_rules(job.canonical_url, verdict)
        if verdict.rejected:
            store.delete_score(job.canonical_url)
            report.rejected += 1
        else:
            to_score.append(job)

    size = max(1, settings.llm.max_jobs_per_call)
    for index in range(0, len(to_score), size):
        chunk = to_score[index : index + size]
        outcome = llm.score(chunk, profile)
        if outcome.error:
            report.llm_error = outcome.error
            LOGGER.warning("rescore LLM unavailable: %s", outcome.error)
            continue
        for job in chunk:
            score = outcome.scores.get(job.canonical_url)
            if score is not None:
                store.save_score(job.canonical_url, score)
                report.rescored += 1
