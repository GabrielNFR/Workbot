# Linux quickstart

[English](quickstart-linux.md) | [Português](quickstart-linux.pt-BR.md)

From zero to a running daemon on Linux. Commands run in a terminal, from the
project root.

The guide uses the clone (`python3 -m workbot`). Optionally install the
command with `uv tool install .` and use `workbot`; see the README for the
installed-command behavior.

## 1. Requirements

- Python 3.11+ (`python3 --version`).
- Git.
- systemd user session (optional, for autostart).
- Gmail account with 2-Step Verification, or another IMAP provider.
- Telegram account and a bot token.

## 2. Get the project and create the configs

```bash
cd ~
git clone https://github.com/GabrielNFR/Workbot.git WorkBot
cd WorkBot
python3 -m workbot init
```

The wizard prompts for language, IMAP user, Gmail label, optional Telegram chat
id, dry-run mode and the profile fields. It writes `config.toml` and
`profile.toml`, validates both with the normal loaders, and prints the secrets
checklist. Existing files are refused unless you pass `--force`.

Manual alternative:

```bash
cp config.example.toml config.toml
cp profile.example.toml profile.toml
nano config.toml
nano profile.toml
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

Temporarily in the current shell:

```bash
export WORKBOT_IMAP_PASSWORD="xxxx xxxx xxxx xxxx"
export WORKBOT_TELEGRAM_TOKEN="123456:ABC..."
export OPENROUTER_API_KEY="sk-or-..."
export DEEPSEEK_API_KEY="sk-..."
```

To persist, add the same lines to `~/.profile` and run `source ~/.profile`.
For systemd, the unit template reads `~/.config/workbot/env` instead.

## 5. Validate

```bash
python3 -m workbot config-check
python3 -m workbot selftest
```

Expected: `ok` for database, IMAP and Telegram; `skip` for anything not
configured. `fail` means something needs fixing.

## 6. First read, without notifications

```bash
python3 -m workbot backfill
```

This marks the e-mails already in the label as seen, so you do not get a burst
of old jobs.

## 7. Test one cycle

With `dry_run = true`, the alert is printed instead of sent:

```bash
python3 -m workbot run
```

Or test a single file:

```bash
python3 -m workbot inspect-mail ~/Downloads/alert.eml
```

## 8. Go live

Set `dry_run = false` in `config.toml`, then:

```bash
python3 -m workbot daemon
```

The daemon polls every 2 minutes, handles Telegram commands and writes
`.workbot/workbot.log`.

## 9. Start at login with systemd

```bash
mkdir -p ~/.config/systemd/user ~/.config/workbot
cp scripts/workbot.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now workbot
loginctl enable-linger "$USER"
```

The unit assumes the project at `~/WorkBot`. If yours is elsewhere, edit
`WorkingDirectory` in the unit. Secrets go in `~/.config/workbot/env`, one
`NAME=value` per line, with `chmod 600`.

```bash
systemctl --user status workbot
journalctl --user -u workbot -f
```

## 10. Stop and restart

```bash
python3 -m workbot stop
# or
systemctl --user stop workbot
```

Start it again with the service:

```bash
systemctl --user start workbot
systemctl --user status workbot
```

Or run it in the foreground (the terminal stays attached, Ctrl+C stops it):

```bash
python3 -m workbot daemon
```

Do not start a second `daemon`: the lock refuses it.

## Where things are

| Path | Content |
|---|---|
| `~/WorkBot` | project |
| `.workbot/workbot.db` | SQLite database |
| `.workbot/workbot.log` | log |
| `.workbot/daemon.pid` | running daemon PID |
| `~/.config/systemd/user/workbot.service` | autostart unit |
| `~/.config/workbot/env` | secrets for systemd |

Keep the data directory private:

```bash
chmod 700 .workbot
```

## Troubleshooting

- **`python3` is older than 3.11**: install a newer Python or use `python3.13`.
- **Certificates**: Linux uses the system CA store; no extra variable needed.
  If you see a verify error, install `ca-certificates`.
- **Service keeps restarting**: check `journalctl --user -u workbot -n 50` and
  `python3 -m workbot selftest` from the project root.
- **Secrets missing under systemd**: they are not inherited from your shell;
  put them in `~/.config/workbot/env`.
- **Second daemon**: `python3 -m workbot stop`, then start once.
