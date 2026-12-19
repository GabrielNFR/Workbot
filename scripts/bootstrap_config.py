"""Emit the secret environment-variable names needed by a config.

Only names and labels are printed; no secret value is read or logged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from workbot.config import load_config  # noqa: E402


def main() -> int:
    settings = load_config(sys.argv[1])
    entries = []
    seen = set()

    def add(name: str, required: bool, label: str) -> None:
        name = str(name or "").strip()
        if not name or name in seen:
            return
        seen.add(name)
        entries.append({"name": name, "required": required, "label": label})

    if settings.imap is not None:
        add(settings.imap.password_env, True, "IMAP password")
    if settings.telegram is not None:
        add(settings.telegram.token_env, False, "Telegram token")
    if settings.llm.strategy != "off":
        for provider in settings.llm.providers:
            add(provider.api_key_env, False, provider.name or "LLM provider")

    print(json.dumps(entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
