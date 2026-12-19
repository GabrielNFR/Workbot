"""Runtime parity for the installed Windows command.

The clone launcher reads the user environment and a CA bundle every time it
runs. The installed console entry point bypasses PowerShell, so it performs
the same best-effort hydration in Python. Nothing is logged or printed.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, MutableMapping

SECRET_ENV_NAMES = (
    "WORKBOT_IMAP_PASSWORD",
    "WORKBOT_TELEGRAM_TOKEN",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
)

CONFIG_ENV_NAMES = (
    "WORKBOT_CONFIG",
    "WORKBOT_PROFILE",
)

RUNTIME_ENV_NAMES = SECRET_ENV_NAMES + CONFIG_ENV_NAMES

CA_BUNDLE_CANDIDATES = (
    r"C:\msys64\etc\pki\ca-trust\extracted\pem\tls-ca-bundle.pem",
    r"C:\Program Files\Git\mingw64\etc\ssl\certs\ca-bundle.crt",
    r"C:\msys64\usr\ssl\certs\ca-bundle.crt",
)


def _read_windows_user_env(name: str) -> str | None:
    try:
        import winreg
    except ImportError:  # pragma: no cover - Windows-only module
        return None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment")
        try:
            value, kind = winreg.QueryValueEx(key, name)
        finally:
            winreg.CloseKey(key)
    except OSError:
        return None
    if not isinstance(value, str):
        return None
    if kind == winreg.REG_EXPAND_SZ:
        value = os.path.expandvars(value)
    return value


def hydrate_runtime(
    environ: MutableMapping[str, str] | None = None,
    *,
    read_user_env: Callable[[str], str | None] | None = None,
    exists: Callable[[str], bool] | None = None,
    platform: str | None = None,
) -> None:
    """Fill missing runtime variables on Windows; never overwrite the process."""
    env = os.environ if environ is None else environ
    if (sys.platform if platform is None else platform) != "win32":
        return
    reader = _read_windows_user_env if read_user_env is None else read_user_env
    path_exists = os.path.exists if exists is None else exists

    for name in RUNTIME_ENV_NAMES:
        if env.get(name):
            continue
        value = reader(name)
        if value:
            env[name] = value

    if not env.get("SSL_CERT_FILE"):
        for candidate in CA_BUNDLE_CANDIDATES:
            if path_exists(candidate):
                env["SSL_CERT_FILE"] = candidate
                break


def prepare_runtime() -> None:
    hydrate_runtime()
