# Features

What WorkBot does today, as implemented, not as aspiration.

## Setup

- `workbot init` interactively creates `config.toml` and `profile.toml` from
  package templates, validates both with the normal loaders, and prints the
  secrets checklist and next commands; it never stores secret values.
- Existing files are refused unless `--force` is passed. An empty Telegram chat
  id leaves `[telegram]` commented.
- Generated TOML preserves quotes, accents and commas; skill and dealbreaker
  lists are entered one item per line.

## Source

- **IMAP polling** every `app.poll_seconds` (default 120 s), against a mailbox
  and label chosen in the config.
- **Sender and subject filters** so only Upwork alerts are parsed.
- **UID cursor** stored in SQLite; e-mails that arrive while the machine is off
  are picked up on the next start.
- **Message-ID dedupe**, so the same e-mail is never processed twice.
- **Raw MIME stored compressed** with a parser version, so a parser fix can be
  applied later without downloading again.

## Parsing

- **Anchored on job links**, not on CSS classes or template order. The parser
  finds `upwork.com/jobs/~...` links, slices the surrounding text and extracts
  what it can.
- **Fields**: canonical URL and job id, title, description, job type, budget
  range, experience level, client payment status, rating, total spent,
  proposal count, posted time.
- **Missing field becomes `null`**; the gate never rejects a job for absence.
- **Footer cleanup** removes "View job details" and "You received this email"
  from the description.
- **Real fixtures** in `tests/fixtures/emails/` cover two real alert layouts.
- **`parse_version`** on every job and e-mail; `workbot reparse` reprocesses
  stored mail with the current parser.

## Rules gate

Deterministic and cheap, applied before any model call:

- hourly floor compared with the **top** of the range;
- fixed-price floor;
- dealbreakers by normalized phrase (accents and separators folded);
- at least one core skill, with word-boundary matching (`react` does not match
  `reactive`);
- avoided stacks reject when no core skill is present;
- verified client payment (configurable);
- proposal cap;
- unknown budget policy (`allow` or `reject`).

Every rejection stores human-readable reasons. The rules never call the network.

## Scoring

- Only jobs that pass the gate reach the model.
- **Provider chain**: pinned free model, then the `openrouter/free` router, then
  a paid provider. The next provider is tried only on an objective failure
  (HTTP error, timeout, invalid JSON, schema violation).
- **Batched** up to `llm.max_jobs_per_call` jobs per request.
- **Strict JSON** validation: score 0-100, verdict, fits, gaps, risks, angle.
- **Rules-only fallback**: when every provider fails, the alert goes out marked
  as simplified instead of inventing a score.
- The prompt carries headline, freelancer summary (level and proof), floors,
  core/strong/avoid skills and dealbreakers.
- **Hard-requirement sections** (`Must have`, `Minimum Requirements`,
  `Pre-requisites`, `Prerequisites`, `Required skills`, `Requirements`,
  `Qualifications`) are parsed by the deterministic gate. If a section has
  concrete items and none matches a `core`/`strong` skill, the job is rejected
  with reason `hard_requirements` before the LLM. Generic words such as `API`
  and `web development` are ignored, `avoid` does not count as a match, and
  descriptions with the truncation marker (`… more`) bypass this deterministic
  check so they can still reach the truncation `review` path. The prompt's
  `hard_requirements_met=false` flag remains a fallback for sections the parser
  cannot classify.

## Dispatch

- Every job that passes the gate, hard requirements and `notify.min_score`
  (default 55), or is unscored: individual alert with its score shown.
- The LLM score no longer decides alert versus digest, but it is a quality
  floor: score below `min_score` or verdict `skip` is skipped. A failed
  `hard_requirements_met` flag still skips the job.
- Unscored jobs (LLM off or outage) follow the same alert caps; an incomplete LLM batch is a provider failure and falls back.
- More than 3 alerts in 10 minutes: one digest.
- More than 6 alerts in an hour: held for the next digest window.
- Older than `gates.max_job_age_hours`: skipped.
- No quiet hours by design; silence is controlled on the Telegram side.

## Review queue

- A gate rejection goes to review only when the sole rejection code is
  `no_core` and the description contains Upwork's truncation marker
  (`… more` / `... more`).
- Review jobs get status `review` and a Telegram message with title, link and
  reason. No LLM score is created.
- For rejections already stored before the rule existed, `workbot review --url
  URL` or `--latest N` re-checks them and moves the suspicious ones to review.
- Any other rejection reason (budget, dealbreaker, payment, proposals, avoided
  stack) keeps the job `rejected`.

## Delivery

- Telegram cards with score, budget, client signals, fits, risks, direct link
  and feedback buttons.
- Digest message with a list of jobs and per-job 👍/👎 buttons.
- Feedback buttons use short SQLite rowid callback tokens, comfortably under
  Telegram's 64-byte `callback_data` limit. Legacy URL callbacks already sent
  are still accepted.
