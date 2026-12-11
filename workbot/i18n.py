"""Tiny message catalog with two locales and no external dependencies."""

from __future__ import annotations

from .locales import en, pt_br

DEFAULT_LANGUAGE = "en"
MESSAGES = {"en": en.MESSAGES, "pt-BR": pt_br.MESSAGES}
LANGUAGE_NAMES = {"en": "English", "pt-BR": "Brazilian Portuguese"}

_current = DEFAULT_LANGUAGE


def available() -> tuple[str, ...]:
    return tuple(MESSAGES)


def normalize_language(code: str | None) -> str | None:
    raw = (code or "").strip().lower().replace("_", "-")
    if raw in {"pt", "pt-br"}:
        return "pt-BR"
    if raw in {"en", "en-us", "en-gb"}:
        return "en"
    return None


def set_language(code: str | None) -> None:
    global _current
    _current = normalize_language(code) or DEFAULT_LANGUAGE


def get_language() -> str:
    return _current


def language_name(code: str | None = None) -> str:
    return LANGUAGE_NAMES.get(code or _current, LANGUAGE_NAMES[DEFAULT_LANGUAGE])


def t(key: str, language: str | None = None, **kwargs: object) -> str:
    table = MESSAGES.get(language or _current) or MESSAGES[DEFAULT_LANGUAGE]
    template = table.get(key)
    if template is None:
        template = MESSAGES[DEFAULT_LANGUAGE].get(key, key)
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template
