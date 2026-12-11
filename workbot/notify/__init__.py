"""Notifier factory: real Telegram when configured, console otherwise."""

from __future__ import annotations

from ..config import AppSettings, resolve_secret
from .base import Notifier
from .console import ConsoleNotifier
from .telegram import TelegramNotifier


def build_notifier(settings: AppSettings) -> Notifier:
    telegram = settings.telegram
    token = resolve_secret(telegram.token_env) if telegram else None

    if settings.notify.dry_run:
        return ConsoleNotifier(prefix="[dry-run] ", language=settings.language)

    if telegram and token and telegram.chat_id:
        return TelegramNotifier(token, telegram.chat_id, language=settings.language)

    return ConsoleNotifier(prefix="[console] ", language=settings.language)
