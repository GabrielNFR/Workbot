# Architecture

## Overview

```
┌───────────────┐   IMAP    ┌──────────────────────────────────────────────┐
│ mail provider │ ────────▶ │ workbot daemon (Python, stdlib)              │
└───────────────┘           │                                              │
                            │  sources/imap_alert  →  parse/upwork_email   │
                            │        │                     │               │
                            │        ▼                     ▼               │
                            │     SQLite  ◀───────  analyze/rules          │
                            │        │                     │               │
                            │        │                     ▼               │
                            │        │              analyze/llm (chain)    │
                            │        ▼                     │               │
                            │     dispatch  ◀──────────────┘               │
                            │        │                                     │
                            └────────┼─────────────────────────────────────┘
                                     ▼
                               notify/telegram
```

The daemon never opens a connection to Upwork. Only IMAP, LLM and Telegram.

## Data contract

`Job` is the only format that crosses the pipeline:

| Field | Source | Use |
|---|---|---|
| `url` / `canonical_url` | e-mail link | identity and dedupe |
| `ext_id` | id extracted from the link | debugging |
| `title`, `description` | card text block | rules + LLM |
| `job_type`, `budget_min_usd`, `budget_max_usd`, `budget_raw` | parser | price floor |
| `client.payment_verified`, `client.rating`, `client.total_spent_usd` | parser | quality gate |
| `proposals_raw` | parser | proposal cap |
| `posted_at`, `posted_source` | parser | age / skip |
| `parse_version` | parser | `reparse` without downloading again |
| `created_at`, `updated_at` | store | ordering and last parse/status change |

`RulesVerdict` (`pass`/`reject` plus localized reasons and transient reason codes) and `Score` (0-100, verdict, hard-requirements flag, fits, gaps, risks, angle) are persisted per job. `Score` is `null` when the LLM is off: the alert then goes out marked as "simplified analysis" instead of inventing a number.

## Flows

### F1 - normal cycle

1. `fetch()` looks for new UIDs (`UID n:*`), downloads RFC822 and stores the compressed MIME; dedupe by `Message-ID` (or a content digest when missing).
   When `UIDVALIDITY` changes, or when an older cursor has no recorded `UIDVALIDITY`, discard the stale cursor and search the initial lookback again.
2. The parser produces `Job[]`; dedupe by job id.
3. Every new job goes through the gate: budget, dealbreakers, core skill, client, proposals, and explicit hard-requirement sections (an OR match against core/strong). Truncated descriptions skip the deterministic hard-requirement check so they can reach review.
4. Survivors go to the LLM in batches of 8. The chain tries the pinned free model, then the `openrouter/free` router, and only then the paid provider. The prompt carries headline, freelancer summary (level and proof), floors, core/strong/avoid skills and dealbreakers.
5. Dispatch: every survivor with score >= `notify.min_score` (or unscored) becomes an individual alert unless the throttle holds it for a digest; below-floor, `verdict=skip`, and stale jobs are skipped. Feedback goes to SQLite.

Relative posting times are measured from the e-mail's Date header, not the poll time. Date-only labels use the end of the indicated local date (never later than the receipt time); if a posting label cannot be read, the e-mail Date is used as a fallback. The parser records which estimate it used.

### F2 - manual

`/job` (Telegram) or `workbot add` create a `Job` with `source=manual` and send it through the same gate and score.

### F3 - back after the machine was off

IMAP is stateful: e-mails do not expire. On the next start everything is processed; jobs older than `max_job_age_hours` are skipped. The digest is only the throttle overflow.

### F4 - first run

`backfill` marks everything as seen without notifying. Only the next e-mail produces an alert, which avoids a burst of messages on the first run.

### F5 - failures

| Failure | Behavior |
|---|---|
| E-mail layout changed | parser returns `notes`; log plus a warning; `reparse` after the fix |
| IMAP down / revoked password | cycle fails; heartbeat warns after 3 h |
| LLM 429/timeout/invalid JSON | next provider is tried; 3 failures switch to rules-only |
| Telegram 429 / 5xx / network | alert row `failed`, job `pending`; retried at the start of the next cycle |
| Telegram 4xx (except 429) | alert row `failed_permanent`, job `failed`; no retry |
| Database locked | WAL plus a single writer |
| Two instances | an OS file lock prevents a second daemon; `workbot stop` ends the one holding it |

### F6 - reparse

`workbot reparse` walks the MIME payloads stored in `emails`, runs the current parser and upserts job fields. It preserves `status`, scores, notifications and feedback, and only bumps `parse_version`. With `--rescore` it also re-runs the gate and the LLM over the refreshed jobs: scores change, status and notifications do not. It never notifies.

### F7 - feedback report

`workbot feedback` reads the latest vote per job, joins the current score and
prints counts, precision among rated alerts, score bands and the recent 👎 jobs.
It never suggests profile changes and never writes to the database or to files.

### F8 - truncation review

A gate rejection whose only code is `no_core` and whose description contains the
Upwork truncation marker (`… more` / `... more`) gets status `review` and a
Telegram message with title, link and reason. No LLM call is made. Any other
rejection reason keeps status `rejected`.

