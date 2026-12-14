import unittest

from tests.helpers import make_job
from workbot.models import Score
from workbot.notify.base import Alert
from workbot.notify.telegram import TelegramNotifier


class Capture:
    def __init__(self) -> None:
        self.calls = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return {"ok": True}


class TelegramNotifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capture = Capture()
        self.notifier = TelegramNotifier("TOKEN", 42, request=self.capture)
        self.job = make_job()
        self.alert = Alert(
            job=self.job,
            score=Score(score=88, verdict="apply", fits=["FastAPI"], risks=["prazo curto"]),
            signals=["skills: Python"],
        )

    def test_alert_payload(self) -> None:
        self.notifier.send_alert(self.alert)
        url, kwargs = self.capture.calls[0]
        self.assertIn("sendMessage", url)
        payload = kwargs["payload"]
        self.assertEqual(payload["chat_id"], 42)
        self.assertIn("88", payload["text"])
        self.assertIn(self.job.title, payload["text"])
        buttons = payload["reply_markup"]["inline_keyboard"]
        self.assertEqual(buttons[0][0]["url"], self.job.canonical_url)
        self.assertTrue(buttons[1][0]["callback_data"].startswith("fb:up:"))
        self.assertTrue(buttons[1][1]["callback_data"].startswith("fb:down:"))

    def test_callbacks_use_rowid_for_long_urls(self) -> None:
        job = make_job(
            url="https://www.upwork.com/jobs/~022132427995870584117"
            "?utm_source=mailgun&utm_medium=email&n=null"
        )
        job.rowid = 7
        alert = Alert(job=job, score=None)
        self.notifier.send_alert(alert)

        buttons = self.capture.calls[0][1]["payload"]["reply_markup"]["inline_keyboard"]
        self.assertEqual(buttons[1][0]["callback_data"], "fb:up:7")
        self.assertEqual(buttons[1][1]["callback_data"], "fb:down:7")
        self.assertLessEqual(len(buttons[1][0]["callback_data"].encode()), 64)

    def test_digest_payload(self) -> None:
        self.notifier.send_digest([self.alert])
        payload = self.capture.calls[0][1]["payload"]
        self.assertIn("1", payload["text"])
        buttons = payload["reply_markup"]["inline_keyboard"]
        self.assertEqual(
            buttons[0][0]["callback_data"], f"fb:up:{self.job.canonical_url}"
        )
        self.assertEqual(
            buttons[0][1]["callback_data"], f"fb:down:{self.job.canonical_url}"
        )

    def test_html_is_escaped(self) -> None:
        job = make_job(title="Dev <script>alert(1)</script>")
        self.notifier.send_alert(Alert(job=job, score=None))
        payload = self.capture.calls[0][1]["payload"]
        self.assertNotIn("<script>", payload["text"])


if __name__ == "__main__":
    unittest.main()
