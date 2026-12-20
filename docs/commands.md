# Commands

[English](commands.md) | [Português](commands.pt-BR.md)

Complete CLI reference.

## Installed command and clone forms

After `uv tool install .` from the project root, `workbot <command>` is
available. To test a checkout without installing it, run
`uvx --from . workbot <command>`. From a clone without installing it, use:

| Platform | Clone form |
|---|---|
| Windows | `.\scripts\workbot.cmd <command>` |
| Linux | `python3 -m workbot <command>` |

Every example below shows the two clone forms; the installed `workbot` command
has the same arguments. On Windows the clone launcher also loads secrets and
the CA bundle; the installed command now performs that hydration itself and
reads `WORKBOT_CONFIG`/`WORKBOT_PROFILE` from the user environment when present.

Windows and Linux differ in launcher, autostart, secret persistence and how a
process is stopped. The complete comparison is in [platforms.md](platforms.md).

## Global options

| Option | Meaning |
|---|---|
| `--config PATH` | Config file. Defaults to `config.toml` or `WORKBOT_CONFIG` |
| `--profile PATH` | Requirements profile. Defaults to `WORKBOT_PROFILE` or `profile.toml` |
| `--lang en\|pt-BR` | Overrides `app.language` for this run |
| `--help` | Command help |

Exit codes: `0` success, `1` runtime failure, `2` configuration, profile, source or usage error.

Relative `app.data_dir` paths resolve against the directory containing the
config file selected by `--config` (or `config.toml` in the current directory).

## Commands

| Command | Purpose |
|---|---|
| `version` | Print the version |
| `init` | Create config.toml and profile.toml interactively |
| `config-check` | Validate the config and profile |
| `selftest` | Check database, IMAP, Telegram and LLM |
| `inspect-mail` | Show what the parser extracts from one `.eml` |
| `replay` | Run the pipeline over one `.eml` |
| `run` | One IMAP read cycle |
| `backfill` | Mark existing mail as seen |
| `daemon` | Continuous polling loop |
| `stop` | Stop the daemon holding the lock |
| `add` | Score a job you paste manually |
| `status` | State, PID, counters and latest jobs |
| `show` | Rules, score, notifications and feedback for one job |
| `rejected` | Rejected and skipped jobs with reasons in a time window |
| `stats` | Database counters as JSON |
| `feedback` | Feedback counts, precision, score bands and recent 👎 jobs |
| `reparse` | Reprocess stored raw e-mails |
| `redispatch` | Resend held/skipped jobs under the current policy |
| `review` | Move suspected truncation rejections to review |
| `llm-models` | List zero-priced models on the provider |
| `fake-run` | Offline demo over the bundled fixture |

## Setup and checks

### `version`

Windows:
```powershell
.\scripts\workbot.cmd version
```

Linux:
```bash
python3 -m workbot version
```

### `init [--force]`

Runs the interactive setup wizard and writes `config.toml` and `profile.toml`
from package templates. It prompts for language, IMAP user, Gmail label/mailbox,
optional Telegram chat id, dry-run mode, headline, summary, rate floors, and
core/strong/avoid skills plus dealbreaker phrases. List fields take one item
per line; an empty line ends the list. An empty chat id leaves `[telegram]`
commented.

The generated files are validated with the normal config/profile loaders; no
secret is written or read. `--config` and `--profile` select the output paths;
`--lang` preselects the prompt language. Existing files are refused unless
`--force` is passed. On success it prints the environment variable names to
set and the next `config-check`/`selftest`/`backfill`/`run` commands.

Windows:
```powershell
.\scripts\workbot.cmd init
.\scripts\workbot.cmd init --force
```

Linux:
```bash
python3 -m workbot init
python3 -m workbot init --force
```

Example session (each line is the answer typed at the previous prompt):

```text
Language (en/pt-BR) [default: en]: en
IMAP user e-mail: you@gmail.com
Gmail label/mailbox [default: INBOX]: WorkBot
Telegram chat id (optional; Enter leaves [telegram] commented): 123456789
Dry-run notifications? [Y/n]: y
Profile headline (optional): Full-stack developer, APIs and React
Profile summary (optional): Example summary with ação, "quotes", and commas.
Hourly minimum in USD [default: 20]: 20
Fixed minimum in USD [default: 100]: 100
Core skills (one per line; empty line to finish):
> Python
> React
> TypeScript
>
Strong skills (one per line; empty line to finish):
> PostgreSQL
> Docker
>
Avoid skills (one per line; empty line to finish):
> WordPress
> PHP
>
Dealbreaker phrases (one per line; empty line to finish):
> unpaid test
> free work
>
```

The `>` prompt is the wizard's list item prompt. The empty `>` line ends
each list; do not use comma-separated lines for lists. Quotes, accents and
commas inside an item are kept. Booleans accept `y`/`yes`/`s`/`sim` or
`n`/`no`/`não`; Enter accepts the default. Leaving the chat id empty writes
`[telegram]` as comments instead of an active section.

### `config-check`

