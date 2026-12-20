"""Emit the secret environment-variable names needed by a config.

Only names and labels are printed; no secret value is read or logged.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from workbot.config import load_config  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="path to config.toml")
    parser.add_argument(
        "--lines",
        action="store_true",
        help="print name<TAB>required<TAB>label instead of JSON",
    )
    args = parser.parse_args(argv)
    settings = load_config(args.config)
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

    if args.lines:
        for entry in entries:
            label = str(entry["label"]).replace("\t", " ").replace("\n", " ")
            required = "true" if entry["required"] else "false"
            # CodeQL false positive: this is the env-var name, not its value.
            # codeql[py/clear-text-logging-sensitive-data]
            print(f"{entry['name']}\t{required}\t{label}")
    else:
        print(json.dumps(entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
