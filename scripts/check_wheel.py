"""Smoke-test the built wheel in an isolated environment outside the checkout."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import venv
from pathlib import Path
from zipfile import ZipFile

from workbot import __version__


def main() -> None:
    wheel, = Path("dist").glob("workbot-*-py3-none-any.whl")
    with ZipFile(wheel) as archive:
        names = set(archive.namelist())
    expected = {
        "workbot/examples/config.example.toml",
        "workbot/examples/profile.example.toml",
        "workbot/examples/sample_alert.eml",
        "workbot/locales/en.py",
        "workbot/locales/pt_br.py",
    }
    assert expected <= names, expected - names
    forbidden = {"config.toml", "profile.toml", "tests", ".workbot"}
    assert not any(forbidden.intersection(Path(name).parts) for name in names)

    with tempfile.TemporaryDirectory(prefix="workbot-wheel-") as td:
        root = Path(td)
        environment = root / "venv"
        venv.EnvBuilder().create(environment)
        scripts = environment / ("Scripts" if sys.platform == "win32" else "bin")
        python = scripts / ("python.exe" if sys.platform == "win32" else "python")
        entry = scripts / ("workbot.exe" if sys.platform == "win32" else "workbot")
        subprocess.run(
            ["uv", "pip", "install", "--python", str(python), "--no-deps",
             "--offline", str(wheel.resolve())],
            cwd=root, check=True,
        )
        version = subprocess.check_output([str(entry), "version"], cwd=root, text=True)
        assert version.strip() == f"workbot {__version__}", version
        subprocess.run([str(entry), "fake-run"], cwd=root, check=True)
        version = subprocess.check_output(
            ["uvx", "--from", str(Path.cwd()), "--offline", "workbot", "version"],
            cwd=root, text=True,
        )
        assert version.strip() == f"workbot {__version__}", version


if __name__ == "__main__":
    main()
