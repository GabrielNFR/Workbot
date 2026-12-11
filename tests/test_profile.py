import unittest

from workbot.profile import Profile, Rates


class ProfileSummaryTests(unittest.TestCase):
    def test_summary_reaches_the_prompt(self) -> None:
        profile = Profile(
            rates=Rates(20, 100),
            core_skills=("Java", "Python"),
            strong_skills=("Spring Boot",),
            avoid_skills=("PHP",),
            headline="Back-end dev",
            summary="Estudante buscando a primeira oportunidade. Projetos com Spring Boot.",
        )
        text = profile.prompt_summary()
        self.assertIn("Headline: Back-end dev", text)
        self.assertIn("Resumo do freelancer: Estudante", text)
        self.assertIn("Skills core: Java, Python", text)
        self.assertIn("Piso hourly: US$ 20/h", text)

    def test_empty_summary_is_omitted(self) -> None:
        profile = Profile(core_skills=("Python",))
        self.assertNotIn("Resumo do freelancer", profile.prompt_summary())


if __name__ == "__main__":
    unittest.main()