- Failed alerts are recorded as `pending`/`failed` and retried at the start of
  the next cycle. Permanent Telegram 4xx errors become `failed_permanent` and
  are not retried.
- Commands `/job`, `/status`, `/stats`, `/last`, `/help`.
- Console notifier for dry-run, replay and tests.

## Manual intake

- `workbot add` and `/job` create a job with `source=manual` and send it
  through the same gate, score and dispatch.

## Redispatch

- `workbot redispatch --url URL` or `--latest N` reloads `held`/`skipped` jobs,
  re-runs the rules gate and sends the survivors under the current policy with
  their stored score.
- It does not reparse or rescore and does not call the LLM. Stale jobs are
  skipped; gate failures become `rejected`.
- `status` shows the latest jobs with status, score and the last
  parse/status-update timestamp.

## Persistence

SQLite with WAL and additive migrations:

| Table | Content |
|---|---|
| `emails` | Raw MIME compressed, parser version, job count |
| `jobs` | Normalized job fields, status |
| `rules` | Gate verdict and reasons per job |
| `scores` | LLM score, fits, gaps, risks, angle, provider |
| `notifications` | Channel, kind, status (`pending`, `failed`, `failed_permanent`, `sent`, `skipped`) and timestamp |
| `feedback` | 👍/👎 per job |
| `meta` | Key/value state (UID cursor, bootstrap, offsets) |

Job states: `new`, `seen`, `rejected`, `review`, `pending`, `failed`, `notified`, `held`, `digested`, `skipped`.

## Languages

- English and Brazilian Portuguese for CLI, Telegram cards, digests, manual
  commands, rule reasons and validation messages.
- `app.language`, `--lang` or `WORKBOT_LANG`.
- Logs stay in English; stored reasons keep the language they were written in.
- The prompt asks the model to answer in the active language.

## Operations on Windows

- `scripts/bootstrap.cmd` is the one-command setup: Python detection, `init`,
  hidden secret prompts, registry writes after confirmation, `selftest`,
  `backfill` and autostart; it also registers `WORKBOT_CONFIG`/`WORKBOT_PROFILE`.
- `scripts/workbot.cmd` launcher: loads secrets, config/profile paths and a CA
  bundle from the user registry, picks a working interpreter.
- The uv-installed `workbot` command hydrates the same Windows environment
  automatically; `fake-run` works from the wheel.
- Autostart at login through the Startup folder, no admin.
- Alternative Task Scheduler installer where permissions allow.
- Single-instance lock file plus `workbot stop`.
- Rotating log with a start marker (version and PID).
- `selftest` for database, IMAP, Telegram and LLM.

## Feedback report

- 👍/👎 buttons on individual alert cards; the latest vote per job wins.
- `workbot feedback` prints rated jobs, precision among rated alerts, average
  score per signal, score bands and the recent 👎 jobs.
- `workbot feedback --json` exposes the same data for scripts and the future
  portfolio page.
- Descriptive only: no profile suggestions, no threshold changes, no automatic
  writes.
- Only individual alerts and digest messages have feedback buttons. Held and
  skipped jobs are not rated, so precision refers to rated alerts, not to the
  whole feed.

## Inspection

- `workbot show URL` prints the stored rules verdict and reasons, score details,
  notifications and latest feedback for one job; it canonicalizes the URL and
  exits `2` for an unknown job without modifying any table.
- `workbot rejected --days N` lists jobs whose current status is `rejected` or
  `skip`, with their stored rule reasons and decision timestamp; skip rows show
  a derived reason such as low score or LLM `verdict=skip`. `review` jobs are
  excluded because they are delivered to Telegram for review. `--days` defaults
  to 7, `0` means all time, and a negative value exits `2`.

## Platforms

Windows and Linux share the same pipeline, database, rules, scoring, delivery
and tests. The launcher/install form, autostart, secret persistence, stop signal
and CA bundle handling differ; the installed command now matches the Windows
launcher's environment hydration, but remains a package snapshot. The complete
comparison is in [platforms.md](platforms.md)
and the step-by-step guides are [Windows](quickstart-windows.md) and
[Linux](quickstart-linux.md).

## Quality and security

- 203 offline tests, no network in the suite.
- CI on Ubuntu and Windows: compile, tests, config check, offline demo, hygiene
  and Linux/Windows bootstrap checks; a separate wheel job tests installation
  and `uvx`.
- Repository hygiene check blocks committed databases, logs and secret patterns.
- Secrets only in environment variables; `config.toml`, `profile.toml` and the
  database are not versioned.
- IMAP mailbox opened read-only.

## Costs and footprint

- IMAP and Telegram: free.
- Free model chain: zero cost while free endpoints answer.
- Paid fallback: only on free failure; low volume by design.
- No browser, no VPS and no always-on server required. Missing time is delayed
  processing, not lost mail.

## Deliberately not included

- No Upwork login, page scraping or browser automation.
- No auto-bid or automatic proposals.
- No multi-user mode.
- No web dashboard.
- No WhatsApp or webhook sources.
