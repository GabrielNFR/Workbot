import unittest

from tests.helpers import cleanup_data_dir, make_data_dir, make_job, make_settings
from workbot.config import TelegramSettings
from workbot.sources.manual import TelegramCommands
from workbot.store import Store


class FakeClient:
    def __init__(self, updates: list[dict] | None = None) -> None:
        self.updates = updates or []
        self.acks: list[tuple[str, str]] = []
        self.sent: list[str] = []

    def get_updates(self, offset=None, timeout=25):
        return self.updates

    def answer_callback(self, callback_id: str, text: str) -> None:
        self.acks.append((callback_id, text))

    def send_text(self, text: str) -> None:
        self.sent.append(text)


class TelegramCommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.store = Store(self.data_dir / "workbot.db")
        self.job = make_job()
        self.store.save_job(self.job)
        self.settings = make_settings(
            self.data_dir, telegram=TelegramSettings(chat_id=42)
        )

    def tearDown(self) -> None:
        self.store.close()
        cleanup_data_dir(self.data_dir)

    def _update(self, data: str, chat_id: int = 42, update_id: int = 7) -> dict:
        return {
            "update_id": update_id,
            "callback_query": {
                "id": "cb-1",
                "data": data,
                "message": {"chat": {"id": chat_id}},
            },
        }

    def _commands(self, update: dict) -> tuple[TelegramCommands, FakeClient]:
        client = FakeClient([update])
        commands = TelegramCommands(client, self.store, self.settings)
        commands.poll()
        return commands, client

    def test_valid_vote_is_stored_and_acknowledged(self) -> None:
        data = f"fb:up:{self.job.canonical_url}"
        commands, client = self._commands(self._update(data))

        self.assertEqual(self.store.feedback_summary(), {"up": 1})
        self.assertEqual(client.acks, [("cb-1", "noted")])
        self.assertEqual(self.store.kv_get(commands.offset_key), "8")

    def test_rowid_callback_is_stored(self) -> None:
        self.assertIsNotNone(self.job.rowid)
        data = f"fb:down:{self.job.rowid}"
        self._commands(self._update(data))

        self.assertEqual(self.store.feedback_summary(), {"down": 1})

    def test_unauthorized_chat_is_ignored(self) -> None:
        data = f"fb:up:{self.job.canonical_url}"
        self._commands(self._update(data, chat_id=99))

        self.assertEqual(self.store.feedback_summary(), {})
        self.assertEqual(self.store.kv_get("telegram_offset"), "8")

    def test_unknown_job_is_ignored(self) -> None:
        data = "fb:down:https://www.upwork.com/jobs/~deadbeefdeadbeef"
        self._commands(self._update(data))

        self.assertEqual(self.store.feedback_summary(), {})

    def test_malformed_data_is_ignored(self) -> None:
        self._commands(self._update("fb:sideways:not-a-job"))
        self._commands(self._update("fb:up:"))

        self.assertEqual(self.store.feedback_summary(), {})


if __name__ == "__main__":
    unittest.main()
