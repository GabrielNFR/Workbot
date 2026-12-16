"""Interactive setup wizard for config.toml and profile.toml."""

from __future__ import annotations

import json
import math
import os
import string
import sys
import tempfile
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .config import ConfigError, load_config
from .i18n import normalize_language, set_language, t
from .profile import ProfileError, load_profile

IMAP_PASSWORD_ENV = "WORKBOT_IMAP_PASSWORD"
TELEGRAM_TOKEN_ENV = "WORKBOT_TELEGRAM_TOKEN"
LLM_KEY_ENVS = ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY")


class InitError(RuntimeError):
    exit_code = 2


class InitWriteError(InitError):
    exit_code = 1


@dataclass
class InitValues:
    language: str = "en"
    imap_user: str = ""
    mailbox: str = "INBOX"
    chat_id: int | None = None
    dry_run: bool = True
    headline: str = ""
    summary: str = ""
    hourly_min_usd: float = 20.0
    fixed_min_usd: float = 100.0
    core: list[str] = field(default_factory=list)
    strong: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    dealbreakers: list[str] = field(default_factory=list)


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_array(values: list[str]) -> str:
    return "[" + ", ".join(_toml_string(item) for item in values) + "]"


def _toml_bool(value: bool) -> str:
    return "true" if value else "false"


def _template(name: str) -> string.Template:
    text = (
        resources.files("workbot")
        .joinpath("templates")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    return string.Template(text)


def _telegram_block(chat_id: int | None) -> str:
    if chat_id is None:
        return (
            "# Uncomment after creating the bot with @BotFather and sending it /start.\n"
            "# [telegram]\n"
            f'# token_env = "{TELEGRAM_TOKEN_ENV}"\n'
            "# chat_id = 0\n"
            "# allowed_chat_ids = []"
        )
    return (
        "[telegram]\n"
        f'token_env = "{TELEGRAM_TOKEN_ENV}"\n'
        f"chat_id = {chat_id}\n"
        "allowed_chat_ids = []"
    )


def render_config(values: InitValues) -> str:
    return _template("config_template.tmpl").substitute(
        language=_toml_string(values.language),
        imap_user=_toml_string(values.imap_user),
        mailbox=_toml_string(values.mailbox),
        dry_run=_toml_bool(values.dry_run),
        telegram_block=_telegram_block(values.chat_id),
    )


def render_profile(values: InitValues) -> str:
    return _template("profile_template.tmpl").substitute(
        headline=_toml_string(values.headline),
        summary=_toml_string(values.summary),
        hourly_min_usd=str(float(values.hourly_min_usd)),
        fixed_min_usd=str(float(values.fixed_min_usd)),
        core=_toml_array(values.core),
        strong=_toml_array(values.strong),
        avoid=_toml_array(values.avoid),
        dealbreakers=_toml_array(values.dealbreakers),
    )


def write_init_files(
    config_path: str | Path,
    profile_path: str | Path,
    values: InitValues,
    *,
    force: bool = False,
) -> tuple[Path, Path]:
    config_path = Path(config_path)
    profile_path = Path(profile_path)
    existing = [str(path) for path in (config_path, profile_path) if path.exists()]
    if existing and not force:
        raise InitError(t("init.exists", paths=", ".join(existing)))

    config_text = render_config(values)
    profile_text = render_profile(values)
    temp_paths: list[Path] = []
    backups: dict[Path, bytes | None] = {}
    replaced: list[Path] = []

    try:
        for target, content in (
            (config_path, config_text),
            (profile_path, profile_text),
        ):
            target.parent.mkdir(parents=True, exist_ok=True)
            backups[target] = target.read_bytes() if target.exists() else None
            fd, temp_name = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
            )
            temp_path = Path(temp_name)
            temp_paths.append(temp_path)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)

        temp_config, temp_profile = temp_paths
        try:
            load_config(temp_config)
            load_profile(temp_profile)
        except (ConfigError, ProfileError) as exc:
            raise InitError(t("init.validation_failed", error=exc)) from None

        for temp_path, target in (
            (temp_config, config_path),
            (temp_profile, profile_path),
        ):
            temp_path.replace(target)
            replaced.append(target)
    except InitError:
        raise
    except OSError as exc:
        for target in reversed(replaced):
            previous = backups.get(target)
            try:
                if previous is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(previous)
            except OSError:
                pass
        raise InitWriteError(t("init.write_failed", error=exc)) from None
    finally:
        for temp_path in temp_paths:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    return config_path, profile_path


