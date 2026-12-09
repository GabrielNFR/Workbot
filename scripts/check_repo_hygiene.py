#!/usr/bin/env python
"""Fail the build if runtime artifacts or secrets are committed."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_TRACKED = re.compile(
    r"(^|/)(config\.toml|profile\.toml|samples/|.*\.db|.*\.db-wal|.*\.db-shm|.*\.log|backups/)"
)
SECRET_PATTERNS = {
    "openai/deepseek key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "openrouter key": re.compile(r"\bsk-or-[A-Za-z0-9_-]{20,}"),
    "telegram bot token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}"),
    "google api key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    "generic bearer": re.compile(r"Authorization\s*[:=]\s*['\"]Bearer\s+[A-Za-z0-9._-]{20,}"),
}
MAX_BYTES = 512 * 1024


def tracked_files() -> list[str]:
    output = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True)
    return [line.strip() for line in output.splitlines() if line.strip()]


def main() -> int:
    problems: list[str] = []
    try:
        files = tracked_files()
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"nao consegui listar arquivos do git: {exc}", file=sys.stderr)
        return 2

    for name in files:
        if FORBIDDEN_TRACKED.search(name):
            problems.append(f"artefato versionado: {name}")

        path = ROOT / name
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                problems.append(f"possivel segredo ({label}) em {name}")

    for problem in problems:
        print(f"ERRO: {problem}", file=sys.stderr)

    if problems:
        return 1
    print(f"higiene ok: {len(files)} arquivos versionados, nenhum segredo aparente")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
