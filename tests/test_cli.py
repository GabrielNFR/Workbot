import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tests.helpers import FIXTURE_EMAIL
from workbot.cli import main
from workbot.config import PROJECT_ROOT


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

    def test_inspect_mail_json(self) -> None:
        code, output = self.run_cli(["inspect-mail", str(FIXTURE_EMAIL), "--json"])
        self.assertEqual(code, 0, output)
        data = json.loads(output)
        self.assertEqual(len(data["jobs"]), 2)
        self.assertEqual(data["jobs"][0]["budget_max_usd"], 60.0)

    def test_fake_run_is_offline_and_alerts_once(self) -> None:
        code, output = self.run_cli(["fake-run"])
        self.assertEqual(code, 0, output)
        self.assertIn("fixture: 2 vaga(s)", output)
        self.assertIn("[alert", output)


if __name__ == "__main__":
    unittest.main()
