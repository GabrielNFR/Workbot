import unittest

from tests.helpers import make_job, make_profile
from workbot.analyze.prompt import build_messages


class PromptTests(unittest.TestCase):
    def test_hard_requirements_are_an_or_gate(self) -> None:
        system = build_messages(make_profile(), [make_job()])[0]["content"]

        self.assertIn("Must have", system)
        self.assertIn("Minimum Requirements", system)
        self.assertIn("Pre-requisites", system)
        self.assertIn("at least one", system)
        self.assertIn("set score to 30 or less", system)
        self.assertIn('verdict "skip"', system)
        self.assertIn("hard_requirements_met", system)


    def test_experience_uses_summary_not_fixed_seniority(self) -> None:
        system = build_messages(make_profile(), [make_job()])[0]["content"]

        self.assertNotIn("5+ years", system)
        self.assertIn("no fixed", system)
        self.assertIn("seniority bar", system)
        self.assertIn("summary as the only reference", system)


if __name__ == "__main__":
    unittest.main()
