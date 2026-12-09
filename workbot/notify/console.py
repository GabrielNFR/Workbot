"""Console notifier: used by --dry-run, replay, and tests."""

from __future__ import annotations

from typing import TextIO
import sys

from .base import Alert


class ConsoleNotifier:
    def __init__(self, stream: TextIO | None = None, prefix: str = "") -> None:
        self._stream = stream or sys.stdout
        self._prefix = prefix

    def _emit(self, text: str) -> None:
        print(f"{self._prefix}{text}".rstrip(), file=self._stream)
        self._stream.flush()

    def send_alert(self, alert: Alert) -> None:
        score = alert.score.score if alert.score and alert.score.score is not None else "—"
        self._emit(f"[alert {score}] {alert.job.title} -> {alert.job.canonical_url}")
        if alert.score:
            for item in alert.score.fits[:2]:
                self._emit(f"   + {item}")
            for item in alert.score.risks[:1]:
                self._emit(f"   ! {item}")

    def send_digest(self, alerts: list[Alert]) -> None:
        self._emit(f"[digest] {len(alerts)} vaga(s)")
        for alert in alerts:
            score = alert.score.score if alert.score and alert.score.score is not None else "—"
            self._emit(f"   {score} {alert.job.title} -> {alert.job.canonical_url}")

    def send_text(self, text: str) -> None:
        self._emit(text)
