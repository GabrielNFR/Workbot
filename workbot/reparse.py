"""Reprocess stored raw e-mails with the current parser.

Used after a parser fix: the MIME payload is already in SQLite, so there is no
need to talk to IMAP again. Jobs are inserted or refreshed, never re-scored and
never re-notified.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .parse.upwork_email import PARSE_VERSION, parse_email
from .store import Store

LOGGER = logging.getLogger(__name__)


@dataclass
class ReparseReport:
    emails: int = 0
    inserted: int = 0
    updated: int = 0
    failed: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "emails": self.emails,
            "inserted": self.inserted,
            "updated": self.updated,
            "failed": self.failed,
        }


def reparse(store: Store, limit: int | None = None) -> ReparseReport:
    report = ReparseReport()

    for message_id, raw, _version in store.iter_emails():
        try:
            parsed = parse_email(raw)
            for job in parsed.jobs:
                action = store.upsert_job(job)
                if action == "inserted":
                    report.inserted += 1
                else:
                    report.updated += 1
            store.set_email_parse(message_id, PARSE_VERSION, len(parsed.jobs))
        except Exception:
            report.failed += 1
            LOGGER.exception("reparse failed for e-mail %s", message_id)
        report.emails += 1
        if limit is not None and report.emails >= limit:
            break

    return report
