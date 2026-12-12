# WorkBot

[English](README.md) | [Português](README.pt-BR.md)

A personal Upwork job filter: it reads job alert e-mails, applies your rules, scores the survivors with an LLM and pushes only the ones worth spending Connects on to Telegram, with a direct link and a feedback button.

The bot **never touches Upwork**. It reads your mailbox, decides, stores and notifies. The alert itself is produced by the official channel (Freelancer Plus) or by any source you plug in later.

```
alert e-mail -> IMAP -> parser -> dedupe (SQLite) -> rules -> LLM -> Telegram
                                                        ^
                                                  you: 👍 / 👎
```

## The problem

Job alerts arrive fast but raw: low budgets, clients with no history, stacks outside your profile, vague scope. Screening by hand costs Connects and attention, and native filters do not know what "good for you" means.

WorkBot turns your requirements list into a deterministic gate plus an explainable score, with history and feedback to calibrate.

## How it works

1. **Ingestion**: a 2-minute IMAP poll reads only e-mails from the configured sender. The raw e-mail is stored compressed together with a parser version, so a layout change can be reprocessed later.
2. **Parser**: it does not depend on CSS classes. It finds `upwork.com/jobs/~…` links in the HTML, slices the surrounding text and extracts title, budget, client, proposals and date. A missing field becomes `null`; the gate never rejects for absence.
3. **Rules**: hourly floor (compared with the **top** of the range), fixed floor, dealbreakers, core skills, verified payment, proposal cap. Cheap, deterministic, auditable.
4. **LLM**: only what survives the rules is scored, in batches of 8. Chain: pinned free model, then the `openrouter/free` router, then the paid provider. The paid one only runs when the free ones fail objectively (429, timeout, invalid JSON). Score 0-100 with reasons, risks and an angle.
5. **Dispatch**: 72 or more alerts, 55-71 goes to a digest, older than 12h goes to a digest, more than 3 in 10 minutes becomes one digest, cap of 6 per hour.
6. **Feedback**: thumbs are stored in SQLite; `workbot stats` shows precision and suggests profile tweaks (nothing changes on its own).

## Why these decisions

- **E-mail instead of scraping.** Upwork forbids browser automation and suspends accounts over it. Reading your own e-mail never touches the site; it is the only automatic path that keeps the account out of risk.
- **Standard library, zero dependencies.** `imaplib`, `email`, `html.parser`, `sqlite3`, `urllib`, `tomllib`. Runs on any Python 3.11+, no `pip install`, no build step, no supply chain.
- **Rules before the LLM.** Cuts cost and latency; the model receives few jobs per cycle and answers with validated JSON.
- **Source behind an interface.** If the channel changes (webhook, another provider), one adapter changes and the rest stays.

## Requirements

