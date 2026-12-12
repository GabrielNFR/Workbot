"""Daemon loop: poll the mailbox, handle Telegram commands, keep a heartbeat."""

from __future__ import annotations

import logging
import os
import time
from datetime import timedelta
from typing import Any, Callable

from . import __version__
from .config import AppSettings
from .i18n import t
from .models import from_iso, to_iso, utcnow
from .pipeline import Pipeline

LOGGER = logging.getLogger(__name__)
HEALTH_KEY = "health_warned_at"
HEALTH_AFTER_HOURS = 3


def _maybe_warn(pipeline: Pipeline, settings: AppSettings) -> None:
    store = pipeline.store
    last_poll = from_iso(store.kv_get("last_poll_at"))
    if last_poll is None:
        return
    now = utcnow()
    if now - last_poll < timedelta(hours=HEALTH_AFTER_HOURS):
        return
    warned = from_iso(store.kv_get(HEALTH_KEY))
    if warned is not None and now - warned < timedelta(hours=24):
        return
    store.kv_set(HEALTH_KEY, to_iso(now) or "")
    try:
        pipeline.dispatcher.notifier.send_text(
            t("daemon.no_access", language=settings.language, when=f"{last_poll:%d/%m %H:%M}")
        )
    except Exception:  # pragma: no cover - best effort
        LOGGER.exception("could not emit the health warning")


def run_forever(
    pipeline: Pipeline,
    source: Any,
    settings: AppSettings,
    *,
    commands: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    max_cycles: int | None = None,
) -> None:
    LOGGER.info("daemon started (version=%s, pid=%d)", __version__, os.getpid())
    cycles = 0
    try:
        while True:
            try:
                report = pipeline.run_once(source)
                LOGGER.info("ciclo: %s", report.as_dict())
            except Exception as exc:
                LOGGER.error("cycle failed: %s", exc)
                _maybe_warn(pipeline, settings)

            if commands is not None:
                try:
                    for job in commands.poll():
                        manual_report = pipeline.process([job])
                        LOGGER.info("manual: %s", manual_report.as_dict())
                except Exception as exc:
                    LOGGER.error("Telegram commands failed: %s", exc)

            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                return
            sleep(settings.poll_seconds)
    except KeyboardInterrupt:
        LOGGER.info("stopping on KeyboardInterrupt")
