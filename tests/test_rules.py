import unittest

from tests.helpers import make_job, make_profile
from workbot.analyze.rules import (
    Gatekeeper,
    hard_requirement_items,
    is_truncated,
    normalize,
    suspected_truncation,
)
from workbot.config import GatesSettings
from workbot.models import Client


class RuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = Gatekeeper(make_profile(), GatesSettings())

    def test_good_hourly_job_passes(self) -> None:
        verdict = self.gate.evaluate(make_job())
        self.assertEqual(verdict.verdict, "pass", verdict.reasons)

    def test_hourly_below_floor_rejects(self) -> None:
        job = make_job(budget_min_usd=10.0, budget_max_usd=18.0)
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "reject")
        self.assertTrue(any("below floor" in reason for reason in verdict.reasons))

    def test_hourly_upper_bound_above_floor_passes(self) -> None:
        job = make_job(budget_min_usd=10.0, budget_max_usd=25.0)
        self.assertEqual(self.gate.evaluate(job).verdict, "pass")

    def test_fixed_below_floor_rejects(self) -> None:
        job = make_job(
            job_type="fixed", budget_min_usd=80.0, budget_max_usd=80.0, budget_raw="$80"
        )
        verdict = self.gate.evaluate(job)
        self.assertIn("fixed US$ 80 below floor", " ".join(verdict.reasons))

    def test_fixed_at_floor_passes(self) -> None:
        job = make_job(
            job_type="fixed", budget_min_usd=100.0, budget_max_usd=100.0, budget_raw="$100"
        )
        self.assertEqual(self.gate.evaluate(job).verdict, "pass")

    def test_unverified_client_rejects(self) -> None:
        job = make_job(client=Client(payment_verified=False))
        self.assertIn("verified payment", " ".join(self.gate.evaluate(job).reasons))

    def test_unknown_payment_is_a_signal_only(self) -> None:
        job = make_job(client=Client(payment_verified=None))
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "pass")
        self.assertTrue(any("unknown" in signal for signal in verdict.signals))

    def test_too_many_proposals_rejects(self) -> None:
        job = make_job(proposals_raw="20 to 30")
        self.assertIn("proposals", " ".join(self.gate.evaluate(job).reasons))

    def test_no_core_skill_rejects(self) -> None:
        job = make_job(
            title="WordPress site migration",
            description="PHP and WordPress experience required.",
        )
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "reject")
        self.assertTrue(any("core skill" in reason for reason in verdict.reasons))

    def test_dealbreaker_rejects(self) -> None:
        job = make_job(description="Small Python task, but there is an unpaid test first.")
        self.assertIn("dealbreaker", " ".join(self.gate.evaluate(job).reasons))

    def test_dealbreaker_ignores_accents(self) -> None:
        job = make_job(description="Projeto Python com teste grátis antes do contrato.")
        self.assertIn("dealbreaker", " ".join(self.gate.evaluate(job).reasons))

    def test_unknown_budget_passes_with_signal(self) -> None:
        job = make_job(budget_min_usd=None, budget_max_usd=None, budget_raw=None)
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "pass")
        self.assertTrue(any("budget unknown" in signal for signal in verdict.signals))

    def test_unknown_budget_can_reject(self) -> None:
        gate = Gatekeeper(make_profile(), GatesSettings(unknown_budget="reject"))
        job = make_job(budget_min_usd=None, budget_max_usd=None, budget_raw=None)
        self.assertEqual(gate.evaluate(job).verdict, "reject")

    def test_skill_matching_handles_dots(self) -> None:
        self.assertTrue(normalize("Node.js") == normalize("node js"))

    def test_portuguese_reasons(self) -> None:
        gate = Gatekeeper(make_profile(), GatesSettings(), language="pt-BR")
        job = make_job(budget_min_usd=None, budget_max_usd=None, budget_raw=None)
        verdict = gate.evaluate(job)
        self.assertTrue(any("budget desconhecido" in signal for signal in verdict.signals))

    def test_hard_requirements_match_with_core_and_strong(self) -> None:
        verdict = self.gate.evaluate(
            make_job(description="Must have: Kubernetes, React, Go")
        )
        self.assertNotIn("hard_requirements", verdict.codes)
        self.assertEqual(verdict.verdict, "pass")

        verdict = self.gate.evaluate(
            make_job(description="Must have: Kubernetes, Postgres")
        )
        self.assertNotIn("hard_requirements", verdict.codes)

    def test_hard_requirements_no_match_rejects(self) -> None:
        verdict = self.gate.evaluate(
            make_job(description="We use Python.\nMust have: Kubernetes, Go")
        )
        self.assertEqual(verdict.verdict, "reject")
        self.assertIn("hard_requirements", verdict.codes)
        self.assertTrue(
            any("hard requirements not met" in reason for reason in verdict.reasons)
        )
        self.assertNotIn("no_core", verdict.codes)

    def test_hard_requirements_avoid_does_not_count(self) -> None:
        verdict = self.gate.evaluate(make_job(description="Must have: PHP"))
        self.assertEqual(verdict.verdict, "reject")
        self.assertIn("hard_requirements", verdict.codes)

    def test_generic_hard_requirements_are_ignored(self) -> None:
        verdict = self.gate.evaluate(
            make_job(description="Must have: API and web development")
        )
        self.assertNotIn("hard_requirements", verdict.codes)
        self.assertEqual(verdict.verdict, "pass")

    def test_hard_requirement_section_labels(self) -> None:
        for label in (
            "Must-have",
            "Minimum Requirements",
            "Pre-requisites",
            "Prerequisites",
            "Required skills",
        ):
            with self.subTest(label=label):
                verdict = self.gate.evaluate(
                    make_job(description=f"{label}: Kubernetes")
                )
                self.assertIn("hard_requirements", verdict.codes)

    def test_nice_to_have_is_not_a_hard_section(self) -> None:
        job = make_job(
            title="Senior Developer",
            description=(
                "Must have: Kubernetes\n"
                "Nice to have: Python"
            ),
        )
        verdict = self.gate.evaluate(job)
        self.assertIn("hard_requirements", verdict.codes)
        self.assertEqual(
            hard_requirement_items(job.description),
            ["Kubernetes"],
        )

    def test_hard_requirement_parser_handles_bullets_and_generics(self) -> None:
        description = (
            "Requirements:\n"
            "- Kubernetes\n"
            "- React\n"
            "Nice to have:\n"
            "- Python\n"
        )
        self.assertEqual(
            hard_requirement_items(description),
            ["Kubernetes", "React"],
        )
        self.assertEqual(
            hard_requirement_items("Must have: API, web development"),
            [],
        )

    def test_truncated_hard_requirement_does_not_preempt_review(self) -> None:
        job = make_job(
            title="Senior Developer",
            description="We need help. Must have: Kubernetes … more",
        )
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.codes, ["no_core"])
        self.assertNotIn("hard_requirements", verdict.codes)
        self.assertTrue(is_truncated(job.description))
        self.assertTrue(suspected_truncation(job, verdict))

    def test_truncated_hard_requirement_with_core_is_not_rejected(self) -> None:
        job = make_job(
            description="Python role. Must have: Kubernetes … more",
        )
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "pass")
        self.assertNotIn("hard_requirements", verdict.codes)

    def test_nontruncated_hard_requirement_with_core_is_rejected(self) -> None:
        job = make_job(description="Python role.\nMust have: Kubernetes")
        verdict = self.gate.evaluate(job)
        self.assertEqual(verdict.verdict, "reject")
        self.assertIn("hard_requirements", verdict.codes)

    def test_hard_requirement_reason_in_portuguese(self) -> None:
        gate = Gatekeeper(make_profile(), GatesSettings(), language="pt-BR")
        verdict = gate.evaluate(make_job(description="Must have: Kubernetes"))
        self.assertTrue(
            any("requisitos obrigatórios" in reason for reason in verdict.reasons)
        )


if __name__ == "__main__":
    unittest.main()