Validates both TOML files. With `--imap`, also requires IMAP user and app password. With `--delivery`, also requires `[telegram]`, `chat_id` and the token variable when `notify.dry_run = false`; it never calls the network, and it is a no-op when `dry_run = true`. Invalid TOML or settings exit with code 2. For `run`, `backfill`, `daemon`, and `add` with `notify.dry_run = false`, configure a Telegram chat ID and set the token environment variable named by `telegram.token_env` before running WorkBot. It no longer falls back to console delivery when live notifications are enabled.

Windows:
```powershell
.\scripts\workbot.cmd config-check
.\scripts\workbot.cmd config-check --imap
.\scripts\workbot.cmd config-check --delivery
```

Linux:
```bash
python3 -m workbot config-check
python3 -m workbot config-check --imap
python3 -m workbot config-check --delivery
```

### `selftest`

Checks the database, logs into IMAP and opens the mailbox, calls Telegram
`getMe`, and lists free models on the first provider. Prints `ok`, `skip` or
`fail` per item. Unconfigured integrations are `skip`, not failures. Exit code
is `1` only when something `fail`s.

## E-mail and parsing

### `inspect-mail FILE [--json]`

Parses one `.eml` and prints every field the pipeline would see. No database
write, no notification.

Windows:
```powershell
.\scripts\workbot.cmd inspect-mail samples/alerta.eml
.\scripts\workbot.cmd inspect-mail samples/alerta.eml --json
```

Linux:
```bash
python3 -m workbot inspect-mail samples/alerta.eml
python3 -m workbot inspect-mail samples/alerta.eml --json
```

Use `--json` to diff two layouts or to attach an example to a bug report.

### `reparse [--oldest N | --latest N] [--rescore]`

Walks the raw MIME payloads stored in SQLite and runs the current parser again.
It inserts or refreshes jobs, bumps `parse_version` and never notifies.

With `--rescore`, it also re-runs the gate and the LLM over the refreshed jobs.
Scores change; status, notifications and feedback do not. Rejected jobs lose
their stored score, so the database does not keep a score for a job that no
longer passes the rules.

`--oldest N` counts stored **e-mails** in received order (oldest first), not jobs.
A non-alert e-mail counts toward the limit and yields no jobs. `--rescore` only
rescoring jobs from the e-mails processed in that run.

Windows:
```powershell
.\scripts\workbot.cmd reparse
.\scripts\workbot.cmd reparse --oldest 10
.\scripts\workbot.cmd reparse --latest 2
.\scripts\workbot.cmd reparse --rescore
```

Linux:
```bash
python3 -m workbot reparse
python3 -m workbot reparse --oldest 10
python3 -m workbot reparse --latest 2
python3 -m workbot reparse --rescore
```

`--latest N` processes the N newest stored e-mails; `--oldest N` processes the
N oldest. They are mutually exclusive. Neither counts jobs, only e-mails.

### `redispatch (--url URL | --latest N) [--json]`

Reloads held/skipped jobs, re-runs the rules gate, and sends the survivors under
the current dispatch policy with their stored score. It does not reparse or
rescore, and does not call the LLM. `--latest` counts eligible jobs; `--url`
selects one canonical job URL. Stale jobs are skipped, gate failures become
`rejected`.

Windows:
```powershell
.\scripts\workbot.cmd redispatch --latest 1
.\scripts\workbot.cmd redispatch --url "https://www.upwork.com/jobs/~02..."
```

Linux:
```bash
python3 -m workbot redispatch --latest 1
python3 -m workbot redispatch --url "https://www.upwork.com/jobs/~02..."
```

### `review (--url URL | --latest N) [--json]`

Re-checks stored rejected jobs and moves only suspected truncation cases
(sole `no_core` rejection plus `… more` / `... more`) to status `review`. It
sends a review message and never creates a score or an alert. `--latest` counts
rejected jobs; `--url` selects one.

Windows:
```powershell
.\scripts\workbot.cmd review --latest 5
.\scripts\workbot.cmd review --url "https://www.upwork.com/jobs/~02..."
```

Linux:
```bash
python3 -m workbot review --latest 5
python3 -m workbot review --url "https://www.upwork.com/jobs/~02..."
```

## Running the pipeline

### `replay FILE [--bootstrap] [--no-llm]`

Full pipeline over one file, no IMAP. Uses the configured database and prints
on the console. Useful to test a parser change or a prompt change.

### `run [--bootstrap] [--no-llm]`

One IMAP cycle: fetch new mail, parse, gate, score and dispatch. Respects
`notify.dry_run`.

### `backfill`

Alias for `run --bootstrap`. Marks every existing job as seen without
notifying. Run once after installing, before the first real alert.

### `daemon [--no-llm]`

Continuous loop with the lock file. Refuses to start when another daemon is
already running. Polls IMAP every `app.poll_seconds`, handles Telegram
commands, writes logs and a heartbeat.

### `stop`

Reads `daemon.pid`, sends SIGTERM, confirms the lock is free and reports the
PID. With no daemon running it prints `no daemon running` and exits 0.

Windows:
```powershell
.\scripts\workbot.cmd stop
```

