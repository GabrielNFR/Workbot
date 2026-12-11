import unittest

from workbot import i18n
from workbot.locales import en, pt_br


class CatalogTests(unittest.TestCase):
    def test_both_locales_have_the_same_keys(self) -> None:
        self.assertEqual(set(en.MESSAGES), set(pt_br.MESSAGES))

    def test_no_empty_message(self) -> None:
        for table in (en.MESSAGES, pt_br.MESSAGES):
            for key, value in table.items():
                self.assertTrue(value.strip(), key)

    def test_normalize_language(self) -> None:
        self.assertEqual(i18n.normalize_language("pt"), "pt-BR")
        self.assertEqual(i18n.normalize_language("pt_BR"), "pt-BR")
        self.assertEqual(i18n.normalize_language("PT-br"), "pt-BR")
        self.assertEqual(i18n.normalize_language("en-US"), "en")
        self.assertIsNone(i18n.normalize_language("fr"))


class TranslateTests(unittest.TestCase):
    def tearDown(self) -> None:
        i18n.set_language("en")

    def test_english_and_portuguese(self) -> None:
        self.assertEqual(i18n.t("notify.open_job", language="en"), "Open job")
        self.assertEqual(i18n.t("notify.open_job", language="pt-BR"), "Abrir vaga")

    def test_formatting(self) -> None:
        text = i18n.t("rules.proposals_cap", language="en", count=20, cap=15)
        self.assertIn("20", text)
        self.assertIn("15", text)
        text = i18n.t("rules.proposals_cap", language="pt-BR", count=20, cap=15)
        self.assertIn("propostas", text)

    def test_missing_key_falls_back_to_english(self) -> None:
        self.assertEqual(i18n.t("does.not.exist", language="pt-BR"), "does.not.exist")

    def test_language_name(self) -> None:
        self.assertEqual(i18n.language_name("pt-BR"), "Brazilian Portuguese")
        self.assertEqual(i18n.language_name("en"), "English")


if __name__ == "__main__":
    unittest.main()
