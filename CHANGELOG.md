# Changelog

## 3.0.0 - 2026-12-19

### Breaking changes

- Relative `app.data_dir` paths now resolve against the directory containing the selected config file instead of the repository root. A config at the repository root keeps the same `.workbot/` location; configs stored elsewhere must update relative `data_dir` values.

### Features and fixes

- Add Linux one-command setup: `scripts/bootstrap.sh`, automatic loading of `~/.config/workbot/env` in `workbot/runtime.py`, user systemd install/uninstall helpers, and Linux bootstrap checks in CI. Secrets use `~/.config/workbot/env` with mode `600` and no shell profile edit.
- Make the installed command reach parity with the Windows launcher: `workbot/runtime.py` hydrates secrets, config/profile paths and CA bundle; `bootstrap` registers `WORKBOT_CONFIG`/`WORKBOT_PROFILE`; `WORKBOT_PROFILE` is supported; `fake-run` uses bundled demo data and works from the wheel.
- Add installable package metadata (`pyproject.toml`) with the `workbot` console entry point, dynamic version, templates as package data, and wheel build/install smoke checks in CI; clone launchers remain supported.
- Add Windows `scripts/bootstrap.cmd`/`bootstrap.ps1`: Python 3.11+ detection shared with the launcher, `init`, hidden secret prompts saved to the user registry after confirmation, `selftest`, and optional backfill/autostart; `-Check` runs in Windows CI.
- Add a deterministic hard-requirement gate: explicit `Must have`/`Minimum Requirements`/`Pre-requisites` sections reject before the LLM unless a concrete item matches core/strong; generic terms and truncated descriptions are excluded, preserving the truncation review path.
- Add `workbot show URL` (read-only rules/reasons, score, notifications, feedback) and `workbot rejected --days N` (rejected/skipped jobs with reasons; default 7, 0 all) for inspecting stored decisions without opening SQLite; `rejected` excludes `review` jobs and shows derived reasons for skipped jobs.
- Add `workbot init`: an interactive setup wizard that generates and validates `config.toml` and `profile.toml` from package templates, refuses to overwrite without `--force`, and prints the secrets checklist without writing secrets.
- Restore a configurable score floor: `notify.min_score` defaults to 55; jobs below it or with verdict `skip` are skipped again. Unscored jobs still alert.

## 2.0.0 - 2026-12-14

### Breaking changes

- `workbot reparse --limit` was removed; use `--oldest N` for the N oldest e-mails or `--latest N` for the N newest.
- Score thresholds no longer decide delivery. Every job that passes the rules and hard requirements alerts immediately; the digest is only the throttle overflow, and stale jobs are skipped.
- `workbot status` latest-job lines now include status, score and last parse/status timestamp.

### Features and fixes

- `workbot redispatch --url` / `--latest N` re-sends existing held/skipped jobs under the current policy with their stored score; it does not reparse or rescore.
- Feedback callbacks now use short rowid tokens, so long job URLs stay under Telegram's 64-byte `callback_data` limit; legacy URL callbacks remain accepted.
- Failed alert sends are recorded as pending/failed and retried at the start of the next cycle; permanent Telegram 4xx errors are marked failed and not retried.
- `workbot review --url` / `--latest N` re-checks stored rejections and moves only suspected truncation cases to `review`.
- `workbot reparse --latest N` processes the N newest stored e-mails; `--oldest N` processes the N oldest and the two are mutually exclusive.
- Prompt v5: `hard_requirements_met=false` is enforced as a skip even when the deterministic gate passes.
- Suspected truncation (sole `no_core` rejection on a description containing `… more`) goes to a review message with status `review`; other rejections stay `rejected`.
- Unscored jobs now obey the alert caps, and an incomplete LLM response is treated as a provider failure with fallback.
- Detect IMAP UIDVALIDITY changes and replay the configured initial lookback without duplicate job alerts. An existing cursor without a recorded UIDVALIDITY is reset once on the first run.
- CI now runs on `v*` tags, so the package artifact is built for version tags.
- Use the alert date to estimate posting times so old e-mails still follow the job age limit.

