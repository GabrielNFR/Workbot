import subprocess
import sys
import unittest

from tests.helpers import PROJECT_ROOT

SCRIPT = PROJECT_ROOT / "scripts" / "bootstrap_config.py"
CONFIG = PROJECT_ROOT / "config.example.toml"


class BootstrapConfigTests(unittest.TestCase):
    def test_lines_output_has_names_and_required_flags(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(CONFIG), "--lines"],
            capture_output=True,
            text=True,
            check=True,
        )

        lines = result.stdout.splitlines()
        self.assertTrue(lines)
        self.assertTrue(lines[0].startswith("WORKBOT_IMAP_PASSWORD\ttrue\t"))
        self.assertTrue(
            any(line.startswith("OPENROUTER_API_KEY\tfalse\t") for line in lines)
        )

    def test_json_output_remains_the_default(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(CONFIG)],
            capture_output=True,
            text=True,
            check=True,
        )

        self.assertTrue(result.stdout.lstrip().startswith("["))


if __name__ == "__main__":
    unittest.main()
