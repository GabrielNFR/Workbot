# Windows quickstart

[English](quickstart-windows.md) | [Português](quickstart-windows.pt-BR.md)

From zero to a running daemon on Windows 10/11. Every command runs in
**PowerShell**, from the project root.

## 1. Requirements

- Python 3.11+ (msys2 Python or python.org both work).
- Git for Windows.
- Gmail account with 2-Step Verification, or another IMAP provider.
- Telegram account and a bot token.

## 2. Get the project

```powershell
cd $env:USERPROFILE
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
```

## 3. Create the app password and the bot

Gmail: enable 2-Step Verification, then create an app password at
<https://myaccount.google.com/apppasswords>. Copy the 16 characters.

The Upwork side, including alert preferences and the Gmail filter, is covered in
[setup-upwork-gmail.md](setup-upwork-gmail.md).

Telegram: talk to [@BotFather](https://t.me/BotFather), send `/newbot`, keep the
token, open the bot and press Start. Get your numeric id with
[@userinfobot](https://t.me/userinfobot).

## 4. Run the bootstrap

```powershell
.\scripts\bootstrap.cmd
```

The bootstrap detects Python 3.11+ (`WORKBOT_PYTHON`, msys, `py -3` or
`python`), runs `workbot init` when `config.toml` and `profile.toml` do not
exist, and prompts for the secrets with hidden input. It shows only the
environment variable names and asks for confirmation before writing values to
the user registry. It then runs `config-check --imap` and `selftest`, and offers
`backfill` and autostart.

Existing config/profile files are not overwritten. For a non-interactive
sanity check (used by CI) run `.\scripts\bootstrap.cmd -Check`; it does not
write files, prompt for secrets, or change the registry.

The bootstrap also registers `WORKBOT_CONFIG` and `WORKBOT_PROFILE` in the
user environment. The installed `workbot` command loads those paths, the
user-registry secrets and the CA bundle automatically, so it works from other
directories too.

Manual alternative: run `.\scripts\workbot.cmd init`, set the secrets with
`setx`, then run `config-check` and `selftest` manually as described below.

## 5. Validate

The bootstrap already runs these. To recheck later:

```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd selftest
```

Expected: `ok` for database, IMAP and Telegram; `skip` for anything not
configured. `fail` means something needs fixing.

## 6. First read, without notifications

The bootstrap offers `backfill`. If you skipped it:

```powershell
.\scripts\workbot.cmd backfill
```

This marks the e-mails already in the label as seen, so you do not get a burst
of old jobs.

## 7. Test one cycle

With `dry_run = true`, the alert is printed instead of sent:

```powershell
.\scripts\workbot.cmd run
```

Or test a single file:

```powershell
.\scripts\workbot.cmd inspect-mail "C:\path\to\alert.eml"
```

## 8. Go live

Set `dry_run = false` in `config.toml`, then:

```powershell
.\scripts\workbot.cmd daemon
```

The daemon polls every 2 minutes, handles Telegram commands and survives
restarts of its own cycle. The log is written to `.workbot\workbot.log`.

## 9. Start at login

The bootstrap offers this; to install manually:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

It writes `WorkBot.vbs` to `%APPDATA%\...\Startup`. No admin, no Task
Scheduler. If Task Scheduler works in your environment, `install-task.ps1` is
the alternative with restart on failure.

## 10. Stop and restart

```powershell
.\scripts\workbot.cmd stop
```

Then start it again. For the background/autostart entry:

```powershell
wscript "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\WorkBot.vbs"
```

Or run it in the foreground (the terminal stays attached, Ctrl+C stops it):

```powershell
.\scripts\workbot.cmd daemon
```

Confirm with `.\scripts\workbot.cmd status`; the log should show
`daemon started (version=..., pid=...)`. Do not start a second `daemon`: the
lock refuses it.

## Where things are

| Path | Content |
|---|---|
| `%USERPROFILE%\WorkBot` | project |
| `.workbot\workbot.db` | SQLite database |
| `.workbot\workbot.log` | log |
| `.workbot\daemon.pid` | running daemon PID |
| `%APPDATA%\...\Startup\WorkBot.vbs` | autostart entry |

## Troubleshooting

- **PowerShell blocks the `.ps1`**: use `scripts\workbot.cmd`, which calls the
  script with `-ExecutionPolicy Bypass`.
- **`python` opens the Microsoft Store**: the project launcher picks a working
  interpreter; use the `.cmd` and do not rely on bare `python`.
- **`CERTIFICATE_VERIFY_FAILED`**: the launcher sets `SSL_CERT_FILE` from an
  msys/Git bundle. With python.org this usually does not happen.
- **`setx` did not take effect**: the launcher reads the registry, so it works
  anyway; otherwise open a new terminal.
- **Second daemon**: `.\scripts\workbot.cmd stop`, then start once.
