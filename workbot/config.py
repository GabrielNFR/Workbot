"""Configuration loading and validation (TOML, standard library only)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


from .i18n import available, normalize_language, set_language, t

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUNNING_FROM_CHECKOUT = (PROJECT_ROOT / "config.example.toml").is_file()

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
    min_score: int = 55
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


def _typed(value: Any, expected: type, field: str) -> Any:
    if type(value) is not expected:
        _errors([t("config.type_" + expected.__name__, field=field)])
    return value


def _load_imap(data: dict[str, Any]) -> ImapSettings | None:
    if not data:
        return None
    return ImapSettings(
        host=str(data.get("host", "imap.gmail.com")),
        port=_typed(data.get("port", 993), int, "imap.port"),
        user=str(data.get("user", "")),
        password_env=str(data.get("password_env", "WORKBOT_IMAP_PASSWORD")),
        mailbox=str(data.get("mailbox", "INBOX")),
        sender_contains=str(data.get("sender_contains", "upwork.com")),
        subject_contains=str(data.get("subject_contains", "")),
        initial_lookback_days=_typed(data.get("initial_lookback_days", 2), int, "imap.initial_lookback_days"),
    )


def _load_telegram(data: dict[str, Any]) -> TelegramSettings | None:
    if not data:
        return None
    chat_id = _typed(data.get("chat_id", 0), int, "telegram.chat_id")
    allowed_ids = _typed(data.get("allowed_chat_ids", []), list, "telegram.allowed_chat_ids")
    allowed = tuple(_typed(value, int, "telegram.allowed_chat_ids") for value in allowed_ids)
    return TelegramSettings(
        token_env=_typed(data.get("token_env", "WORKBOT_TELEGRAM_TOKEN"), str, "telegram.token_env"),
        chat_id=chat_id,
        allowed_chat_ids=allowed,
    )


def _load_llm(data: dict[str, Any]) -> LlmSettings:
    providers = []
    for entry in _typed(data.get("providers", []), list, "llm.providers"):
        item = _typed(entry, dict, "llm.providers entry")
        providers.append(ProviderSettings(
            name=str(item.get("name", "")),
            base_url=str(item.get("base_url", "")).rstrip("/"),
            model=str(item.get("model", "")),
            api_key_env=str(item.get("api_key_env", "")),
        ))
    return LlmSettings(
        strategy=str(data.get("strategy", "free_then_paid")),
        max_jobs_per_call=_typed(data.get("max_jobs_per_call", 8), int, "llm.max_jobs_per_call"),
        timeout_s=_typed(data.get("timeout_s", 45), int, "llm.timeout_s"),
        providers=tuple(providers),
    )


def load_config(
    path: str | Path | None = None,
    *,
    require_imap: bool = False,
    require_telegram: bool = False,
) -> AppSettings:
    config_path = Path(path or os.environ.get("WORKBOT_CONFIG") or "config.toml")
    if not config_path.exists():
        raise ConfigError(t("config.missing", path=config_path))

    try:
        with config_path.open("rb") as handle:
            raw = tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(t("config.toml", path=config_path, error=str(exc))) from None

    def section(name: str) -> dict[str, Any]:
        return _typed(raw.get(name, {}), dict, name)

    app = section("app")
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
            base_dir = PROJECT_ROOT if RUNNING_FROM_CHECKOUT else config_path.resolve().parent
            data_dir = base_dir / data_dir
    else:
        data_dir = default_data_dir()

    notify = section("notify")
    gates = section("gates")
    settings = AppSettings(
        data_dir=data_dir,
        poll_seconds=_typed(app.get("poll_seconds", 120), int, "app.poll_seconds"),
        log_level=str(app.get("log_level", "INFO")).upper(),
        language=language,
        imap=_load_imap(section("imap")),
        telegram=_load_telegram(section("telegram")),
        llm=_load_llm(section("llm")),
        notify=NotifySettings(
            **{
                key: _typed(notify.get(key, default), type(default), f"notify.{key}")
                for key, default in {
                    "alert_min": 72,
                    "digest_min": 55,
                    "min_score": 55,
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
                key: _typed(gates.get(key, default), type(default), f"gates.{key}")
                for key, default in {
                    "require_payment_verified": True,
                    "max_proposals": 15,
                    "max_job_age_hours": 12,
                    "unknown_budget": "allow",
                }.items()
            }
        ),
    )
    validate_config(settings, require_imap=require_imap, require_telegram=require_telegram)
    return settings


def telegram_delivery_token(settings: AppSettings) -> str:
    """Validate the local delivery configuration without calling Telegram."""
    telegram = settings.telegram
    if telegram is None:
        raise ConfigError(t("config.telegram_required"))
    if telegram.chat_id <= 0:
        raise ConfigError(t("config.telegram_chat"))
    token = resolve_secret(telegram.token_env)
    if not token or not token.strip():
        raise ConfigError(t("config.telegram_token"))
    return token.strip()


def validate_config(
    settings: AppSettings,
    *,
    require_imap: bool = False,
    require_telegram: bool = False,
) -> None:
    errors: list[str] = []

    if settings.poll_seconds < 30:
        errors.append(t("config.poll"))
    if settings.notify.alert_min < 0 or settings.notify.alert_min > 100:
        errors.append(t("config.alert_range"))
    if not 0 <= settings.notify.digest_min <= 100:
        errors.append(t("config.digest_range"))
    if settings.notify.digest_min > settings.notify.alert_min:
        errors.append(t("config.digest_gt"))
    if not 0 <= settings.notify.min_score <= 100:
        errors.append(t("config.min_score_range"))
    if settings.notify.max_per_hour < 1:
        errors.append(t("config.max_per_hour"))
    if settings.notify.digest_delay_min < 1:
        errors.append(t("config.digest_delay"))
    for field, value in (
        ("notify.burst_window_min", settings.notify.burst_window_min),
        ("notify.burst_count", settings.notify.burst_count),
        ("llm.max_jobs_per_call", settings.llm.max_jobs_per_call),
        ("llm.timeout_s", settings.llm.timeout_s),
    ):
        if value < 1:
            errors.append(t("config.positive", field=field))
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

    if require_telegram and not settings.notify.dry_run:
        try:
            telegram_delivery_token(settings)
        except ConfigError as exc:
            errors.append(str(exc))
    elif settings.notify.dry_run and settings.telegram is not None and settings.telegram.chat_id <= 0:
        errors.append(t("config.telegram_chat"))

    _errors(errors)
