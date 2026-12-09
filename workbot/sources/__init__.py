"""Sources of job postings."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from ..config import AppSettings
    from ..store import Store


class SourceError(RuntimeError):
    """A source could not deliver postings this cycle."""


def build_imap_source(settings: "AppSettings", store: "Store"):
    from .imap_alert import ImapAlertSource

    if settings.imap is None:
        raise SourceError("secao [imap] ausente no config")
    return ImapAlertSource(settings.imap, store)
