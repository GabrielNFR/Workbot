"""Console notifier: used by --dry-run, replay, and tests."""

from __future__ import annotations

import sys
from typing import TextIO

from ..i18n import t
from .base import Alert


class ConsoleNotifier:
    def __init__(
        self,
        stream: TextIO | None = None,
        prefix: str = "",
        language: str = "en",
    ) -> None:
        self._stream = stream or sys.stdout
        self._prefix = prefix
        self.language = language

    def _t(self, key: str, **kwargs: object) -> str:
        return t(key, language=self.language, **kwargs)

    def _emit(self, text: str) -> None:
        print(f"{self._prefix}{text}".rstrip(), file=self._stream)
        self._stream.flush()

    def send_alert(self, alert: Alert) -> None:
        score = alert.score.score if alert.score and alert.score.score is not None else "—"
        label = self._t("console.alert")
        self._emit(f"[{label} {score}] {alert.job.title} -> {alert.job.canonical_url}")
        if alert.score:
            for item in alert.score.fits[:2]:
                self._emit(f"   + {item}")
            for item in alert.score.risks[:1]:
                self._emit(f"   ! {item}")

    def send_digest(self, alerts: list[Alert]) -> None:
        label = self._t("console.digest")
        self._emit(f"[{label}] {len(alerts)}")
        for alert in alerts:
            score = alert.score.score if alert.score and alert.score.score is not None else "—"
            self._emit(f"   {score} {alert.job.title} -> {alert.job.canonical_url}")

    def send_text(self, text: str) -> None:
        self._emit(text)
