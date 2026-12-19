# Windows and Linux

[English](platforms.md) | [Português](platforms.pt-BR.md)

Step-by-step guides: [Windows quickstart](quickstart-windows.md) and
[Linux quickstart](quickstart-linux.md).

WorkBot is pure Python and runs on both. The differences are operational, not
behavioral: how the daemon starts, where files live, how secrets are set and
how the process is stopped.

## Quick matrix

| Topic | Windows | Linux |
|---|---|---|
| Install | `uv tool install .`; clone launcher remains | `uv tool install .`; `python3 -m workbot` remains |
| Launcher | `workbot` (installed) or `scripts\workbot.cmd` | `workbot` (installed) or `python3 -m workbot <command>` |
| Setup | `scripts\bootstrap.cmd` prompts init, secrets and validation; registers `WORKBOT_CONFIG`/`WORKBOT_PROFILE` | copy/init config, set secrets, validate |
| Interpreter | shared resolver: `WORKBOT_PYTHON`, msys, `py -3`, `python` | distro `python3` (3.11+) |
| Default data dir | `%LOCALAPPDATA%\WorkBot` | `~/.local/share/WorkBot` |
| Secrets | bootstrap hidden prompt writes HKCU after confirmation; installed command hydrates HKCU; `setx` alternative | `export NAME=value` in `~/.profile` |
| Autostart | Startup folder (`install-autostart.ps1`) or Task Scheduler | systemd user unit (`scripts/workbot.service`) |
| Hidden process | `.vbs` -> hidden `powershell` -> python | systemd service |
| Stop | `.\scripts\workbot.cmd stop` sends SIGTERM, which Windows turns into TerminateProcess | `python3 -m workbot stop` or `systemctl --user stop` sends SIGTERM |
| Lock file | `msvcrt.locking` plus `daemon.pid` | `flock` plus `daemon.pid` |
| CA bundle | installed command and launcher set `SSL_CERT_FILE` from msys/Git when needed | system CA store, no extra step |
| Logs | `.workbot\workbot.log` | `.workbot/workbot.log` |
| Deploy script | `scripts\deploy.ps1` | manual `git pull` and service restart |
| CI | `windows-latest` tests and bootstrap checks | `ubuntu-latest` tests and wheel job |

## Secrets

Windows:

`scripts\bootstrap.cmd` prompts for the secret values with hidden input, asks
for confirmation, and writes them to the user registry. The manual equivalent:

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
```

`setx` writes to the user registry. Only terminals opened afterwards see the
value. `scripts\workbot.cmd` and the installed `workbot` command read the
registry on every run, so it works even from an old terminal. The bootstrap
also registers absolute `WORKBOT_CONFIG` and `WORKBOT_PROFILE` paths, so the
installed command works from any directory.

Linux:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
export WORKBOT_TELEGRAM_TOKEN="123456:ABC..."
export OPENROUTER_API_KEY="sk-or-..."
```

Put those lines in `~/.profile` (or `~/.bashrc`) to persist. For systemd, an
`EnvironmentFile` with mode `600` keeps the same variables out of the shell.
To run the installed command outside the clone, set `WORKBOT_CONFIG` and
`WORKBOT_PROFILE` or pass `--config`/`--profile`.

## Autostart

Windows uses the Startup folder, no admin required:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

`install-task.ps1` is the alternative when Task Scheduler permissions exist.

Linux uses a systemd user unit. A template lives in `scripts/workbot.service`:

```ini
[Unit]
Description=WorkBot daemon
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/WorkBot
ExecStart=/usr/bin/python3 -m workbot daemon
Restart=on-failure
RestartSec=30
EnvironmentFile=-%h/.config/workbot/env

[Install]
WantedBy=default.target
```

Install:

```bash
mkdir -p ~/.config/systemd/user
cp scripts/workbot.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now workbot
loginctl enable-linger "$USER"   # start at boot without logging in
```

Logs go to the journal and to `.workbot/workbot.log`:

```bash
journalctl --user -u workbot -f
```

## Stopping and restarting

Both platforms:

```bash
python3 -m workbot stop        # Windows: python -m workbot stop via the launcher
```

On Linux, `systemctl --user stop workbot` and `systemctl --user restart workbot`
are equivalent for the service.

On Windows the SIGTERM is mapped to a hard process termination, so the daemon
cannot run cleanup code. The lock is released by the OS and `stop` removes the
stale `daemon.pid`. On Linux the default SIGTERM also terminates the process;
the service manager handles restart. In both cases the lock prevents a second
instance and the next start overwrites the PID file.

## Paths

`app.data_dir` empty resolves to the platform default shown above. A relative
path resolves against the directory containing the selected config file, so
with `config.toml` at the repository root `.workbot` means inside the
repository.

`config.toml` and `profile.toml` are not versioned. On Linux, keep the data dir
private:

```bash
chmod 700 .workbot
```

## Signals and sleep

- Windows sleep suspends the process. On wake the daemon polls immediately;
  IMAP delivers what was missed.
- Linux suspend behaves the same; systemd restarts the service on failure.
- Neither platform loses e-mail while the machine is off: the IMAP cursor
  resumes from the last UID.

## Shell examples

Windows PowerShell:

```powershell
cd $env:USERPROFILE\WorkBot
.\scripts\workbot.cmd selftest
.\scripts\workbot.cmd reparse --rescore
```

Linux:

```bash
cd ~/WorkBot
python3 -m workbot selftest
python3 -m workbot reparse --rescore
```

## What is the same

Rules, scoring, dispatch, Telegram, SQLite schema, i18n, parser and tests are
identical. The CI suite runs on `ubuntu-latest` and `windows-latest`, so a
change that breaks one platform fails the build.
