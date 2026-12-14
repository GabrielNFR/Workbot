"""Telegram delivery: alert cards, digests, and inline feedback buttons."""

from __future__ import annotations

import html
from typing import Any, Callable

from ..http import request_json
from ..i18n import t
from .base import Alert


def _escape(text: str) -> str:
    return html.escape(text or "", quote=False)


def _callback_token(job: Any) -> str:
    """Keep callback_data well under Telegram's 64-byte limit.

    New cards use the SQLite rowid; legacy cards keep the full URL and are
    still accepted by the callback handler.
    """
    rowid = getattr(job, "rowid", None)
    return str(rowid) if rowid is not None else job.canonical_url


class TelegramNotifier:
    def __init__(
        self,
        token: str,
        chat_id: int,
        *,
        language: str = "en",
        request: Callable[..., Any] = request_json,
        timeout: float = 30.0,
    ) -> None:
        self._token = token
        self._chat_id = chat_id
        self._request = request
        self._timeout = timeout
        self.language = language

    def _t(self, key: str, **kwargs: object) -> str:
        return t(key, language=self.language, **kwargs)

    # -- public API --------------------------------------------------------

    def send_alert(self, alert: Alert) -> None:
        job = alert.job
        score = alert.score

        if score and score.score is not None:
            header = f"🎯 <b>{score.score}</b> · {_escape(job.title)}"
        else:
            header = f"🎯 {_escape(job.title)}"

        lines = [header, f"💰 {_escape(self._money(job))}"]
        client = self._client(job)
        if client:
            lines.append(f"👤 {_escape(client)}")

        if score is not None:
            for item in score.fits[:2]:
                lines.append(f"✅ {_escape(item)}")
            for item in score.risks[:1]:
                lines.append(f"⚠️ {_escape(item)}")
            if score.score is None:
                lines.append(f"ℹ️ {_escape(self._t('notify.simplified'))}")
        elif alert.signals:
            lines.append("✅ " + _escape("; ".join(alert.signals[:3])))

        text = "\n".join(lines)[:1000]
        buttons = [
            [{"text": self._t("notify.open_job"), "url": job.canonical_url}],
            [
                {
                    "text": self._t("notify.good"),
                    "callback_data": f"fb:up:{_callback_token(job)}",
                },
                {
                    "text": self._t("notify.bad"),
                    "callback_data": f"fb:down:{_callback_token(job)}",
                },
            ],
        ]
        self._send(text, buttons)

    def send_digest(self, alerts: list[Alert]) -> None:
        lines = [f"📬 <b>{self._t('notify.digest', count=len(alerts))}</b>"]
        buttons: list[list[dict[str, str]]] = []
        for index, alert in enumerate(alerts[:10], start=1):
            score = (
                alert.score.score
                if alert.score and alert.score.score is not None
                else "—"
            )
            lines.append(
                f"{index}. {score} · <a href=\"{alert.job.canonical_url}\">"
                f"{_escape(alert.job.title)}</a>"
            )
            buttons.append(
                [
                    {
                        "text": f"{self._t('notify.good')} {index}",
                        "callback_data": f"fb:up:{_callback_token(alert.job)}",
                    },
                    {
                        "text": f"{self._t('notify.bad')} {index}",
                        "callback_data": f"fb:down:{_callback_token(alert.job)}",
                    },
                ]
            )
        self._send("\n".join(lines)[:1000], buttons or None)

    def send_text(self, text: str) -> None:
        self._send(_escape(text)[:4000], None)

    # -- formatting --------------------------------------------------------

    def _money(self, job: Any) -> str:
        if job.budget_min_usd is None and job.budget_max_usd is None:
            return self._t("notify.budget_unknown")

        if job.job_type == "hourly":
            suffix = "/h"
        elif job.job_type == "fixed":
            suffix = f" {self._t('notify.fixed')}"
        else:
            suffix = ""

        if job.budget_min_usd is not None and job.budget_max_usd is not None:
            if job.budget_min_usd == job.budget_max_usd:
                return f"US$ {job.budget_min_usd:.0f}{suffix}"
            return f"US$ {job.budget_min_usd:.0f}–{job.budget_max_usd:.0f}{suffix}"

        value = job.budget_max_usd or job.budget_min_usd or 0
        return f"US$ {value:.0f}{suffix}"

    def _client(self, job: Any) -> str:
        parts: list[str] = []
        if job.client.payment_verified:
            parts.append(self._t("notify.payment_verified"))
        if job.client.rating is not None:
            parts.append(f"{job.client.rating:.1f}★")
        if job.client.total_spent_usd:
            parts.append(
                self._t("notify.spent", amount=job.client.total_spent_usd)
            )
        return " · ".join(parts)

    # -- transport ---------------------------------------------------------

    def _send(self, text: str, buttons: list[list[dict[str, str]]] | None) -> None:
        payload: dict[str, Any] = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        self._request(
            f"https://api.telegram.org/bot{self._token}/sendMessage",
            method="POST",
            payload=payload,
            timeout=self._timeout,
        )

    def get_me(self) -> dict[str, Any]:
        return self._request(
            f"https://api.telegram.org/bot{self._token}/getMe",
            method="GET",
            timeout=self._timeout,
        )

    def get_updates(self, offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        response = self._request(
            f"https://api.telegram.org/bot{self._token}/getUpdates",
            method="POST",
            payload=payload,
            timeout=timeout + 5,
        )
        return (response or {}).get("result", [])

    def answer_callback(self, callback_id: str, text: str) -> None:
        self._request(
            f"https://api.telegram.org/bot{self._token}/answerCallbackQuery",
            method="POST",
            payload={"callback_query_id": callback_id, "text": text},
            timeout=self._timeout,
        )
