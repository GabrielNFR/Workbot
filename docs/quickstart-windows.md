# Windows quickstart

[English](quickstart-windows.md) | [Português](quickstart-windows.pt-BR.md)

From zero to a running daemon on Windows 10/11. Every command runs in
**PowerShell**, from the project root.

## 1. Requirements

- Python 3.11+ (msys2 Python or python.org both work).
- Git for Windows.
- Gmail account with 2-Step Verification, or another IMAP provider.
- Telegram account and a bot token.

## 2. Get the project and create the configs

```powershell
cd $env:USERPROFILE
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
.\scripts\workbot.cmd init
```

The wizard prompts for language, IMAP user, Gmail label, optional Telegram chat
id, dry-run mode and the profile fields. It writes `config.toml` and
`profile.toml`, validates both with the normal loaders, and prints the secrets
checklist. Existing files are refused unless you pass `--force`.

Manual alternative:

```powershell
Copy-Item config.example.toml config.toml
Copy-Item profile.example.toml profile.toml
notepad config.toml
notepad profile.toml
```

In that path, set at least `imap.user`, `imap.mailbox`, the optional
`[telegram].chat_id`, `[app].language`, `notify.dry_run`, and the profile rates,
skills and dealbreakers.

## 3. Create the app password and the bot

Gmail: enable 2-Step Verification, then create an app password at
<https://myaccount.google.com/apppasswords>. Copy the 16 characters.

The Upwork side, including alert preferences and the Gmail filter, is covered in
[setup-upwork-gmail.md](setup-upwork-gmail.md).

Telegram: talk to [@BotFather](https://t.me/BotFather), send `/newbot`, keep the
token, open the bot and press Start. Get your numeric id with
[@userinfobot](https://t.me/userinfobot).

## 4. Set the secrets

```powershell
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
setx DEEPSEEK_API_KEY "sk-..."
```

The launcher reads these from the user registry on every run, so it works even
in a terminal opened before `setx`. A new terminal also sees them.

## 5. Validate

```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd selftest
```

Expected: `ok` for database, IMAP and Telegram; `skip` for anything not
configured. `fail` means something needs fixing.

## 6. First read, without notifications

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
