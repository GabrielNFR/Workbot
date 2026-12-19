import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.helpers import FIXTURE_EMAIL, cleanup_data_dir, make_data_dir, make_settings
from workbot.cli import main
from workbot.config import (
    PROJECT_ROOT,
    ConfigError,
    NotifySettings,
    TelegramSettings,
    load_config,
)
from workbot.notify import build_notifier


class CliTests(unittest.TestCase):
    def run_cli(self, args):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(args)
        return code, buffer.getvalue()

    def test_config_check(self) -> None:
        code, output = self.run_cli(
            [
                "--config",
                str(PROJECT_ROOT / "config.example.toml"),
                "--profile",
                str(PROJECT_ROOT / "profile.example.toml"),
                "config-check",
            ]
        )
        self.assertEqual(code, 0, output)
        self.assertIn("config ok", output)

    def test_relative_data_dir_resolves_against_config_directory(self) -> None:
        directory = make_data_dir()
        self.addCleanup(cleanup_data_dir, directory)
        config = directory / "config.toml"
        config.write_text(
            '[app]\ndata_dir = ".workbot"\n[llm]\nstrategy = "off"\n',
            encoding="utf-8",
        )

        settings = load_config(config)

        self.assertEqual(settings.data_dir, directory / ".workbot")

    def test_workbot_profile_env_is_used(self) -> None:
        profile = PROJECT_ROOT / "profile.example.toml"
        with patch.dict(os.environ, {"WORKBOT_PROFILE": str(profile)}, clear=True):
            code, output = self.run_cli(
                [
                    "--config",
                    str(PROJECT_ROOT / "config.example.toml"),
                    "config-check",
                ]
            )

        self.assertEqual(code, 0, output)
        self.assertIn(str(profile), output)

    def config_path(self, config: str) -> Path:
        data_dir = make_data_dir()
        self.addCleanup(cleanup_data_dir, data_dir)
        path = data_dir / "config.toml"
        path.write_text(config, encoding="utf-8")
        return path

    def config_args(self, path: Path, *command: str) -> list[str]:
        return [
            "--config", str(path),
            "--profile", str(PROJECT_ROOT / "profile.example.toml"),
            *command,
        ]

    def config_error(self, config: str, *command: str):
        path = self.config_path(config)
        output = io.StringIO()
        with (
            redirect_stderr(output),
            patch.dict(os.environ, {"WORKBOT_TEST_IMAP_PASSWORD": "fixture-only"}, clear=True),
            patch("workbot.cli.Store") as store,
            patch("workbot.cli.build_imap_source") as imap,
        ):
            code, _ = self.run_cli(self.config_args(path, *(command or ("config-check",))))
            store.assert_not_called()
            imap.assert_not_called()
        return code, output.getvalue()

    def test_config_check_reports_malformed_toml_and_wrong_field_type(self) -> None:
        for config, expected in (
            ("[app]\npoll_seconds = NaN", "line 2, column 16"),
            ('[app]\npoll_seconds = "2m"', "app.poll_seconds"),
            ('[notify]\nmax_per_hour = "six"', "notify.max_per_hour"),
            ('[notify]\nburst_count = 0\n[llm]\nstrategy = "off"', "notify.burst_count"),
            ('[notify]\ndry_run = "false"', "notify.dry_run"),
        ):
            with self.subTest(expected=expected):
                code, error = self.config_error(config)
                self.assertEqual(code, 2, error)
                self.assertIn(expected, error)

    def test_config_check_rejects_min_score_out_of_range(self) -> None:
        code, error = self.config_error('[llm]\nstrategy = "off"\n[notify]\nmin_score = 101')
        self.assertEqual(code, 2, error)
        self.assertIn("min_score", error)

    def test_config_check_delivery_requires_telegram(self) -> None:
        config = (
            '[llm]\nstrategy = "off"\n[notify]\ndry_run = false'
            '\n[imap]\nuser = "reader@example.invalid"'
            '\npassword_env = "WORKBOT_TEST_IMAP_PASSWORD"'
        )
        code, error = self.config_error(config, "config-check", "--delivery")
        self.assertEqual(code, 2, error)
        self.assertIn("[telegram]", error)

        code, error = self.config_error(
            config + '\n[telegram]\nchat_id = 42',
            "config-check",
            "--delivery",
        )
        self.assertEqual(code, 2, error)
        self.assertIn("telegram.token_env", error)

    def test_config_check_delivery_is_noop_in_dry_run(self) -> None:
        data_dir = make_data_dir()
        self.addCleanup(cleanup_data_dir, data_dir)
        config = self.config_path(
            f'[app]\ndata_dir = {json.dumps(data_dir.as_posix())}'
            '\n[llm]\nstrategy = "off"\n[notify]\ndry_run = true'
        )
        error = io.StringIO()
        with redirect_stderr(error):
            code, _ = self.run_cli(self.config_args(config, "config-check", "--delivery"))
        self.assertEqual(code, 0, error.getvalue())

    def test_live_notification_checks_configuration_before_opening_resources(self) -> None:
        config = (
            '[llm]\nstrategy = "off"\n[notify]\ndry_run = false'
            '\n[imap]\nuser = "reader@example.invalid"'
            '\npassword_env = "WORKBOT_TEST_IMAP_PASSWORD"'
        )
        for suffix, expected in (
            ("", "[telegram]"),
            ('\n[telegram]\ntoken_env = "WORKBOT_TEST_ONLY_TOKEN"', "telegram.chat_id"),
            ('\n[telegram]\nchat_id = 42', "telegram.token_env"),
        ):
            for command in (
                ("run",), ("backfill",), ("daemon",),
                ("add", "https://www.upwork.com/jobs/~fixture"),
            ):
                with self.subTest(expected=expected, command=command):
                    code, error = self.config_error(config + suffix, *command)
                    self.assertEqual(code, 2, error)
                    self.assertIn(expected, error)

    def test_commands_without_delivery_accept_missing_telegram(self) -> None:
        for suffix in ("", '\n[telegram]\ntoken_env = "MISSING_TOKEN"'):
            for command in (
                ("config-check",), ("status",), ("stop",), ("feedback",), ("stats",),
                ("replay", str(FIXTURE_EMAIL), "--no-llm"),
            ):
                with self.subTest(command=command, suffix=suffix):
                    data_dir = make_data_dir()
                    self.addCleanup(cleanup_data_dir, data_dir)
                    config = self.config_path(
                        f'[app]\ndata_dir = {json.dumps(data_dir.as_posix())}'
                        '\n[llm]\nstrategy = "off"\n[notify]\ndry_run = false' + suffix
                    )
                    error = io.StringIO()
                    with (
                        redirect_stderr(error),
                        patch.dict(os.environ, {}, clear=True),
                        patch("workbot.notify.TelegramNotifier") as telegram,
                    ):
                        code, output = self.run_cli(self.config_args(config, *command))
                    self.assertEqual(code, 0, error.getvalue())
                    telegram.assert_not_called()
                    if command == ("stop",):
                        self.assertIn("no daemon running", output.lower())

    def test_live_notifier_trims_token_and_rejects_blank_token(self) -> None:
        path = make_data_dir()
        self.addCleanup(cleanup_data_dir, path)
        settings = make_settings(
            path, notify=NotifySettings(dry_run=False),
            telegram=TelegramSettings(token_env="TEST_TELEGRAM_TOKEN", chat_id=42),
        )
        with (
            patch.dict(os.environ, {"TEST_TELEGRAM_TOKEN": "  fixture-token  "}, clear=True),
            patch("workbot.notify.TelegramNotifier") as telegram,
        ):
            build_notifier(settings)
            telegram.assert_called_once_with("fixture-token", 42, language=settings.language)
        with patch.dict(os.environ, {"TEST_TELEGRAM_TOKEN": "  "}, clear=True):
            with self.assertRaises(ConfigError):
                build_notifier(settings)

    def test_inspect_mail_json(self) -> None:
        code, output = self.run_cli(["inspect-mail", str(FIXTURE_EMAIL), "--json"])
        self.assertEqual(code, 0, output)
        data = json.loads(output)
        self.assertEqual(len(data["jobs"]), 2)
        self.assertEqual(data["jobs"][0]["budget_max_usd"], 60.0)

    def test_fake_run_is_offline_and_alerts_once(self) -> None:
        code, output = self.run_cli(["fake-run"])
        self.assertEqual(code, 0, output)
        self.assertIn("fixture: 2 job(s)", output)
        self.assertIn("[alert", output)


if __name__ == "__main__":
    unittest.main()
