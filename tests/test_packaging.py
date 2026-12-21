import tomllib
import unittest

from tests.helpers import PROJECT_ROOT


class PackagingTests(unittest.TestCase):
    def setUp(self) -> None:
        with (PROJECT_ROOT / "pyproject.toml").open("rb") as handle:
            self.data = tomllib.load(handle)

    def test_project_metadata(self) -> None:
        project = self.data["project"]
        self.assertEqual(project["name"], "workbot")
        self.assertEqual(project["requires-python"], ">=3.11")
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["scripts"]["workbot"], "workbot.cli:entrypoint")

    def test_dynamic_version_and_template_data(self) -> None:
        tool = self.data["tool"]["setuptools"]
        self.assertEqual(
            tool["dynamic"]["version"]["attr"],
            "workbot.__version__",
        )
        self.assertIn("templates/*.tmpl", tool["package-data"]["workbot"])
        self.assertIn("templates/*.eml", tool["package-data"]["workbot"])
        self.assertEqual(tool["packages"]["find"]["include"], ["workbot*"])

    def test_demo_fixture_matches_test_fixture(self) -> None:
        demo = PROJECT_ROOT / "workbot" / "templates" / "sample_alert.eml"
        test_fixture = (
            PROJECT_ROOT / "tests" / "fixtures" / "emails" / "sample_alert.eml"
        )

        self.assertEqual(demo.read_bytes(), test_fixture.read_bytes())


if __name__ == "__main__":
    unittest.main()
