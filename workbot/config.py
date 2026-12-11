"""Configuration loading and validation (TOML, standard library only)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


from .i18n import available, normalize_language, set_language, t

PROJECT_ROOT = Path(__file__).resolve().parent.parent

STRATEGIES = {"free_then_paid", "free_only", "paid_only", "off"}
UNKNOWN_BUDGET_POLICIES = {"allow", "reject"}


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid."""


def default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), ".local", "share"
    )
    return Path(base) / "WorkBot"


def resolve_secret(env_name: str) -> str | None:
    if not env_name:
        return None
    return os.environ.get(env_name) or None


@dataclass(frozen=True)
class ImapSettings:
    host: str = "imap.gmail.com"
    port: int = 993
    user: str = ""
    password_env: str = "WORKBOT_IMAP_PASSWORD"
    mailbox: str = "INBOX"
    sender_contains: str = "upwork.com"
    subject_contains: str = ""
    initial_lookback_days: int = 2


@dataclass(frozen=True)
class TelegramSettings:
    token_env: str = "WORKBOT_TELEGRAM_TOKEN"
    chat_id: int = 0
    allowed_chat_ids: tuple[int, ...] = ()

    def allowed(self, chat_id: int) -> bool:
        return chat_id == self.chat_id or chat_id in self.allowed_chat_ids


@dataclass(frozen=True)
class ProviderSettings:
    name: str
    base_url: str
    model: str
    api_key_env: str


@dataclass(frozen=True)
class LlmSettings:
    strategy: str = "free_then_paid"
    max_jobs_per_call: int = 8
    timeout_s: int = 45
    providers: tuple[ProviderSettings, ...] = ()


@dataclass(frozen=True)
class NotifySettings:
    alert_min: int = 72
    digest_min: int = 55
    max_per_hour: int = 6
    burst_window_min: int = 10
    burst_count: int = 3
    digest_delay_min: int = 15
    dry_run: bool = True


@dataclass(frozen=True)
class GatesSettings:
    require_payment_verified: bool = True
    max_proposals: int = 15
    max_job_age_hours: int = 12
    unknown_budget: str = "allow"


@dataclass(frozen=True)
class AppSettings:
    data_dir: Path
    poll_seconds: int = 120
    log_level: str = "INFO"
    language: str = "en"
    imap: ImapSettings | None = None
    telegram: TelegramSettings | None = None
    llm: LlmSettings = field(default_factory=LlmSettings)
    notify: NotifySettings = field(default_factory=NotifySettings)
    gates: GatesSettings = field(default_factory=GatesSettings)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "workbot.db"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "workbot.log"


def _errors(errors: list[str]) -> None:
    if errors:
        raise ConfigError(t("config.invalid") + "\n- " + "\n- ".join(errors))


def _load_imap(data: dict[str, Any]) -> ImapSettings | None:
    if not data:
        return None
    return ImapSettings(
        host=str(data.get("host", "imap.gmail.com")),
        port=int(data.get("port", 993)),
        user=str(data.get("user", "")),
        password_env=str(data.get("password_env", "WORKBOT_IMAP_PASSWORD")),
        mailbox=str(data.get("mailbox", "INBOX")),
        sender_contains=str(data.get("sender_contains", "upwork.com")),
        subject_contains=str(data.get("subject_contains", "")),
        initial_lookback_days=int(data.get("initial_lookback_days", 2)),
    )


def _load_telegram(data: dict[str, Any]) -> TelegramSettings | None:
    if not data:
        return None
    chat_id = int(data.get("chat_id", 0) or 0)
    allowed = tuple(int(value) for value in data.get("allowed_chat_ids", []) or [])
    return TelegramSettings(
        token_env=str(data.get("token_env", "WORKBOT_TELEGRAM_TOKEN")),
        chat_id=chat_id,
        allowed_chat_ids=allowed,
    )


def _load_llm(data: dict[str, Any]) -> LlmSettings:
    providers = tuple(
        ProviderSettings(
            name=str(item.get("name", "")),
            base_url=str(item.get("base_url", "")).rstrip("/"),
            model=str(item.get("model", "")),
            api_key_env=str(item.get("api_key_env", "")),
        )
        for item in data.get("providers", []) or []
    )
    return LlmSettings(
        strategy=str(data.get("strategy", "free_then_paid")),
        max_jobs_per_call=int(data.get("max_jobs_per_call", 8)),
        timeout_s=int(data.get("timeout_s", 45)),
        providers=providers,
    )