## 1.1.0 - 2026-12-13

- Invalid TOML or settings now report a configuration error, and live notifications require Telegram instead of silently falling back to the console.
- `config-check --delivery` also validates Telegram/chat/token when `dry_run = false`; the default `config-check` stays static.
- Security policy and contributing guide.
- Docs now show the full Windows and Linux command forms; there is no installed `workbot` binary yet.
- Docs now explain how to start the daemon again after `stop` on Windows and Linux.
- Digest messages now carry per-job 👍/👎 buttons, so digest feedback is stored.
- Prompt v2: `Must have`, `Minimum Requirements` and `Pre-requisites` are an OR gate; no matching item means score ≤30 and verdict `skip`.
- Prompt v4: experience matching uses only the freelancer summary, with no fixed seniority examples.

## 1.0.0 - 2026-12-12

First stable release.

- IMAP ingestion of Upwork job alerts, tolerant parser with real-layout fixtures, and `reparse`.
- Deterministic gate plus the LLM score chain, dispatch to Telegram with feedback buttons.
- Descriptive `workbot feedback` report: counts, precision among rated alerts, score bands and recent 👎 jobs.
- Single-instance lockfile, `workbot stop` and the daemon start marker.
- Bilingual runtime messages and usage guides (English and Brazilian Portuguese).
- Windows launcher, Startup autostart and a Linux systemd unit.
- Security policy and contributing guide.
- 111 offline tests and CI on Ubuntu and Windows.

## 0.2.0

- LLM chain with a pinned free model, the `openrouter/free` router and a paid provider as the last resort. The score records which provider answered.
- Profile gained `summary` (level and proof). The prompt penalizes jobs far above the declared level.
- Windows launcher `scripts/workbot.ps1` and `workbot.cmd`: hydrate secrets and the CA bundle from the user registry.
- Autostart at login through the Startup folder (`install-autostart.ps1` and `uninstall-autostart.ps1`).
- Deterministic `fake-run`: the frozen fixture no longer trips the age gate.
- Bilingual runtime messages (English and Brazilian Portuguese) through a two-catalog `i18n` module, with `app.language`, `--lang` and `WORKBOT_LANG`.
- Real alert layout support: client rating, budgets split across lines, and the e-mail footer trimmed from the description (`parse_version` 2).
- IMAP search no longer reports a phantom new e-mail every cycle.
- Single-instance lockfile with `workbot stop`; the daemon logs its version and PID at start.
- `workbot reparse` reprocesses stored raw e-mails with the current parser; `--rescore` re-runs rules and LLM without notifying.
- Command reference (`docs/commands.md`) and feature list (`docs/features.md`).
- Windows and Linux differences documented, with a systemd user unit template.
- Separate Windows and Linux quickstarts, linked from the README.
- Upwork and Gmail setup guide covering Freelancer Plus, alert preferences, the Gmail filter and the app password.
- Usage guides (setup, quickstarts, commands, platforms) also in Brazilian Portuguese; architecture and features stay English-only.
- Descriptive `workbot feedback` report (counts, precision, score bands and recent 👎); latest vote per job wins and callbacks are validated.
- 111 offline tests.

## 0.1.0

First core version, validated offline.

- IMAP alert ingestion with `Message-ID` dedupe and compressed raw e-mail.
- Layout-tolerant parser: extracts jobs from links, no CSS classes.
- Deterministic gate: hourly/fixed floor, dealbreakers, core skill, client, proposals.
- LLM score with a free-to-paid chain, validated JSON and a rules-only fallback.
- Dispatch with thresholds, batching digest and an hourly cap.
- Telegram notification with feedback buttons; console mode for dry-run.
- CLI: `config-check`, `selftest`, `inspect-mail`, `replay`, `run`, `daemon`, `backfill`, `add`, `status`, `stats`, `llm-models`, `fake-run`.
- 75+ offline tests, CI on Ubuntu and Windows, secret and artifact checks.
