"""Notifier factory: Telegram delivery or explicit console dry-run."""

from __future__ import annotations

from ..config import AppSettings, telegram_delivery_token
from .base import Notifier
from .console import ConsoleNotifier
from .telegram import TelegramNotifier


def build_notifier(settings: AppSettings) -> Notifier:
    if settings.notify.dry_run:
        return ConsoleNotifier(prefix="[dry-run] ", language=settings.language)

    token = telegram_delivery_token(settings)
    assert settings.telegram is not None
    return TelegramNotifier(token, settings.telegram.chat_id, language=settings.language)
