"""Descriptive feedback report.

Only facts: counts, precision among rated alerts, score averages, score bands
and the recent 👎 jobs. It never suggests profile changes and never writes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from .models import to_iso, utcnow
from .store import Store

SCORE_BANDS: tuple[tuple[str, int, int], ...] = (
    ("<60", 0, 59),
    ("60-69", 60, 69),
    ("70-79", 70, 79),
    ("80-89", 80, 89),
    ("90-100", 90, 100),
)
UNKNOWN_BAND = "unknown"
MAX_BAD_JOBS = 5


@dataclass
class FeedbackReport:
    total: int = 0
    up: int = 0
    down: int = 0
    precision: float | None = None
    score_up: float | None = None
    score_down: float | None = None
    bands: dict[str, dict[str, int]] = field(default_factory=dict)
    bad_jobs: list[dict[str, Any]] = field(default_factory=list)
    days: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "up": self.up,
            "down": self.down,
            "precision": self.precision,
            "score_up": self.score_up,
            "score_down": self.score_down,
            "bands": self.bands,
            "bad_jobs": self.bad_jobs,
            "days": self.days,
        }


def _band_label(score: float | None) -> str:
    if score is None:
        return UNKNOWN_BAND
    for label, low, high in SCORE_BANDS:
        if low <= score <= high:
            return label
    return UNKNOWN_BAND


def feedback_report(store: Store, *, days: int | None = None) -> FeedbackReport:
    since = None
    if days and days > 0:
        since = to_iso(utcnow() - timedelta(days=days))

    rows = store.feedback_jobs(since)
    report = FeedbackReport(days=days or None)
    for label, _low, _high in SCORE_BANDS:
        report.bands[label] = {"up": 0, "down": 0}
    report.bands[UNKNOWN_BAND] = {"up": 0, "down": 0}

    scores_up: list[float] = []
    scores_down: list[float] = []
    down_rows: list[dict[str, Any]] = []

    for row in rows:
        signal = row["signal"]
        if signal not in ("up", "down"):
            continue
        report.total += 1
        if signal == "up":
            report.up += 1
        else:
            report.down += 1

        score = row["score"]
        if score is not None:
            (scores_up if signal == "up" else scores_down).append(float(score))
        report.bands[_band_label(score)][signal] += 1

        if signal == "down":
            down_rows.append(
                {
                    "title": row["title"],
                    "url": row["url"],
                    "score": score,
                    "feedback_at": row["feedback_at"],
                }
            )

    if report.total:
        report.precision = report.up / report.total
    if scores_up:
        report.score_up = sum(scores_up) / len(scores_up)
    if scores_down:
        report.score_down = sum(scores_down) / len(scores_down)
    report.bad_jobs = list(reversed(down_rows))[:MAX_BAD_JOBS]
    return report
