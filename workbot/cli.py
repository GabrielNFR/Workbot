"""Command line interface."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from datetime import timedelta
from pathlib import Path

from . import __version__
from .analyze.llm import LlmClient, list_free_models
from .config import (
    AppSettings,
    ConfigError,
    LlmSettings,
    NotifySettings,
    load_config,
    resolve_secret,
)
from .daemon import run_forever
from .feedback import feedback_report
from .i18n import set_language, t
from .init_wizard import run_init
from .logging_setup import setup_logging
from .lockfile import AlreadyRunning, InstanceLock, read_pid
from .models import canonicalize, to_iso, utcnow
from .notify import build_notifier
from .notify.console import ConsoleNotifier
from .parse.upwork_email import parse_email
from .pipeline import Pipeline
from .profile import Profile, ProfileError, load_profile
from .redispatch import redispatch
from .reparse import reparse
from .review import review_rejected
from .runtime import prepare_runtime
from .sources import SourceError, build_imap_source
from .sources.imap_alert import LAST_UID_KEY, UIDVALIDITY_KEY
from .sources.manual import TelegramCommands, parse_manual_text
from .store import Store

DEFAULT_PROFILE = "profile.toml"


def _read_email(path: str) -> bytes:
    if path == "-":
        return sys.stdin.buffer.read()
    return Path(path).read_bytes()


def _demo_email_bytes() -> bytes:
    from importlib.resources import files

    return files("workbot").joinpath("templates", "sample_alert.eml").read_bytes()


def _common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", default=argparse.SUPPRESS)
    parser.add_argument("--profile", default=argparse.SUPPRESS)
    parser.add_argument("--lang", default=argparse.SUPPRESS)
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(
        prog="workbot",
        description="Upwork job alerts filtered by AI.",
    )
    parser.add_argument("--config", default=None, help="path to config.toml")
    parser.add_argument(
        "--profile",
        default=None,
        help="path to profile.toml (default: WORKBOT_PROFILE or profile.toml)",
    )
    parser.add_argument("--lang", default=None, help="en or pt-BR (overrides config)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("version", help="show version")

    config_check = subparsers.add_parser(
        "config-check", parents=[common], help="validate config and profile"
    )
    config_check.add_argument("--imap", action="store_true", help="require IMAP settings")
    config_check.add_argument(
        "--delivery",
        action="store_true",
        help="require Telegram settings when dry_run is false",
    )
    init_parser = subparsers.add_parser(
        "init",
        parents=[common],
        help="create config.toml and profile.toml interactively",
    )
    init_parser.add_argument(
        "--force", action="store_true", help="overwrite existing files"
    )

    inspect = subparsers.add_parser(
        "inspect-mail", parents=[common], help="show what the parser extracts from a .eml"
    )
    inspect.add_argument("email", help="path to a .eml file or '-' for stdin")
    inspect.add_argument("--json", action="store_true", dest="as_json")

    replay = subparsers.add_parser(
        "replay", parents=[common], help="run the pipeline over a .eml without IMAP"
    )
    replay.add_argument("email")
    replay.add_argument("--bootstrap", action="store_true")
    replay.add_argument("--no-llm", action="store_true")

    run = subparsers.add_parser("run", parents=[common], help="one IMAP read cycle")
    run.add_argument("--bootstrap", action="store_true", help="mark everything as seen")
    run.add_argument("--no-llm", action="store_true")

    subparsers.add_parser("backfill", parents=[common], help="alias for run --bootstrap")

    daemon = subparsers.add_parser("daemon", parents=[common], help="continuous loop")
    daemon.add_argument("--no-llm", action="store_true")

    add = subparsers.add_parser("add", parents=[common], help="score a job you paste manually")
    add.add_argument("url")
    add.add_argument("--text", default="", help="job description")
    add.add_argument("--title", default=None)

    subparsers.add_parser("status", parents=[common], help="bot state")
    subparsers.add_parser("stats", parents=[common], help="database counters")
    show_parser = subparsers.add_parser(
        "show", parents=[common], help="show rules, score, notifications and feedback"
    )
    show_parser.add_argument("url", help="job URL")
    rejected_parser = subparsers.add_parser(
        "rejected", parents=[common], help="list gate rejections with reasons"
    )
    rejected_parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="only rejections from the last N days; 0 for all",
    )
    feedback_parser = subparsers.add_parser(
        "feedback", parents=[common], help="feedback counts and recent 👎 jobs"
    )
    feedback_parser.add_argument(
        "--days", type=int, default=0, help="only feedback from the last N days"
    )
    feedback_parser.add_argument(
        "--json", action="store_true", help="print the report as JSON"
    )
    subparsers.add_parser("stop", parents=[common], help="stop the running daemon")
    reparse_parser = subparsers.add_parser(
        "reparse",
        parents=[common],
        help="reprocess stored raw e-mails with the current parser",
    )
    limit_group = reparse_parser.add_mutually_exclusive_group()
    limit_group.add_argument(
        "--oldest", type=int, default=None, help="max oldest e-mails to process"
    )
    limit_group.add_argument(
        "--latest", type=int, default=None, help="max newest e-mails to process"
    )
    reparse_parser.add_argument(
        "--rescore",
        action="store_true",
        help="re-run rules and LLM score without notifying",
    )
    redispatch_parser = subparsers.add_parser(
        "redispatch",
        parents=[common],
        help="resend held/skipped jobs under the current policy",
    )
    redispatch_group = redispatch_parser.add_mutually_exclusive_group(required=True)
    redispatch_group.add_argument(
        "--latest", type=int, help="max newest eligible jobs"
    )
    redispatch_group.add_argument("--url", help="one job URL")
    redispatch_parser.add_argument(
        "--json", action="store_true", help="print the report as JSON"
    )
    review_parser = subparsers.add_parser(
        "review",
        parents=[common],
        help="move suspected truncation rejections to review",
    )
    review_group = review_parser.add_mutually_exclusive_group(required=True)
    review_group.add_argument("--latest", type=int, help="max newest rejected jobs")
    review_group.add_argument("--url", help="one rejected job URL")
    review_parser.add_argument(
        "--json", action="store_true", help="print the report as JSON"
    )
    subparsers.add_parser(
        "selftest", parents=[common], help="check config, database, IMAP, Telegram and LLM"
    )
    subparsers.add_parser(
        "llm-models", parents=[common], help="list zero-priced models on the provider"
    )
    subparsers.add_parser("fake-run", help="offline pipeline over the fixture")

    return parser


def _explicit_language(args: argparse.Namespace) -> str | None:
    return getattr(args, "lang", None) or os.environ.get("WORKBOT_LANG")


def _load_app(
    args: argparse.Namespace, *, require_imap: bool = False, require_telegram: bool = False
) -> AppSettings:
    settings = load_config(
        args.config, require_imap=require_imap, require_telegram=require_telegram
    )
    explicit = _explicit_language(args)
    if explicit:
        set_language(explicit)
    return settings


def _load_profile(args: argparse.Namespace) -> Profile:
    return load_profile(_profile_path(args))


def _profile_path(args: argparse.Namespace) -> str:
    return args.profile or os.environ.get("WORKBOT_PROFILE") or DEFAULT_PROFILE


def _off_llm(settings: AppSettings) -> LlmClient:
    from dataclasses import replace

    return LlmClient(
        replace(settings.llm, strategy="off"), language=settings.language
    )


def cmd_init(args: argparse.Namespace) -> int:
    return run_init(
        Path(getattr(args, "config", None) or "config.toml"),
        Path(args.profile or DEFAULT_PROFILE),
        force=bool(args.force),
        default_language=_explicit_language(args) or "en",
    )


def cmd_inspect(args: argparse.Namespace) -> int:
    parsed = parse_email(_read_email(args.email))
    if args.as_json:
        print(
            json.dumps(
                {
                    "subject": parsed.subject,
                    "sender": parsed.sender,
                    "received_at": parsed.received_at.isoformat() if parsed.received_at else None,
                    "notes": parsed.notes,
                    "jobs": [job.to_row() for job in parsed.jobs],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"{t('cli.inspect_subject'):<10}: {parsed.subject}")
    print(f"{t('cli.inspect_sender'):<10}: {parsed.sender}")
    print(f"{t('cli.inspect_received'):<10}: {parsed.received_at}")
    print(f"{t('cli.inspect_jobs'):<10}: {len(parsed.jobs)}")
    for note in parsed.notes:
        print(f"{t('cli.inspect_warning'):<10}: {note}")
    for index, job in enumerate(parsed.jobs, start=1):
        print(f"\n[{index}] {job.title}")
        print(f"    {t('cli.inspect_url'):<9}: {job.canonical_url}")
        print(
            f"    {t('cli.inspect_type'):<9}: {job.job_type} | "
            f"{t('cli.inspect_budget')}: {job.budget_raw}"
        )
        print(f"    {t('cli.inspect_range'):<9}: {job.budget_min_usd} - {job.budget_max_usd}")
        print(f"    {t('cli.inspect_client'):<9}: {job.client.to_dict()}")
        print(
            f"    {t('cli.inspect_proposals'):<9}: {job.proposals_raw} | "
            f"{t('cli.inspect_level')}: {job.experience}"
        )
        print(f"    {t('cli.inspect_posted'):<9}: {job.posted_at} ({job.posted_source})")
        print(f"    {t('cli.inspect_description'):<9}: {job.description[:300]}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    profile = _load_profile(args)
    parsed = parse_email(_read_email(args.email))
    return _process_jobs(
        settings,
        profile,
        parsed.jobs,
        bootstrap=args.bootstrap,
        no_llm=args.no_llm,
        console=True,
    )


def cmd_run(args: argparse.Namespace, *, bootstrap: bool = False) -> int:
    settings = _load_app(args, require_imap=True, require_telegram=True)
    profile = _load_profile(args)
    setup_logging(settings.log_level, settings.log_path)
    store = Store(settings.db_path)
    no_llm = bool(getattr(args, "no_llm", False))
    pipeline = Pipeline(
        settings, profile, store, build_notifier(settings), _llm(settings, no_llm)
    )
    try:
        source = build_imap_source(settings, store)
        report = pipeline.run_once(source) if not bootstrap else _bootstrap(pipeline, source)
    except SourceError as exc:
        print(t("cli.source_error", error=exc), file=sys.stderr)
        return 2
    finally:
        store.close()
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0


def _bootstrap(pipeline: Pipeline, source) -> object:
    jobs = source.fetch()
    report = pipeline.process(jobs, bootstrap=True)
    pipeline.store.kv_set("bootstrapped", "1")
    return report


def cmd_daemon(args: argparse.Namespace) -> int:
    settings = _load_app(args, require_imap=True, require_telegram=True)
    profile = _load_profile(args)
    setup_logging(settings.log_level, settings.log_path)
    store = Store(settings.db_path)
    no_llm = bool(getattr(args, "no_llm", False))
    pipeline = Pipeline(
        settings, profile, store, build_notifier(settings), _llm(settings, no_llm)
    )
    source = build_imap_source(settings, store)

    commands = None
    if settings.telegram and resolve_secret(settings.telegram.token_env):
        from .notify.telegram import TelegramNotifier

        client = TelegramNotifier(
            resolve_secret(settings.telegram.token_env) or "",
            settings.telegram.chat_id,
            language=settings.language,
        )
        commands = TelegramCommands(
            client, store, settings, language=settings.language
        )

    lock = InstanceLock(settings.data_dir / "daemon.lock")
    try:
        lock.acquire()
    except AlreadyRunning as exc:
        print(t("cli.daemon_running", pid=exc.pid or "?"), file=sys.stderr)
        return 2

    print(t("cli.daemon_started", db=settings.db_path))
    try:
        run_forever(pipeline, source, settings, commands=commands)
    finally:
        lock.release()
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    settings = _load_app(args, require_telegram=True)
    profile = _load_profile(args)
    job = parse_manual_text(args.text, url=args.url, title=args.title)
    if job is None:
        print(t("cli.invalid_url"), file=sys.stderr)
        return 2
    return _process_jobs(settings, profile, [job], bootstrap=False, no_llm=False)


def _process_jobs(
    settings: AppSettings,
    profile: Profile,
    jobs,
    *,
    bootstrap: bool,
    no_llm: bool,
    console: bool = False,
    store: Store | None = None,
) -> int:
    own_store = store is None
    store = store or Store(settings.db_path)
    use_console = console or settings.notify.dry_run
    notifier = (
        ConsoleNotifier(prefix="[dry-run] ", language=settings.language)
        if use_console
        else build_notifier(settings)
    )
    pipeline = Pipeline(settings, profile, store, notifier, _llm(settings, no_llm))
    try:
        report = pipeline.process(jobs, bootstrap=bootstrap)
    finally:
        if own_store:
            store.close()
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    return 0


def _llm(settings: AppSettings, no_llm: bool) -> LlmClient:
    if no_llm:
        return _off_llm(settings)
    return LlmClient(settings.llm, language=settings.language)


def cmd_reparse(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    profile = _load_profile(args) if args.rescore else None
    store = Store(settings.db_path)
    try:
        report = reparse(
            store,
            oldest=args.oldest,
            latest=args.latest,
            rescore=args.rescore,
            profile=profile,
            settings=settings,
        )
    finally:
        store.close()

    if report.emails == 0:
        print(t("cli.reparse_empty"))
        return 0
    print(
        t(
            "cli.reparse_done",
            emails=report.emails,
            inserted=report.inserted,
            updated=report.updated,
            failed=report.failed,
        )
    )
    if args.rescore:
        print(t("cli.reparse_rescore", scored=report.rescored, rejected=report.rejected))
        if report.llm_error:
            print(t("cli.reparse_llm_error", error=report.llm_error), file=sys.stderr)
    return 0


def cmd_feedback(args: argparse.Namespace) -> int:
    if args.days < 0:
        print(t("cli.feedback_days_invalid"), file=sys.stderr)
        return 2

    settings = _load_app(args)
    store = Store(settings.db_path)
    try:
        report = feedback_report(store, days=args.days or None)
    finally:
        store.close()

    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        return 0
    if report.total == 0:
        print(t("cli.feedback_none"))
        return 0

    def _score(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.0f}"

    precision = (
        f"{report.precision * 100:.0f}" if report.precision is not None else "n/a"
    )
    print(
        t(
            "cli.feedback_summary",
            total=report.total,
            up=report.up,
            down=report.down,
            precision=precision,
        )
    )
    print(
        t(
            "cli.feedback_scores",
            up=_score(report.score_up),
            down=_score(report.score_down),
        )
    )

    bands = [
        (label, counts)
        for label, counts in report.bands.items()
        if counts["up"] or counts["down"]
    ]
    if bands:
        print(t("cli.feedback_bands"))
        for label, counts in bands:
            print(f"  {label:<8}: {counts['up']} 👍, {counts['down']} 👎")

    if report.bad_jobs:
        print(t("cli.feedback_bad"))
        for item in report.bad_jobs:
            score = "-" if item["score"] is None else f"{item['score']:.0f}"
            print(f"  [{score}] {item['title'][:70]} -> {item['url']}")

    print(t("cli.feedback_note"))
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    lock_path = settings.data_dir / "daemon.lock"
    pid_path = settings.data_dir / "daemon.pid"

    probe = InstanceLock(lock_path)
    try:
        probe.acquire()
    except AlreadyRunning:
        pass
    else:
        probe.release()
        print(t("cli.stop_none"))
        return 0

    pid = read_pid(pid_path)
    if pid is None:
        print(t("cli.stop_none"))
        return 0

    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        print(t("cli.stop_failed", pid=pid, error=exc), file=sys.stderr)
        return 2

    time.sleep(0.5)
    confirm = InstanceLock(lock_path)
    try:
        confirm.acquire()
    except AlreadyRunning as exc:
        print(t("cli.stop_failed", pid=pid, error=exc), file=sys.stderr)
        return 2
    else:
        confirm.release()
    print(t("cli.stop_done", pid=pid))
    return 0


def cmd_redispatch(args: argparse.Namespace) -> int:
    settings = _load_app(args, require_telegram=True)
    profile = _load_profile(args)
    store = Store(settings.db_path)
    try:
        report = redispatch(
            store,
            profile,
            settings,
            build_notifier(settings),
            latest=args.latest,
            url=args.url,
        )
    finally:
        store.close()

    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        return 0
    if report.processed == 0:
        print(t("cli.redispatch_empty"))
        return 0
    print(
        t(
            "cli.redispatch_done",
            processed=report.processed,
            alerts=report.alerts,
            held=report.held,
            skipped=report.skipped,
            rejected=report.rejected,
            duplicates=report.duplicates,
            failed=report.failed,
            digests=report.digests,
        )
    )
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    settings = _load_app(args, require_telegram=True)
    profile = _load_profile(args)
    store = Store(settings.db_path)
    try:
        report = review_rejected(
            store,
            profile,
            settings,
            build_notifier(settings),
            latest=args.latest,
            url=args.url,
        )
    finally:
        store.close()

    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        return 0
    if report.processed == 0:
        print(t("cli.review_empty"))
        return 0
    print(t("cli.review_done", processed=report.processed, moved=report.moved))
    return 0


def _skip_reason(
    score: int | None, verdict: str | None, minimum: int
) -> str:
    if score is not None and score < minimum:
        return t("cli.skip_reason_low_score", score=score, floor=minimum)
    if verdict == "skip":
        return t("cli.skip_reason_verdict_skip")
    return t("cli.skip_reason_other")


def cmd_show(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    store = Store(settings.db_path)
    try:
        url = canonicalize(args.url)
        row = store.get_job_row(url)
        if row is None:
            print(t("cli.show_not_found", url=args.url), file=sys.stderr)
            return 2

        print(f"{t('cli.show_title'):<12}: {row['title']}")
        print(f"{t('cli.show_url'):<12}: {row['url']}")
        print(f"{t('cli.show_status'):<12}: {row['status']}")

        rules = store.get_rules(url)
        if rules is not None:
            print(
                f"{t('cli.show_rules'):<12}: "
                f"{rules['verdict']} ({rules['created_at']})"
            )
            try:
                reasons = json.loads(rules["reasons_json"] or "[]")
            except (TypeError, ValueError):
                reasons = []
            if reasons:
                print(f"{t('cli.show_reasons'):<12}:")
                for reason in reasons:
                    print(f"  - {reason}")
            else:
                print(f"{t('cli.show_reasons'):<12}: {t('cli.show_none')}")
        else:
            print(f"{t('cli.show_rules'):<12}: {t('cli.show_none')}")

        score = store.get_score(url)
        if score is not None:
            value = "n/a" if score.score is None else str(score.score)
            print(
                f"{t('cli.show_score'):<12}: "
                f"{value} ({score.verdict}, {score.model or '-'})"
            )
            for key, values in (
                ("cli.show_fits", score.fits),
                ("cli.show_gaps", score.gaps),
                ("cli.show_risks", score.risks),
            ):
                if values:
                    print(f"{t(key):<12}: {', '.join(values)}")
            if score.angle:
                print(f"{t('cli.show_angle'):<12}: {score.angle}")
        else:
            print(f"{t('cli.show_score'):<12}: {t('cli.show_none')}")

        if row["status"] == "skip":
            print(
                f"{t('cli.show_skip'):<12}: "
                f"{_skip_reason(score.score if score else None, score.verdict if score else None, settings.notify.min_score)}"
            )

        notifications = store.notifications_for(url)
        if notifications:
            print(f"{t('cli.show_notifications')}:")
            for row in notifications:
                print(
                    f"  - {row['kind']} {row['channel']} "
                    f"{row['status']} {row['created_at']}"
                )
        else:
            print(f"{t('cli.show_notifications'):<12}: {t('cli.show_none')}")

        feedback = store.latest_feedback(url)
        if feedback is not None:
            print(
                f"{t('cli.show_feedback'):<12}: "
                f"{feedback['signal']} ({feedback['created_at']})"
            )
        else:
            print(f"{t('cli.show_feedback'):<12}: {t('cli.show_none')}")
    finally:
        store.close()
    return 0


def cmd_rejected(args: argparse.Namespace) -> int:
    if args.days < 0:
        print(t("cli.rejected_days_invalid"), file=sys.stderr)
        return 2

    settings = _load_app(args)
    store = Store(settings.db_path)
    try:
        since = (
            None
            if args.days == 0
            else to_iso(utcnow() - timedelta(days=args.days))
        )
        rows = store.rejected_with_reasons(since)
        window = (
            t("cli.rejected_window_all")
            if args.days == 0
            else t("cli.rejected_window_days", days=args.days)
        )
        print(t("cli.rejected_header", window=window, count=len(rows)))
        if not rows:
            print(t("cli.rejected_none"))
            return 0
        for row in rows:
            score = "—" if row["score"] is None else str(row["score"])
            print(f"  [{row['status']} {score}] {row['title'][:70]} -> {row['url']}")
            if row["status"] == "skip":
                reason_text = _skip_reason(
                    row["score"],
                    row["score_verdict"],
                    settings.notify.min_score,
                )
            else:
                try:
                    reasons = json.loads(row["reasons_json"] or "[]")
                except (TypeError, ValueError):
                    reasons = []
                reason_text = "; ".join(reasons) if reasons else t("cli.show_none")
            print(f"    {t('cli.rejected_reasons')}: {reason_text}")
            print(f"    {t('cli.rejected_at')}: {row['rejected_at']}")
    finally:
        store.close()
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    store = Store(settings.db_path)
    try:
        last_poll = store.kv_get("last_poll_at")
        pid = read_pid(settings.data_dir / "daemon.pid")
        print(f"{t('cli.status_db'):<14}: {settings.db_path}")
        print(f"{t('cli.status_pid'):<14}: {pid or '-'}")
        print(f"{t('cli.status_boot'):<14}: {store.kv_get('bootstrapped') or '-'}")
        print(f"{t('cli.status_poll'):<14}: {last_poll or t('cli.never')}")
        print(f"{t('cli.status_uid'):<14}: {store.kv_get(LAST_UID_KEY) or '0'}")
        print(f"{t('cli.status_uidvalidity'):<14}: {store.kv_get(UIDVALIDITY_KEY) or '-'}")
        print(f"{t('cli.status_fail'):<14}: {store.kv_get('llm_consecutive_failures') or '0'}")
        print(f"{t('cli.status_stats'):<14}: {store.stats()}")
        print(f"{t('cli.status_feedback'):<14}: {store.feedback_summary()}")
        print(f"\n{t('cli.last_jobs')}:")
        for row in store.list_jobs(limit=5):
            score = store.get_score(row["url"])
            score_text = (
                str(score.score)
                if score is not None and score.score is not None
                else "—"
            )
            print(
                f"  [{row['status']} {score_text}] "
                f"{row['updated_at'] or row['created_at']} "
                f"{row['title'][:70]} -> {row['url']}"
            )
    finally:
        store.close()
    return 0


def cmd_fake_run() -> int:
    import shutil
    import uuid

    data_dir = Path.cwd() / ".ci-tmp" / uuid.uuid4().hex
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        settings = AppSettings(
            data_dir=data_dir,
            llm=LlmSettings(strategy="off"),
            notify=NotifySettings(dry_run=True),
        )
        profile = Profile(
            core_skills=("Python", "FastAPI", "React", "TypeScript"),
            strong_skills=("Postgres", "Docker", "AWS", "Playwright"),
            avoid_skills=("WordPress", "Shopify", "PHP"),
            dealbreakers=(
                "unpaid test",
                "free test",
                "free work",
                "agency only",
                "must be online 9-5",
            ),
            headline="Dev full-stack (Python/React) focado em automacao, APIs e SaaS",
        )
        parsed = parse_email(_demo_email_bytes())
        for job in parsed.jobs:
            # The fixture is a frozen e-mail; without this the age gate would
            # hold everything once the file is older than max_job_age_hours.
            job.posted_at = None
            job.posted_source = "fixture"
        print(t("cli.fixture", count=len(parsed.jobs)))
        return _process_jobs(
            settings, profile, parsed.jobs, bootstrap=False, no_llm=True, console=True
        )
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


def cmd_selftest(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    _load_profile(args)
    results: list[tuple[str, str, str]] = []

    try:
        store = Store(settings.db_path)
        store.close()
        results.append((t("cli.database"), "ok", str(settings.db_path)))
    except Exception as exc:  # pragma: no cover - environment specific
        results.append((t("cli.database"), "fail", str(exc)))

    if settings.imap and resolve_secret(settings.imap.password_env):
        import imaplib

        try:
            with imaplib.IMAP4_SSL(settings.imap.host, settings.imap.port) as connection:
                connection.login(
                    settings.imap.user, resolve_secret(settings.imap.password_env) or ""
                )
                connection.select(settings.imap.mailbox, readonly=True)
            results.append(("imap", "ok", settings.imap.mailbox))
        except Exception as exc:
            results.append(("imap", "fail", str(exc)))
    else:
        results.append(("imap", "skip", t("cli.imap_skip")))

    if settings.telegram and resolve_secret(settings.telegram.token_env):
        from .notify.telegram import TelegramNotifier

        try:
            client = TelegramNotifier(
                resolve_secret(settings.telegram.token_env) or "",
                settings.telegram.chat_id,
                language=settings.language,
            )
            me = client.get_me()
            results.append(("telegram", "ok", str((me or {}).get("result", {}).get("username"))))
        except Exception as exc:
            results.append(("telegram", "fail", str(exc)))
    else:
        results.append(("telegram", "skip", t("cli.telegram_skip")))

    provider = settings.llm.providers[0] if settings.llm.providers else None
    if provider and resolve_secret(provider.api_key_env):
        try:
            models = list_free_models(provider)
            results.append(
                (
                    "llm",
                    "ok",
                    t("cli.llm_ok", name=provider.name, count=len(models)),
                )
            )
        except Exception as exc:
            results.append(("llm", "fail", str(exc)))
    else:
        results.append(("llm", "skip", t("cli.llm_skip")))

    failed = False
    for name, status, detail in results:
        print(f"{status:4} {name:9} {detail}")
        failed = failed or status == "fail"
    return 1 if failed else 0


def cmd_llm_models(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    if not settings.llm.providers:
        print(t("cli.no_providers"), file=sys.stderr)
        return 2
    provider = settings.llm.providers[0]
    if not resolve_secret(provider.api_key_env):
        print(t("cli.need_key", env=provider.api_key_env), file=sys.stderr)
        return 2
    try:
        models = list_free_models(provider)
    except Exception as exc:
        print(t("cli.models_error", error=exc), file=sys.stderr)
        return 1
    print("\n".join(models) if models else t("cli.no_free"))
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover - non-standard stream
            pass

    parser = build_parser()
    args = parser.parse_args(argv)
    set_language(_explicit_language(args) or "en")

    try:
        if args.command == "version":
            print(f"workbot {__version__}")
            return 0
        if args.command == "init":
            return cmd_init(args)
        if args.command == "config-check":
            settings = _load_app(
                args, require_imap=args.imap, require_telegram=args.delivery
            )
            profile = _load_profile(args)
            print(f"{t('cli.config_ok')}  : {args.config or 'config.toml'} ({settings.db_path})")
            print(
                f"{t('cli.profile_ok')}  : {_profile_path(args)} "
                f"({t('cli.core_skills', count=len(profile.core_skills))})"
            )
            return 0
        if args.command == "inspect-mail":
            return cmd_inspect(args)
        if args.command == "replay":
            return cmd_replay(args)
        if args.command == "run":
            return cmd_run(args, bootstrap=args.bootstrap)
        if args.command == "backfill":
            return cmd_run(args, bootstrap=True)
        if args.command == "daemon":
            return cmd_daemon(args)
        if args.command == "add":
            return cmd_add(args)
        if args.command == "status":
            return cmd_status(args)
        if args.command == "show":
            return cmd_show(args)
        if args.command == "rejected":
            return cmd_rejected(args)
        if args.command == "stop":
            return cmd_stop(args)
        if args.command == "feedback":
            return cmd_feedback(args)
        if args.command == "reparse":
            return cmd_reparse(args)
        if args.command == "redispatch":
            return cmd_redispatch(args)
        if args.command == "review":
            return cmd_review(args)
        if args.command == "stats":
            settings = _load_app(args)
            store = Store(settings.db_path)
            try:
                print(json.dumps(store.stats(), ensure_ascii=False, indent=2))
                print(json.dumps(store.feedback_summary(), ensure_ascii=False, indent=2))
            finally:
                store.close()
            return 0
        if args.command == "llm-models":
            return cmd_llm_models(args)
        if args.command == "selftest":
            return cmd_selftest(args)
        if args.command == "fake-run":
            return cmd_fake_run()
    except (ConfigError, ProfileError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except SourceError as exc:
        print(t("cli.source_error", error=exc), file=sys.stderr)
        return 2

    parser.print_help()
    return 1


def entrypoint() -> int:
    """Console entry point used by the installed `workbot` command."""
    prepare_runtime()
    return main()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(entrypoint())