## Job states

```
new → rejected
    → review
    → queued → scored → pending → notified
                                → failed (permanent 4xx)
                      → held → digested
    → seen (bootstrap)
```

Telegram feedback buttons carry `fb:<signal>:<jobs.rowid>` (new cards) or the
legacy full URL (already-sent cards); both resolve to the same job. Callback
payload size therefore does not depend on the job URL length.

## Decisions

- **No runtime dependencies.** The project's value is the judgment, not the plumbing. Stdlib shrinks the attack surface and makes it trivial to run anywhere; installation of the package is optional.
- **Tolerant parser.** The alert layout is not our contract; the only invariant is the job link. Raw text is stored with a version so it can be reprocessed.
- **LLM chain on failure, not on quality.** Escalating because "the score looked low" would make cost unpredictable and scores incomparable.
- **No quiet hours.** The user controls silence in Telegram itself; the system only caps volume.
- **Digest instead of a flood.** More than 3 alerts in 10 minutes, or 6 in an hour, become one message.
- **Score is a quality floor.** Every job above `notify.min_score` that passes the gate alerts unless the throttle holds it; below the floor or `verdict=skip` is skipped. The score does not choose between alert and digest.
- **No secrets in files.** Keys live in environment variables only; CI fails if a secret pattern is committed.
- **Single instance by OS lock.** The daemon locks `daemon.lock` and writes its PID to `daemon.pid`. A second start fails fast instead of double polling, and `workbot stop` uses the sidecar PID to end the process.
- **One language switch, no gettext.** `workbot/i18n.py` loads two plain dictionaries (`en`, `pt-BR`) and every component receives the active language explicitly. The CLI sets it from config, `--lang` or `WORKBOT_LANG`. Logs stay English; reasons already stored keep the language they were written in.

## Windows runtime

- `scripts/workbot.cmd` calls `workbot.ps1`, which hydrates `WORKBOT_IMAP_PASSWORD`, `WORKBOT_TELEGRAM_TOKEN`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `WORKBOT_CONFIG` and `WORKBOT_PROFILE` from the user registry and sets `SSL_CERT_FILE` when it finds a local bundle (msys/Git). This removes the "open a new terminal after setx" trap.
- The installed `workbot` entry point runs the same hydration through `workbot/runtime.py`, so the uv-installed command has the same Windows environment behavior.
- `scripts/bootstrap.cmd` / `bootstrap.ps1` is the one-command Windows setup: shared Python detection (`scripts/python-detect.ps1`), `workbot init`, hidden secret prompts, confirmed writes to the user registry, `WORKBOT_CONFIG`/`WORKBOT_PROFILE` path registration, `selftest`, `backfill` and autostart offers. `-Check` is side-effect free for CI.
- `fake-run` uses a demo e-mail bundled in `workbot/templates` and builds its demo settings/profile in code, so it works inside the installed wheel.
- Autostart: `install-autostart.ps1` writes a `.vbs` into the user's Startup folder. No admin, no Task Scheduler. `uninstall-autostart.ps1` removes it.
- Alternative with restart on failure: `install-task.ps1`, when Task Scheduler allows creating the task.
- Logs in `.workbot/workbot.log`, rotating, same format as the console. Each start records `daemon started (version=..., pid=...)`.
- A lock file prevents two daemons from polling the same mailbox. `workbot stop` reads `daemon.pid`, signals the process and confirms the lock is free.

## Linux runtime

- `scripts/bootstrap.sh` is the Linux counterpart of the Windows bootstrap: Python 3.11+ detection, `workbot init`, hidden secret prompts, confirmed writes to `~/.config/workbot/env` (mode `600`), `config-check --imap`, `selftest`, and optional `backfill`/systemd autostart. `--check` is non-interactive and side-effect free.
- `workbot/runtime.py` loads `~/.config/workbot/env` on Linux using a plain `KEY=value` parser with no shell evaluation; existing process variables are never overwritten. The CLI and the installed entry point therefore work without sourcing a shell profile, and systemd reads the same file.
- `scripts/install-systemd.sh` generates a user unit for the current project root and selected Python, then enables it without starting the daemon; `scripts/uninstall-systemd.sh` disables and removes it.

## CI/CD

- CI: Ubuntu/Windows matrix (Python 3.13) runs compile, offline tests, `config-check`, `fake-run` and hygiene; Windows also runs `bootstrap.cmd -Check` and its invalid-`WORKBOT_PYTHON` check, while Ubuntu runs `bash -n`, `bootstrap.sh --check` and its invalid-`WORKBOT_PYTHON` check. A separate Ubuntu wheel job builds/installs the wheel, inspects its contents and runs `fake-run`/`status`/`uvx`.
- Release: tag `vX.Y.Z` produces a zip through `git archive`.
- Manual deploy: SQLite backup, tag checkout, `selftest` (config, database, IMAP, Telegram, LLM), restart the scheduled task or warn to restart the autostart manually, then `status`; automatic rollback to the previous tag if anything fails.
- Migrations are additive: older code can read the newer database, so a rollback does not corrupt data.
