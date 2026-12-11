"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyze.llm import LlmClient, list_free_models
from .config import (
    PROJECT_ROOT,
    AppSettings,
    ConfigError,
    load_config,
    resolve_secret,
)
from .daemon import run_forever
from .logging_setup import setup_logging
from .notify import build_notifier
from .notify.console import ConsoleNotifier
from .parse.upwork_email import parse_email
from .pipeline import Pipeline
from .profile import Profile, ProfileError, load_profile
from .sources import SourceError, build_imap_source
from .sources.manual import TelegramCommands, parse_manual_text
from .store import Store

DEFAULT_PROFILE = "profile.toml"
DEFAULT_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "emails" / "sample_alert.eml"


def _read_email(path: str) -> bytes:
    if path == "-":
        return sys.stdin.buffer.read()
    return Path(path).read_bytes()


def _common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--config", default=argparse.SUPPRESS)
    parser.add_argument("--profile", default=argparse.SUPPRESS)
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(
        prog="workbot",
        description="Alertas de vagas do Upwork filtrados por IA.",
    )
    parser.add_argument("--config", default=None, help="caminho do config.toml")
    parser.add_argument("--profile", default=DEFAULT_PROFILE, help="caminho do profile.toml")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("version", help="mostra a versao")

    config_check = subparsers.add_parser(
        "config-check", parents=[common], help="valida config e perfil"
    )
    config_check.add_argument("--imap", action="store_true", help="exige config de IMAP")

    inspect = subparsers.add_parser(
        "inspect-mail", parents=[common], help="mostra o que o parser extrai de um .eml"
    )
    inspect.add_argument("email", help="arquivo .eml ou '-' para stdin")
    inspect.add_argument("--json", action="store_true", dest="as_json")

    replay = subparsers.add_parser(
        "replay", parents=[common], help="processa um .eml sem tocar no IMAP"
    )
    replay.add_argument("email")
    replay.add_argument("--bootstrap", action="store_true")
    replay.add_argument("--no-llm", action="store_true")

    run = subparsers.add_parser("run", parents=[common], help="um ciclo de leitura do IMAP")
    run.add_argument("--bootstrap", action="store_true", help="marca tudo como visto")
    run.add_argument("--no-llm", action="store_true")

    subparsers.add_parser("backfill", parents=[common], help="alias de run --bootstrap")

    daemon = subparsers.add_parser("daemon", parents=[common], help="loop continuo")
    daemon.add_argument("--no-llm", action="store_true")

    add = subparsers.add_parser("add", parents=[common], help="pontua uma vaga manual")
    add.add_argument("url")
    add.add_argument("--text", default="", help="descricao da vaga")
    add.add_argument("--title", default=None)

    subparsers.add_parser("status", parents=[common], help="estado do robo")
    subparsers.add_parser("stats", parents=[common], help="numeros do banco")
    subparsers.add_parser("selftest", parents=[common], help="checa config, banco, IMAP, Telegram e LLM")
    subparsers.add_parser("llm-models", parents=[common], help="lista modelos gratis do provedor")
    subparsers.add_parser("fake-run", help="pipeline offline sobre a fixture")

    return parser


def _load_app(args: argparse.Namespace, *, require_imap: bool = False) -> AppSettings:
    return load_config(args.config, require_imap=require_imap)


def _load_profile(args: argparse.Namespace) -> Profile:
    return load_profile(args.profile)


def _off_llm(settings: AppSettings) -> LlmClient:
    from dataclasses import replace

    return LlmClient(replace(settings.llm, strategy="off"))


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

    print(f"assunto : {parsed.subject}")
    print(f"remetente: {parsed.sender}")
    print(f"recebido: {parsed.received_at}")
    print(f"vagas   : {len(parsed.jobs)}")
    for note in parsed.notes:
        print(f"aviso   : {note}")
    for index, job in enumerate(parsed.jobs, start=1):
        print(f"\n[{index}] {job.title}")
        print(f"    url        : {job.canonical_url}")
        print(f"    tipo       : {job.job_type} | budget: {job.budget_raw}")
        print(f"    faixa      : {job.budget_min_usd} - {job.budget_max_usd}")
        print(f"    cliente    : {job.client.to_dict()}")
        print(f"    propostas  : {job.proposals_raw} | nivel: {job.experience}")
        print(f"    postada    : {job.posted_at} ({job.posted_source})")
        print(f"    descricao  : {job.description[:300]}")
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
    settings = _load_app(args, require_imap=True)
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
        print(f"erro de fonte: {exc}", file=sys.stderr)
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
    settings = _load_app(args, require_imap=True)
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
        )
        commands = TelegramCommands(client, store, settings)

    print(f"workbot daemon iniciado (db={settings.db_path})")
    run_forever(pipeline, source, settings, commands=commands)
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    profile = _load_profile(args)
    job = parse_manual_text(args.text, url=args.url, title=args.title)
    if job is None:
        print("informe uma URL valida do Upwork", file=sys.stderr)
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
    notifier = ConsoleNotifier(prefix="[dry-run] ") if use_console else build_notifier(settings)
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
    return LlmClient(settings.llm)


