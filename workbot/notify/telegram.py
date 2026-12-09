"""Telegram delivery: alert cards, digests, and inline feedback buttons."""

from __future__ import annotations

import html
from typing import Any, Callable

from ..http import request_json
from .base import Alert


def _escape(text: str) -> str:
    return html.escape(text or "", quote=False)


def _money(job: Any) -> str:
    if job.budget_min_usd is None and job.budget_max_usd is None:
        return "budget não informado"
    kind = {"hourly": "/h", "fixed": " fixo"}.get(job.job_type or "", "")
    if job.budget_min_usd is not None and job.budget_max_usd is not None:
        if job.budget_min_usd == job.budget_max_usd:
            return f"US$ {job.budget_min_usd:.0f}{kind}"
        return f"US$ {job.budget_min_usd:.0f}–{job.budget_max_usd:.0f}{kind}"
    value = job.budget_max_usd or job.budget_min_usd or 0
    return f"US$ {value:.0f}{kind}"


def _client(job: Any) -> str:
    parts: list[str] = []
    if job.client.payment_verified:
        parts.append("pagamento verificado")
    if job.client.rating is not None:
        parts.append(f"{job.client.rating:.1f}★")
    if job.client.total_spent_usd:
        parts.append(f"US$ {job.client.total_spent_usd:,.0f} gastos")
    return " · ".join(parts)


class TelegramNotifier:
    def __init__(
        self,
        token: str,
        chat_id: int,
        *,
        request: Callable[..., Any] = request_json,
        timeout: float = 30.0,
    ) -> None:
        self._token = token
        self._chat_id = chat_id
        self._request = request
        self._timeout = timeout

    # -- public API --------------------------------------------------------

    def send_alert(self, alert: Alert) -> None:
        job = alert.job
        score = alert.score
        header = f"🎯 <b>{score.score}</b> · {_escape(job.title)}" if score and score.score is not None else f"🎯 {_escape(job.title)}"

        lines = [header, f"💰 {_escape(_money(job))}"]
        client = _client(job)
        if client:
            lines.append(f"👤 {_escape(client)}")

        if score is not None:
            for item in score.fits[:2]:
                lines.append(f"✅ {_escape(item)}")
            for item in score.risks[:1]:
                lines.append(f"⚠️ {_escape(item)}")
            if score.score is None:
                lines.append("ℹ️ análise simplificada (sem LLM)")
        elif alert.signals:
            lines.append("✅ " + _escape("; ".join(alert.signals[:3])))

        text = "\n".join(lines)[:1000]
        buttons = [
            [{"text": "Abrir vaga", "url": job.canonical_url}],
            [
                {"text": "👍 Boa", "callback_data": f"fb:up:{job.canonical_url}"},
                {"text": "👎 Ruim", "callback_data": f"fb:down:{job.canonical_url}"},
            ],
        ]
        self._send(text, buttons)

    def send_digest(self, alerts: list[Alert]) -> None:
        lines = [f"📬 <b>{len(alerts)}</b> vaga(s) para revisar"]
        for index, alert in enumerate(alerts[:10], start=1):
            score = alert.score.score if alert.score and alert.score.score is not None else "—"
            lines.append(
                f"{index}. {score} · <a href=\"{alert.job.canonical_url}\">"
                f"{_escape(alert.job.title)}</a>"
            )
        self._send("\n".join(lines)[:1000], None)

    def send_text(self, text: str) -> None:
        self._send(_escape(text)[:4000], None)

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
        payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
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