Linux:
```bash
python3 -m workbot stop
```

To start again, run the daemon (`.\scripts\workbot.cmd daemon` on Windows,
`python3 -m workbot daemon` on Linux) or the Windows Startup entry with
`wscript`. On Linux with systemd, `systemctl --user start workbot`.

## Manual intake

### `add URL [--text TEXT] [--title TITLE]`

Creates a job from the URL and description, runs the same gate and score, and
dispatches it. Useful when a job arrives outside the alert e-mail.

Windows:
```powershell
.\scripts\workbot.cmd add "https://www.upwork.com/jobs/~01abc" --text "Job description..."
```

Linux:
```bash
python3 -m workbot add "https://www.upwork.com/jobs/~01abc" --text "Job description..."
```

## Inspection and data

### `status`

Shows database path, daemon PID, bootstrap state, last poll, last UID, mailbox UIDVALIDITY, LLM
failures, counters, feedback counts and the latest jobs with status, score and
the last parse/status update timestamp.

### `show URL`

Read-only view of one job. Canonicalizes `URL` (tracking parameters are removed)
and prints title, status, rules verdict and reasons, stored score details,
notifications newest first, and the latest feedback. An unknown URL prints an
error on stderr and exits `2`. No table is changed.

Windows:
```powershell
.\scripts\workbot.cmd show "https://www.upwork.com/jobs/~..."
```

Linux:
```bash
python3 -m workbot show "https://www.upwork.com/jobs/~..."
```

### `rejected [--days N]`

Lists jobs whose current status is `rejected` or `skip`, with their stored rule
reasons (if any) and decision timestamp. The displayed status is the job's
current status: `skip` jobs show `[skip]` and a derived skip reason (for example
`score too low (35 < 55)` or `LLM verdict skip`). Jobs in `review` are excluded
because they are sent to Telegram for review and are not treated as rejected.
`--days` defaults to `7`; `0` means all time; a negative value exits `2`. The
window uses `rules.created_at`, falling back to `jobs.updated_at` when a rule
row is absent. It never modifies a table.

Windows:
```powershell
.\scripts\workbot.cmd rejected
.\scripts\workbot.cmd rejected --days 0
```

Linux:
```bash
python3 -m workbot rejected
python3 -m workbot rejected --days 0
```

### `stats`

Prints database counters as JSON. Suitable for scripts or the portfolio
page.

### `feedback [--days N] [--json]`

Shows the feedback report: rated jobs, 👍/👎, precision among rated alerts,
average score per signal, score bands and the recent 👎 jobs. It is
descriptive; it does not suggest profile changes and does not write any file.

Windows:
```powershell
.\scripts\workbot.cmd feedback
.\scripts\workbot.cmd feedback --days 30
.\scripts\workbot.cmd feedback --json
```

Linux:
```bash
python3 -m workbot feedback
python3 -m workbot feedback --days 30
python3 -m workbot feedback --json
```

`--days 0` (default) uses all feedback. Individual alerts and digest messages
have feedback buttons; held and skipped jobs do not.

### `llm-models`

Lists the models with zero prompt price on the first configured provider.
Requires the provider API key. Use it when a free model ID changes.

## Demo

### `fake-run`

Runs the whole pipeline over a bundled demo e-mail in a temporary database,
with the LLM off. Deterministic and offline, used by CI; works from the
installed package as well as the clone.

## Telegram commands

Once the daemon is running and `telegram.chat_id` is set:

| Command | Effect |
|---|---|
| `/job <link> <description>` | Scores a job manually |
| `/status` | Last UID, last poll and counters |
| `/stats` | Database counters |
| `/last` | Latest jobs |
| `/help` | Command list |

Alert cards also carry `Open job`, `👍` and `👎` buttons. Feedback is stored in
SQLite and never changes the profile automatically.

## Environment variables

| Variable | Used by |
|---|---|
| `WORKBOT_IMAP_PASSWORD` | IMAP app password |
| `WORKBOT_TELEGRAM_TOKEN` | Telegram bot token |
| `OPENROUTER_API_KEY` | Free model chain |
| `DEEPSEEK_API_KEY` | Paid fallback |
| `WORKBOT_CONFIG` | Alternative config path |
| `WORKBOT_PROFILE` | Alternative profile path |
| `WORKBOT_LANG` | Language override |
| `WORKBOT_PYTHON` | Explicit interpreter path for the Windows and Linux bootstraps (and the Windows launcher) |
| `SSL_CERT_FILE` | CA bundle, set by the launcher when needed |

On Linux, the CLI also loads missing variables from
`~/.config/workbot/env`; `scripts/bootstrap.sh` writes that file with mode
`600`. On Windows, the installed command hydrates the user registry and the
launcher also loads the CA bundle.

## Runtime files

Under `app.data_dir`, by default `.workbot/`:

| File | Meaning |
|---|---|
| `workbot.db` | SQLite database |
| `workbot.log` | Rotating log |
| `daemon.lock` | Instance lock |
| `daemon.pid` | PID of the running daemon |
| `backups/` | Database backups from `deploy.ps1` |