def cmd_status(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    store = Store(settings.db_path)
    try:
        last_poll = store.kv_get("last_poll_at")
        print(f"db            : {settings.db_path}")
        print(f"bootstrapped  : {store.kv_get('bootstrapped') or 'nao'}")
        print(f"ultimo poll   : {last_poll or 'nunca'}")
        print(f"ultimo UID    : {store.kv_get('imap_last_uid') or '0'}")
        print(f"falhas LLM    : {store.kv_get('llm_consecutive_failures') or '0'}")
        print(f"stats         : {store.stats()}")
        print(f"feedback      : {store.feedback_summary()}")
        print("\nultimas vagas:")
        for row in store.list_jobs(limit=5):
            print(f"  [{row['status']}] {row['title'][:70]} -> {row['url']}")
    finally:
        store.close()
    return 0


def cmd_fake_run() -> int:
    import shutil
    import uuid
    from dataclasses import replace

    data_dir = PROJECT_ROOT / ".ci-tmp" / uuid.uuid4().hex
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        settings = replace(
            load_config(PROJECT_ROOT / "config.example.toml"),
            data_dir=data_dir,
        )
        profile = load_profile(PROJECT_ROOT / "profile.example.toml")
        parsed = parse_email(DEFAULT_FIXTURE.read_bytes())
        for job in parsed.jobs:
            # The fixture is a frozen e-mail; without this the age gate would
            # hold everything once the file is older than max_job_age_hours.
            job.posted_at = None
            job.posted_source = "fixture"
        print(f"fixture: {len(parsed.jobs)} vaga(s)")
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
        results.append(("banco", "ok", str(settings.db_path)))
    except Exception as exc:  # pragma: no cover - environment specific
        results.append(("banco", "fail", str(exc)))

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
        results.append(("imap", "skip", "sem usuario/senha configurados"))

    if settings.telegram and resolve_secret(settings.telegram.token_env):
        from .notify.telegram import TelegramNotifier

        try:
            client = TelegramNotifier(
                resolve_secret(settings.telegram.token_env) or "",
                settings.telegram.chat_id,
            )
            me = client.get_me()
            results.append(("telegram", "ok", str((me or {}).get("result", {}).get("username"))))
        except Exception as exc:
            results.append(("telegram", "fail", str(exc)))
    else:
        results.append(("telegram", "skip", "sem token configurado"))

    provider = settings.llm.providers[0] if settings.llm.providers else None
    if provider and resolve_secret(provider.api_key_env):
        try:
            models = list_free_models(provider)
            results.append(("llm", "ok", f"{provider.name}: {len(models)} modelo(s) gratis"))
        except Exception as exc:
            results.append(("llm", "fail", str(exc)))
    else:
        results.append(("llm", "skip", "sem chave configurada (modo so-regras)"))

    failed = False
    for name, status, detail in results:
        print(f"{status:4} {name:9} {detail}")
        failed = failed or status == "fail"
    return 1 if failed else 0


def cmd_llm_models(args: argparse.Namespace) -> int:
    settings = _load_app(args)
    if not settings.llm.providers:
        print("nenhum provedor configurado", file=sys.stderr)
        return 2
    provider = settings.llm.providers[0]
    if not resolve_secret(provider.api_key_env):
        print(f"defina {provider.api_key_env} para consultar modelos", file=sys.stderr)
        return 2
    try:
        models = list_free_models(provider)
    except Exception as exc:
        print(f"falha ao listar modelos: {exc}", file=sys.stderr)
        return 1
    print("\n".join(models) if models else "nenhum modelo gratuito encontrado")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover - non-standard stream
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "version":
            print(f"workbot {__version__}")
            return 0
        if args.command == "config-check":
            settings = _load_app(args, require_imap=args.imap)
            profile = _load_profile(args)
            print(f"config ok  : {args.config or 'config.toml'} ({settings.db_path})")
            print(f"perfil ok  : {args.profile} ({len(profile.core_skills)} skills core)")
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
        print(str(exc), file=sys.stderr)
        return 2

    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
