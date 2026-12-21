# WorkBot

[![CI](https://github.com/GabrielNFR/Workbot/actions/workflows/ci.yml/badge.svg)](https://github.com/GabrielNFR/Workbot/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/GabrielNFR/Workbot?label=release)](https://github.com/GabrielNFR/Workbot/releases/latest)

[English](README.md) | [Português](README.pt-BR.md)

A personal Upwork job filter: it reads job alert e-mails, applies your rules, scores the matches with an LLM and pushes every match that passes the rules to Telegram, with its score, a direct link and a feedback button.

The bot **never touches Upwork**. It reads your mailbox, decides, stores and notifies. The alert itself is produced by the official channel (Freelancer Plus) or by any source you plug in later.

```
alert e-mail -> IMAP -> parser -> dedupe (SQLite) -> rules -> LLM -> Telegram
                                                                     |
                                                           you: 👍 / 👎 -> feedback (SQLite)
```

Feedback is stored as the latest vote per job. `workbot status` counts it and `workbot feedback` shows counts, precision and recent 👎 jobs; nothing changes rules or scores automatically.

## Installing and running the commands

WorkBot is installable as a Python package with no runtime dependencies
(Python 3.11+). From a clone:

```bash
uv tool install .
workbot version
```

Use `uv tool install .` for a permanent `workbot` command. On Windows, prefer
`.\scripts\workbot.cmd` (or `bootstrap.cmd`) for the daemon/autostart. To try
the checkout without installing it:

```bash
uvx --from . workbot version
```

The clone launchers remain supported:

| Platform | Clone form |
|---|---|
| Windows (PowerShell) | `.\scripts\workbot.cmd <command>` |
| Linux | `python3 -m workbot <command>` |

Example: `.\scripts\workbot.cmd status` on Windows,
`python3 -m workbot status` on Linux. The installed command has the same
arguments; `uvx --from . workbot <command>` uses the checkout's code.

`workbot` reads `config.toml` from the current directory (or `--config`).
Relative `app.data_dir` paths resolve against the directory containing that
config file, so running the installed command from the checkout root uses the
same `.workbot` database as the clone launcher.

On Windows, the installed command automatically loads the same user-registry
secrets and CA bundle as the launcher. The bootstrap also registers
`WORKBOT_CONFIG` and `WORKBOT_PROFILE` in the user environment, so `workbot`
works from any directory after a bootstrap.

On Linux, the installed command and `python3 -m workbot` load
`~/.config/workbot/env` automatically. `scripts/bootstrap.sh` writes that file
with mode `600` and registers the config/profile paths in it.

The installed command is a snapshot of the package. After updating the
repository, run `uv tool install . --force --reinstall`; `uvx --from .` always
uses the checkout. If the shell does not find `workbot`, add the uv bin
directory to PATH (for example with `uv tool update-shell`) or open a new
terminal.

## The problem

Job alerts arrive fast but raw: low budgets, clients with no history, stacks outside your profile, vague scope. Screening by hand costs Connects and attention, and native filters do not know what "good for you" means.

WorkBot turns your requirements list into a deterministic gate plus an explainable score, with stored history and feedback you can inspect.

## How it works

1. **Ingestion**: a 2-minute IMAP poll reads only e-mails from the configured sender. The raw e-mail is stored compressed together with a parser version, so a layout change can be reprocessed later.
2. **Parser**: it does not depend on CSS classes. It finds `upwork.com/jobs/~…` links in the HTML, slices the surrounding text and extracts title, budget, client, proposals and date. A missing field becomes `null`; the gate never rejects for absence.
3. **Rules**: hourly floor (compared with the **top** of the range), fixed floor, dealbreakers, core skills, verified payment, proposal cap. Cheap, deterministic, auditable. A rejection caused only by a missing core skill in a truncated description (`… more`) goes to a manual review message instead of being discarded.
4. **LLM**: only what survives the rules is scored, in batches of 8. Chain: pinned free model, then the `openrouter/free` router, then the paid provider. The paid one only runs when the free ones fail objectively (429, timeout, invalid JSON). Score 0-100 with reasons, risks and an angle. Sections like **Must have**, **Minimum Requirements** and **Pre-requisites** are an OR gate: the deterministic gate parses them and rejects with reason `hard_requirements` before the LLM when no concrete item matches core/strong; truncated descriptions bypass that check to preserve the review queue, and the LLM's `hard_requirements_met` flag remains a fallback.
5. **Dispatch**: every job that passes the rules, hard requirements and `notify.min_score` (default 55) becomes an individual alert with its score; jobs below the floor or with verdict `skip` are skipped. More than 3 alerts in 10 minutes or 6 in an hour are held and sent as a digest. Jobs older than `gates.max_job_age_hours` are skipped. The score no longer decides alert versus digest, but it is a quality floor; unscored jobs still alert.
6. **Feedback**: thumbs are stored as the latest vote per job and shown by `workbot status` and `workbot feedback`; nothing changes on its own.

## Why these decisions

- **E-mail instead of scraping.** Upwork forbids browser automation and suspends accounts over it. Reading your own e-mail never touches the site; it is the only automatic path that keeps the account out of risk.
- **Standard library, zero runtime dependencies.** `imaplib`, `email`, `html.parser`, `sqlite3`, `urllib`, `tomllib`. Runs on any Python 3.11+; installation is optional (`uv tool install .` or `uvx --from .`) and the clone has no build step.
- **Rules before the LLM.** Cuts cost and latency; the model receives few jobs per cycle and answers with validated JSON.
- **Source behind an interface.** If the channel changes (webhook, another provider), one adapter changes and the rest stays.

## Requirements

- Python 3.11+ (tested on 3.12 and 3.13).
- Windows or Linux. The launcher, autostart and stop behavior differ; see [docs/platforms.md](docs/platforms.md).
- A mailbox with IMAP and an app password (Gmail: 2FA + app password).
- A Telegram bot (via [@BotFather](https://t.me/BotFather)) and your `chat_id`.
- Optional: an OpenRouter key (free model) and/or DeepSeek (paid fallback).

## Setup

Pick your platform and follow the step-by-step guide:

| Platform | Step-by-step | Daily command |
|---|---|---|
| Windows | [quickstart-windows.md](docs/quickstart-windows.md) | `.\scripts\workbot.cmd <command>` |
| Linux | [quickstart-linux.md](docs/quickstart-linux.md) | `python3 -m workbot <command>` |

On Windows, `.\scripts\bootstrap.cmd` detects Python, runs `workbot init`, prompts for the secrets with hidden input, validates, and offers `backfill` and autostart. On Linux, `./scripts/bootstrap.sh` does the same through a Bash script and stores secrets in `~/.config/workbot/env`; the command and systemd read that file.

First time on the Upwork side? [docs/setup-upwork-gmail.md](docs/setup-upwork-gmail.md) walks through Freelancer Plus, alert preferences, the Gmail filter, the app password and the label WorkBot reads.

The platform comparison (paths, autostart, signals) is in [docs/platforms.md](docs/platforms.md).

## Language

Messages come in English or Brazilian Portuguese, set once in the config:

```toml
[app]
language = "en"   # or "pt-BR"
```

`--lang` and `WORKBOT_LANG` override it for one run. The setting covers Telegram cards, CLI output, manual commands and rule reasons. Logs stay in English. Reasons already stored in SQLite keep the language they were written in.

## Usage

| What it does | Windows | Linux |
|---|---|---|
| Create config/profile interactively | `.\scripts\workbot.cmd init` | `python3 -m workbot init` |
| Inspect one e-mail | `.\scripts\workbot.cmd inspect-mail file.eml` | `python3 -m workbot inspect-mail file.eml` |
| Run the pipeline over one e-mail | `.\scripts\workbot.cmd replay file.eml` | `python3 -m workbot replay file.eml` |
| One read cycle | `.\scripts\workbot.cmd run` | `python3 -m workbot run` |
| Continuous loop | `.\scripts\workbot.cmd daemon` | `python3 -m workbot daemon` |
| Stop the daemon | `.\scripts\workbot.cmd stop` | `python3 -m workbot stop` |
| Reparse stored e-mails; optional rescore | `.\scripts\workbot.cmd reparse --rescore` | `python3 -m workbot reparse --rescore` |
| Resend held/skipped jobs under the current policy | `.\scripts\workbot.cmd redispatch --latest 1` | `python3 -m workbot redispatch --latest 1` |
| Move suspected truncation rejections to review | `.\scripts\workbot.cmd review --url <url>` | `python3 -m workbot review --url <url>` |
| Mark existing mail as seen | `.\scripts\workbot.cmd backfill` | `python3 -m workbot backfill` |
| Score a pasted job | `.\scripts\workbot.cmd add <url> --text "..."` | `python3 -m workbot add <url> --text "..."` |
| State, PID and latest jobs with score and timestamp | `.\scripts\workbot.cmd status` | `python3 -m workbot status` |
| Show rules, score, notifications and feedback for one job | `.\scripts\workbot.cmd show <url>` | `python3 -m workbot show <url>` |
| List rejected and skipped jobs with reasons | `.\scripts\workbot.cmd rejected --days 7` | `python3 -m workbot rejected --days 7` |
| Counters as JSON | `.\scripts\workbot.cmd stats` | `python3 -m workbot stats` |
| Feedback report | `.\scripts\workbot.cmd feedback` | `python3 -m workbot feedback` |
| List zero-priced models | `.\scripts\workbot.cmd llm-models` | `python3 -m workbot llm-models` |
| Offline demo | `.\scripts\workbot.cmd fake-run` | `python3 -m workbot fake-run` |

Inside Telegram, once the daemon is running: `/job <link> <description>`, `/status`, `/stats`, `/last`, `/help`.

`status` lists the latest jobs with status, score and creation timestamp. `redispatch` re-evaluates held/skipped jobs and sends them under the current policy; it does not reparse or rescore.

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
python -m unittest discover -s tests -t . -v     # 204 tests, 100% offline
python -m workbot fake-run                       # deterministic pipeline demo
python scripts/check_repo_hygiene.py             # secrets and versioned artifacts
```

CI (GitHub Actions) runs on Ubuntu and Windows: compile, offline suite, `config-check`, `fake-run`, hygiene, the Linux/Windows bootstrap checks and a wheel build/install/`uvx` smoke job. No secrets, no network calls in tests.

## Project layout

```
workbot/            core (config, store, pipeline, dispatch, cli)
  i18n.py, locales/ en and pt-BR message catalogs
  sources/          imap_alert, manual (Telegram)
  parse/            htmltext, extract, upwork_email
  analyze/          rules, llm, prompt
  notify/           telegram, console
tests/              fixtures and offline tests
scripts/            workbot.cmd/.ps1, bootstrap.cmd/.ps1, bootstrap.sh, bootstrap_config.py, python-detect, install-systemd, uninstall-systemd, install-autostart, install-task, deploy, check_repo_hygiene
docs/architecture.md  flows, data contract, failure modes
docs/commands.md      full CLI reference
docs/features.md      complete feature list
docs/platforms.md     Windows vs Linux
docs/setup-upwork-gmail.md  Upwork alerts and Gmail label
docs/quickstart-windows.md  step-by-step on Windows
docs/quickstart-linux.md    step-by-step on Linux
```

More detail in [architecture](docs/architecture.md), [commands](docs/commands.md), [features](docs/features.md) and [platforms](docs/platforms.md).

## Limits and responsibility

- WorkBot only reads e-mails. It does not log in, open Upwork pages or automate your account.
- Using the official alert channel (Freelancer Plus) is the supported path. Third-party tools that scan Upwork sit in a gray area of the platform policy; this project does not do that.
- The score supports a decision, it does not guarantee one. Spending Connects remains your call.
- Secrets live in environment variables; `config.toml` and `profile.toml` are not versioned.

## Roadmap

- [ ] **Daily digest and weekly precision report.** One optional message per day with the day's matches, plus a weekly count of alerts, thumbs up and false positives.
- [ ] **Portfolio page with anonymized history.** Static page generated from the database with counts, score distribution and outcomes, with client names and job URLs removed.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for the local checks and scope, and
[SECURITY.md](SECURITY.md) for private vulnerability reporting and secret
handling. Both are in English.

## License

MIT.