- Python 3.11+ (tested on 3.12 and 3.13).
- A mailbox with IMAP and an app password (Gmail: 2FA + app password).
- A Telegram bot (via [@BotFather](https://t.me/BotFather)) and your `chat_id`.
- Optional: an OpenRouter key (free model) and/or DeepSeek (paid fallback).

## Setup

```bash
git clone https://github.com/GabrielNFR/Workbot.git workbot && cd workbot

# 1. config and profile
cp config.example.toml config.toml
cp profile.example.toml profile.toml
# edit both (the profile is your requirements list)

# 2. secrets (never in a versioned file)
setx WORKBOT_IMAP_PASSWORD "xxxx xxxx xxxx xxxx"
setx WORKBOT_TELEGRAM_TOKEN "123456:ABC..."
setx OPENROUTER_API_KEY "sk-or-..."
setx DEEPSEEK_API_KEY "sk-..."
# open a new terminal so the variables are visible

# 3. validate
python -m workbot config-check
python -m workbot selftest

# 4. first read: mark existing mail as seen, no notifications
python -m workbot backfill

# 5. single cycle (dry-run by default: prints instead of sending)
python -m workbot run

# 6. when you trust it: set dry_run = false in the config, then
python -m workbot daemon
```

On Windows, use the launcher instead of calling Python directly. It reads secrets and the CA bundle from your user registry and picks the available interpreter:

```powershell
.\scripts\workbot.cmd selftest
.\scripts\workbot.cmd daemon
```

Autostart at login, no admin and no Task Scheduler (per-user Startup folder):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

The script writes `WorkBot.vbs` into `%APPDATA%\...\Startup`, which starts the daemon hidden. Remove it with `uninstall-autostart.ps1`. On machines where Task Scheduler works, `install-task.ps1` is the alternative with automatic restart on failure.

The launcher sets `SSL_CERT_FILE` when it finds a local bundle (msys or Git). With the official python.org build this is usually unnecessary.

To restart the daemon: `.\scripts\workbot.cmd stop` and then start the Startup entry again (or log off and on). A lock file prevents a second daemon from polling the same mailbox; `stop` reads the PID written next to the lock and ends that process. The log records `daemon started (version=..., pid=...)` so you can confirm which build is running.

## Language

Messages come in English or Brazilian Portuguese, set once in the config:

```toml
[app]
language = "en"   # or "pt-BR"
```

`--lang` and `WORKBOT_LANG` override it for one run. The setting covers Telegram cards, CLI output, manual commands and rule reasons. Logs stay in English. Reasons already stored in SQLite keep the language they were written in.

## Usage

| Command | What it does |
|---|---|
| `workbot inspect-mail file.eml` | Shows exactly what the parser extracts; `--json` for diffing |
| `workbot replay file.eml` | Runs the whole pipeline over one e-mail, no IMAP |
| `workbot run` | One read cycle |
| `workbot daemon` | Continuous loop + Telegram commands |
| `workbot stop` | Stops the daemon holding the lock |
| `workbot backfill` | Marks everything as seen (run once) |
| `workbot add <url> --text "..."` | Scores a job you paste manually |
| `workbot status` / `stats` | State, counters and feedback |
| `workbot llm-models` | Lists zero-priced models on the provider |
| `workbot fake-run` | Offline pipeline over the fixture, for CI/demo |

On Windows, prefix with `.\scripts\workbot.cmd` (for example `.\scripts\workbot.cmd status`). Plain `workbot` works when the right Python is on PATH and the variables are already in the process.

Inside Telegram, once the daemon is running: `/job <link> <description>`, `/status`, `/stats`, `/last`, `/help`.

## Requirements profile

`profile.toml` is the heart of the filter:

```toml
[identity]
headline = "Back-end (Java/Spring, Python/Django). Early career."
summary = "CS student, first professional opportunity. Projects with Spring Boot, Django and C."

[rates]
hourly_min_usd = 20     # compares with the top of the range: $10-$25/h passes
fixed_min_usd = 100     # short, simple work above this is welcome

[skills]
core = ["Java", "Spring", "Python", "Django", "React", "TypeScript"]
strong = ["Spring Boot", "PostgreSQL", "Docker", "GitHub Actions", "AWS"]
avoid = ["WordPress", "PHP"]

[dealbreakers]
phrases = ["unpaid test", "free test", "agency only"]
```

How to read it:

- `core` is an "OR" gate: one match is enough for a job to pass. Only concrete technologies belong here; a generic term such as "API" or "Web Development" would let everything through.
- `strong` is context for the LLM, without cutting jobs.
- `summary` tells the model your level. It penalizes jobs far above it (5+ years, leadership) and values jobs that fit an early-career developer.
- `avoid` cuts stacks you do not want to keep.

Matching normalizes accents and separators (`Node.js` = `node js`) and requires word boundaries (`react` does not match `reactive`).

## Tests and CI

```bash
python -m unittest discover -s tests -t . -v     # 94 tests, 100% offline
python -m workbot fake-run                       # deterministic pipeline demo
python scripts/check_repo_hygiene.py             # secrets and versioned artifacts
```

CI (GitHub Actions) runs on Ubuntu and Windows: compile, offline suite, `config-check`, `fake-run` and the hygiene check. No secrets, no network calls in tests.

## Project layout

```
workbot/            core (config, store, pipeline, dispatch, cli)
  i18n.py, locales/ en and pt-BR message catalogs
  sources/          imap_alert, manual (Telegram)
  parse/            htmltext, extract, upwork_email
  analyze/          rules, llm, prompt
  notify/           telegram, console
tests/              fixtures and offline tests
scripts/            workbot.cmd/.ps1, install-autostart, install-task, deploy, check_repo_hygiene
docs/architecture.md
```

More detail on flows, data contract and failure modes in [docs/architecture.md](docs/architecture.md).

## Limits and responsibility

- WorkBot only reads e-mails. It does not log in, open Upwork pages or automate your account.
- Using the official alert channel (Freelancer Plus) is the supported path. Third-party tools that scan Upwork sit in a gray area of the platform policy; this project does not do that.
- The score supports a decision, it does not guarantee one. Spending Connects remains your call.
- Secrets live in environment variables; `config.toml` and `profile.toml` are not versioned.

## Roadmap

Done:
- [x] **Capture and map the real alert e-mail layout.** Two redacted alerts live in `tests/fixtures/emails/`; client rating, budgets split across lines and footer cleanup are covered by tests.

Next:
- [ ] **`reparse` command.** Reprocess the raw e-mails already stored in SQLite after a parser change, without downloading them again.
- [ ] **WhatsApp Cloud API adapter.** Same `Notifier` interface as Telegram, with an approved template, 24-hour window handling and per-message cost. Needs a Meta app and a number.
- [ ] **Daily digest and weekly precision report.** One optional message per day with the day's matches, plus a weekly count of alerts, thumbs up and false positives.
- [ ] **Webhook/RSS source.** A second `Source` adapter so a paid feed or webhook can replace IMAP without touching rules, scoring or delivery.
- [ ] **Portfolio page with anonymized history.** Static page generated from the database with counts, score distribution and outcomes, with client names and job URLs removed.

## License

MIT.