def _ask_language(default: str) -> str:
    default_language = normalize_language(default) or "en"
    while True:
        raw = input(t("init.language_prompt", default=default_language))
        selected = (
            default_language if not raw.strip() else normalize_language(raw)
        )
        if selected:
            set_language(selected)
            return selected
        print(t("init.language_invalid"))


def _ask_required(prompt: str, error: str) -> str:
    while True:
        value = input(prompt).strip()
        if value:
            return value
        print(error)


def _ask_mailbox() -> str:
    value = input(t("init.mailbox_prompt", default="INBOX")).strip()
    return value or "INBOX"


def _ask_chat_id() -> int | None:
    while True:
        raw = input(t("init.chat_id_prompt")).strip()
        if not raw:
            return None
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value > 0:
            return value
        print(t("init.chat_id_invalid"))


def _ask_bool(prompt: str, default: bool) -> bool:
    while True:
        raw = input(prompt).strip().casefold()
        if not raw:
            return default
        if raw in {"y", "yes", "true", "1", "s", "sim"}:
            return True
        if raw in {"n", "no", "false", "0", "nao", "não"}:
            return False
        print(t("init.boolean_invalid"))


def _ask_number(prompt: str, default: float) -> float:
    while True:
        raw = input(prompt).strip()
        if not raw:
            return default
        try:
            value = float(raw.replace(",", "."))
        except ValueError:
            value = -1.0
        if math.isfinite(value) and value >= 0:
            return value
        print(t("init.number_invalid"))


def _ask_list(field_key: str, *, required: bool) -> list[str]:
    field_name = t(field_key)
    while True:
        print(t("init.list_header", field=field_name))
        items: list[str] = []
        while True:
            line = input("> ")
            if line == "":
                break
            item = line.strip()
            if item:
                items.append(item)
        if items or not required:
            return items
        print(t("init.list_required", field=field_name))


def ask_values(default_language: str = "en") -> InitValues:
    language = _ask_language(default_language)
    imap_user = _ask_required(
        t("init.imap_user_prompt"), t("init.imap_user_required")
    )
    mailbox = _ask_mailbox()
    chat_id = _ask_chat_id()
    dry_run = _ask_bool(t("init.dry_run_prompt"), True)
    headline = input(t("init.headline_prompt")).strip()
    summary = input(t("init.summary_prompt")).strip()
    hourly = _ask_number(t("init.hourly_prompt", default="20"), 20.0)
    fixed = _ask_number(t("init.fixed_prompt", default="100"), 100.0)
    core = _ask_list("init.field_core", required=True)
    strong = _ask_list("init.field_strong", required=False)
    avoid = _ask_list("init.field_avoid", required=False)
    dealbreakers = _ask_list("init.field_dealbreakers", required=False)

    return InitValues(
        language=language,
        imap_user=imap_user,
        mailbox=mailbox,
        chat_id=chat_id,
        dry_run=dry_run,
        headline=headline,
        summary=summary,
        hourly_min_usd=hourly,
        fixed_min_usd=fixed,
        core=core,
        strong=strong,
        avoid=avoid,
        dealbreakers=dealbreakers,
    )


def run_init(
    config_path: str | Path,
    profile_path: str | Path,
    *,
    force: bool = False,
    default_language: str = "en",
) -> int:
    config_path = Path(config_path)
    profile_path = Path(profile_path)
    existing = [str(path) for path in (config_path, profile_path) if path.exists()]
    if existing and not force:
        print(t("init.exists", paths=", ".join(existing)), file=sys.stderr)
        return 2

    try:
        values = ask_values(default_language)
    except (EOFError, KeyboardInterrupt):
        print()
        print(t("init.cancelled"), file=sys.stderr)
        return 2

    try:
        write_init_files(config_path, profile_path, values, force=force)
    except InitError as exc:
        print(str(exc), file=sys.stderr)
        return exc.exit_code

    print(t("init.done", config=config_path, profile=profile_path))
    if not values.dry_run and values.chat_id is None:
        print(t("init.telegram_warning"))
    print(t("init.secrets_header"))
    print(t("init.secret_imap", env=IMAP_PASSWORD_ENV))
    if values.chat_id is not None:
        print(t("init.secret_telegram", env=TELEGRAM_TOKEN_ENV))
    for env_name in LLM_KEY_ENVS:
        print(t("init.secret_llm", env=env_name))
    print(t("init.next_header"))
    print(t("init.next_config", config=config_path, profile=profile_path))
    print(t("init.next_selftest", config=config_path, profile=profile_path))
    print(t("init.next_backfill", config=config_path, profile=profile_path))
    print(t("init.next_run", config=config_path, profile=profile_path))
    return 0
