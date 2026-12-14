"""Manual intake: paste a link/text, or send it to the bot as /job."""

from __future__ import annotations

import logging
import re
from typing import Any

from ..i18n import t
from ..models import Job, utcnow

LOGGER = logging.getLogger(__name__)
URL_RE = re.compile(r"https?://[^\s<>\"']+")


def parse_manual_text(text: str, *, url: str | None = None, title: str | None = None) -> Job | None:
    text = (text or "").strip()
    link = url or (URL_RE.search(text).group(0) if URL_RE.search(text) else None)
    if not link:
        return None

    description = URL_RE.sub(" ", text).strip()
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    if title is None:
        title = lines[0] if lines else t("manual.default_title")

    return Job(
        source="manual",
        url=link,
        title=title[:200],
        description=description,
        fetched_at=utcnow(),
    )


class TelegramCommands:
    """Long-poll Telegram for /job, /status and feedback button presses."""

    def __init__(self, client: Any, store: Any, settings: Any, language: str = "en") -> None:
        self.client = client
        self.store = store
        self.settings = settings
        self.language = language
        self.offset_key = "telegram_offset"

    def _t(self, key: str, **kwargs: object) -> str:
        return t(key, language=self.language, **kwargs)

    def poll(self) -> list[Job]:
        offset_raw = self.store.kv_get(self.offset_key)
        offset = int(offset_raw) if offset_raw else None
        try:
            updates = self.client.get_updates(offset=offset, timeout=5)
        except Exception as exc:  # network hiccups must not kill the daemon
            LOGGER.warning("telegram: getUpdates failed: %s", exc)
            return []

        jobs: list[Job] = []
        highest = offset or 0
        for update in updates:
            highest = max(highest, int(update.get("update_id", 0)))
            job = self._handle_update(update)
            if job is not None:
                jobs.append(job)

        if updates:
            self.store.kv_set(self.offset_key, str(highest + 1))
        return jobs

    def _handle_update(self, update: dict[str, Any]) -> Job | None:
        if "callback_query" in update:
            self._handle_callback(update["callback_query"])
            return None

        message = update.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id", 0))
        text = str(message.get("text") or "")
        if not chat_id or not text:
            return None

        if self.settings.telegram and not self.settings.telegram.allowed(chat_id):
            LOGGER.warning("telegram: unauthorized chat %s", chat_id)
            return None

        command, _, rest = text.strip().partition(" ")
        command = command.split("@")[0].lower()

        if command == "/job":
            return self._handle_job(rest)
        if command == "/status":
            self._reply(self._status_text())
        elif command == "/stats":
            self._reply(str(self.store.stats()))
        elif command == "/last":
            rows = self.store.list_jobs(limit=5)
            self._reply(
                "\n".join(f"{row['title'][:70]} -> {row['url']}" for row in rows)
                or self._t("manual.no_jobs")
            )
        elif command in {"/help", "/start"}:
            self._reply(self._t("manual.help"))
        return None

    def _handle_job(self, rest: str) -> Job | None:
        job = parse_manual_text(rest)
        if job is None:
            self._reply(self._t("manual.job_usage"))
            return None
        return job

    def _handle_callback(self, callback: dict[str, Any]) -> None:
        callback_id = str(callback.get("id") or "")
        data = str(callback.get("data") or "")
        message = callback.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id", 0))

        if self.settings.telegram and not self.settings.telegram.allowed(chat_id):
            LOGGER.warning("telegram: unauthorized callback chat %s", chat_id)
            return
        if not (data.startswith("fb:up:") or data.startswith("fb:down:")):
            return

        parts = data.split(":", 2)
        if len(parts) != 3:
            return
        _, signal, token = parts
        if signal not in ("up", "down"):
            return
        if token.startswith(("http://", "https://")):
            job = self.store.get_job(token)
        else:
            try:
                job = self.store.get_job_by_rowid(int(token))
            except ValueError:
                return
        if job is None:
            return

        self.store.add_feedback(job.canonical_url, signal)
        try:
            self.client.answer_callback(callback_id, self._t("manual.feedback_ack"))
        except Exception as exc:  # pragma: no cover - best effort
            LOGGER.debug("telegram: answerCallback failed: %s", exc)

    def _status_text(self) -> str:
        last_uid = self.store.kv_get("imap_last_uid") or "0"
        last_poll = self.store.kv_get("last_poll_at") or self._t("cli.never")
        stats = self.store.stats()
        return self._t(
            "manual.status",
            uid=last_uid,
            poll=last_poll,
            jobs=stats["jobs"],
            alerts=stats["alerts"],
            digests=stats["digests"],
        )

    def _reply(self, text: str) -> None:
        try:
            self.client.send_text(text)
        except Exception as exc:  # pragma: no cover - best effort
            LOGGER.warning("telegram: reply failed: %s", exc)
