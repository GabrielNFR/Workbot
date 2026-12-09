"""Notification contracts shared by channels."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..models import Job, Score


@dataclass
class Alert:
    job: Job
    score: Score | None
    signals: list[str] = field(default_factory=list)

    @property
    def score_value(self) -> int | None:
        return self.score.score if self.score else None


class Notifier(Protocol):
    def send_alert(self, alert: Alert) -> None: ...

    def send_digest(self, alerts: list[Alert]) -> None: ...

    def send_text(self, text: str) -> None: ...