def load_config(path: str | Path | None = None, *, require_imap: bool = False) -> AppSettings:
    config_path = Path(path or os.environ.get("WORKBOT_CONFIG") or "config.toml")
    if not config_path.exists():
        raise ConfigError(t("config.missing", path=config_path))

    with config_path.open("rb") as handle:
        raw = tomllib.load(handle)

    app = raw.get("app", {}) or {}
    language = normalize_language(str(app.get("language", "en")))
    if language is None:
        set_language("en")
        raise ConfigError(
            t("config.language", values=", ".join(available()))
        )
    set_language(language)

    data_dir_raw = str(app.get("data_dir", "") or "")
    if data_dir_raw:
        data_dir = Path(data_dir_raw).expanduser()
        if not data_dir.is_absolute():
            data_dir = PROJECT_ROOT / data_dir
    else:
        data_dir = default_data_dir()

    settings = AppSettings(
        data_dir=data_dir,
        poll_seconds=int(app.get("poll_seconds", 120)),
        log_level=str(app.get("log_level", "INFO")).upper(),
        language=language,
        imap=_load_imap(raw.get("imap", {}) or {}),
        telegram=_load_telegram(raw.get("telegram", {}) or {}),
        llm=_load_llm(raw.get("llm", {}) or {}),
        notify=NotifySettings(
            **{
                key: (raw.get("notify", {}) or {}).get(key, default)
                for key, default in {
                    "alert_min": 72,
                    "digest_min": 55,
                    "max_per_hour": 6,
                    "burst_window_min": 10,
                    "burst_count": 3,
                    "digest_delay_min": 15,
                    "dry_run": True,
                }.items()
            }
        ),
        gates=GatesSettings(
            **{
                key: (raw.get("gates", {}) or {}).get(key, default)
                for key, default in {
                    "require_payment_verified": True,
                    "max_proposals": 15,
                    "max_job_age_hours": 12,
                    "unknown_budget": "allow",
                }.items()
            }
        ),
    )
    validate_config(settings, require_imap=require_imap)
    return settings


def validate_config(settings: AppSettings, *, require_imap: bool = False) -> None:
    errors: list[str] = []

    if settings.poll_seconds < 30:
        errors.append(t("config.poll"))
    if settings.notify.alert_min < 0 or settings.notify.alert_min > 100:
        errors.append(t("config.alert_range"))
    if settings.notify.digest_min > settings.notify.alert_min:
        errors.append(t("config.digest_gt"))
    if settings.notify.max_per_hour < 1:
        errors.append(t("config.max_per_hour"))
    if settings.notify.digest_delay_min < 1:
        errors.append(t("config.digest_delay"))
    if settings.gates.max_job_age_hours < 1:
        errors.append(t("config.max_age"))
    if settings.gates.unknown_budget not in UNKNOWN_BUDGET_POLICIES:
        errors.append(
            t("config.unknown_budget", values=sorted(UNKNOWN_BUDGET_POLICIES))
        )

    if require_imap:
        if settings.imap is None:
            errors.append(t("config.imap_required"))
        elif not settings.imap.user:
            errors.append(t("config.imap_user"))
        elif not resolve_secret(settings.imap.password_env):
            errors.append(
                t("config.imap_password", env=settings.imap.password_env)
            )

    if settings.llm.strategy not in STRATEGIES:
        errors.append(t("config.strategy", values=sorted(STRATEGIES)))
    if settings.llm.strategy != "off":
        if not settings.llm.providers:
            errors.append(t("config.providers"))
        for provider in settings.llm.providers:
            if not provider.name or not provider.base_url or not provider.model:
                errors.append(t("config.provider_fields"))
            if not provider.api_key_env:
                errors.append(t("config.provider_key", name=provider.name))

    if settings.telegram is not None and settings.telegram.chat_id <= 0:
        errors.append(t("config.telegram_chat"))

    _errors(errors)
