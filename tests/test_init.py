import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.helpers import cleanup_data_dir, make_data_dir
from workbot.cli import main
from workbot.config import load_config
from workbot.i18n import set_language
from workbot.init_wizard import InitError, InitValues, run_init, write_init_files
from workbot.profile import ProfileError, load_profile


class InitWizardTests(unittest.TestCase):
    def setUp(self) -> None:
        set_language("en")
        self.dir = make_data_dir()
        self.config = self.dir / "config.toml"
        self.profile = self.dir / "profile.toml"

    def tearDown(self) -> None:
        set_language("en")
        cleanup_data_dir(self.dir)

    def _inputs(
        self,
        *,
        language: str = "",
        chat: str = "",
        dry: str = "y",
        headline: str = "Dev, \"ação\"",
        summary: str = "Resumo com acento e, vírgula",
        core: list[str] | None = None,
        strong: list[str] | None = None,
        avoid: list[str] | None = None,
        dealbreakers: list[str] | None = None,
    ) -> list[str]:
        core = core if core is not None else ["Python", "C, embedded", "Ação"]
        strong = strong if strong is not None else ["React"]
        avoid = avoid if avoid is not None else ["PHP"]
        dealbreakers = dealbreakers if dealbreakers is not None else ['unpaid test, "quoted"']
        return [
            language,
            "dev@example.com",
            "WorkBot",
            chat,
            dry,
            headline,
            summary,
            "",
            "",
            *core,
            "",
            *strong,
            "",
            *avoid,
            "",
            *dealbreakers,
            "",
        ]

    def _run(self, inputs: list[str], *args: str) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with patch("builtins.input", side_effect=inputs), redirect_stdout(out), redirect_stderr(err):
            code = main(["init", "--config", str(self.config), "--profile", str(self.profile), *args])
        return code, out.getvalue(), err.getvalue()

    def test_fresh_run_creates_valid_files(self) -> None:
        set_language("en")
        code, out, err = self._run(self._inputs(chat="12345"))

        self.assertEqual(code, 0, err)
        settings = load_config(self.config)
        profile = load_profile(self.profile)
        self.assertEqual(settings.language, "en")
        self.assertEqual(settings.imap.user, "dev@example.com")
        self.assertEqual(settings.imap.mailbox, "WorkBot")
        self.assertEqual(settings.telegram.chat_id, 12345)
        self.assertTrue(settings.notify.dry_run)
        self.assertEqual(profile.rates.hourly_min_usd, 20.0)
        self.assertEqual(profile.headline, 'Dev, "ação"')
        self.assertEqual(profile.summary, "Resumo com acento e, vírgula")
        self.assertIn("C, embedded", profile.core_skills)
        self.assertIn("Ação", profile.core_skills)
        self.assertIn('unpaid test, "quoted"', profile.dealbreakers)
        self.assertIn("WORKBOT_IMAP_PASSWORD", out)
        self.assertIn("OPENROUTER_API_KEY", out)
        self.assertIn("config-check", out)
        self.assertNotIn("sk-", out)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    [
                        "config-check",
                        "--config",
                        str(self.config),
                        "--profile",
                        str(self.profile),
                    ]
                ),
                0,
            )

    def test_empty_chat_leaves_telegram_commented(self) -> None:
        code, _, err = self._run(self._inputs(chat=""))

        self.assertEqual(code, 0, err)
        text = self.config.read_text(encoding="utf-8")
        self.assertIn("# [telegram]", text)
        self.assertNotIn("\n[telegram]\n", text)
        self.assertIsNone(load_config(self.config).telegram)

    def test_existing_files_are_untouched_without_force(self) -> None:
        self.config.write_text("# old config\n", encoding="utf-8")
        self.profile.write_text("# old profile\n", encoding="utf-8")
        out = io.StringIO()
        err = io.StringIO()
        with patch("builtins.input", side_effect=AssertionError("should not prompt")), redirect_stdout(out), redirect_stderr(err):
            code = main(["init", "--config", str(self.config), "--profile", str(self.profile)])

        self.assertEqual(code, 2)
        self.assertEqual(self.config.read_text(encoding="utf-8"), "# old config\n")
        self.assertEqual(self.profile.read_text(encoding="utf-8"), "# old profile\n")
        self.assertIn("--force", err.getvalue())

    def test_force_overwrites_existing_files(self) -> None:
        self.config.write_text("# old config\n", encoding="utf-8")
        self.profile.write_text("# old profile\n", encoding="utf-8")

        code, _, err = self._run(self._inputs(), "--force")

        self.assertEqual(code, 0, err)
        self.assertIn("dev@example.com", self.config.read_text(encoding="utf-8"))
        self.assertNotIn("# old config", self.config.read_text(encoding="utf-8"))

    def test_invalid_answers_are_reprompted(self) -> None:
        inputs = [
            "xx", "",
            "", "dev@example.com",
            "",
            "abc", "",
            "maybe", "y",
            "", "",
            "bad", "",
            "",
            "", "Python", "",
            "",
            "",
            "",
        ]
        with patch("builtins.input", side_effect=inputs), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = run_init(self.config, self.profile)

        self.assertEqual(code, 0)
        settings = load_config(self.config)
        profile = load_profile(self.profile)
        self.assertEqual(settings.imap.user, "dev@example.com")
        self.assertEqual(settings.imap.mailbox, "INBOX")
        self.assertIsNone(settings.telegram)
        self.assertEqual(profile.core_skills, ("Python",))
        self.assertEqual(profile.rates.hourly_min_usd, 20.0)

    def test_eof_cancels_without_writing(self) -> None:
        with patch("builtins.input", side_effect=EOFError), redirect_stderr(io.StringIO()):
            code = run_init(self.config, self.profile)

        self.assertEqual(code, 2)
        self.assertFalse(self.config.exists())
        self.assertFalse(self.profile.exists())

    def test_validation_failure_preserves_existing_files_and_cleans_temp(self) -> None:
        self.config.write_text("# old config\n", encoding="utf-8")
        self.profile.write_text("# old profile\n", encoding="utf-8")
        values = InitValues(imap_user="dev@example.com", core=["Python"])
        with patch("workbot.init_wizard.load_profile", side_effect=ProfileError("invalid")):
            with self.assertRaises(InitError):
                write_init_files(self.config, self.profile, values, force=True)

        self.assertEqual(self.config.read_text(encoding="utf-8"), "# old config\n")
        self.assertEqual(self.profile.read_text(encoding="utf-8"), "# old profile\n")
        self.assertEqual(
            {path.name for path in self.dir.iterdir()},
            {"config.toml", "profile.toml"},
        )

    def test_language_selection_is_written_and_prompts_localized(self) -> None:
        code, out, err = self._run(self._inputs(language="pt-BR"))

        self.assertEqual(code, 0, err)
        self.assertEqual(load_config(self.config).language, "pt-BR")
        self.assertIn("Criados", out)
        self.assertNotIn("Created", out)


if __name__ == "__main__":
    unittest.main()
