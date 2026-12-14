"""Offline IMAP cursor regressions using a fake selected mailbox."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from tests.helpers import cleanup_data_dir, make_data_dir
from workbot.config import ImapSettings
from workbot.sources import SourceError
from workbot.sources.imap_alert import ImapAlertSource
from workbot.store import Store


class ImapCursorTests(unittest.TestCase):
    def setUp(self) -> None:
        path = make_data_dir()
        self.addCleanup(cleanup_data_dir, path)
        self.store = Store(path / "test.sqlite3")
        self.addCleanup(self.store.close)
        self.source = ImapAlertSource(
            ImapSettings(user="fixture@example.test", sender_contains="example.test"),
            self.store,
        )

    def connection(self, validity: bytes | None) -> MagicMock:
        connection = MagicMock()
        connection.select.return_value = ("OK", [b"1"])
        connection.response.return_value = ("UIDVALIDITY", [validity])
        connection.uid.return_value = ("OK", [b""])
        connection.__enter__.return_value = connection
        return connection

    def fetch(self, connection: MagicMock) -> None:
        with (
            patch("workbot.sources.imap_alert.resolve_secret", return_value="fixture"),
            patch("workbot.sources.imap_alert.imaplib.IMAP4_SSL", return_value=connection),
        ):
            self.source.fetch()

    def set_cursor(self) -> None:
        self.store.kv_set("imap_last_uid", "800")
        self.store.kv_set("imap_uidvalidity", "100")

    def test_existing_cursor_without_epoch_rewinds_once(self) -> None:
        self.store.kv_set("imap_last_uid", "800")
        connection = self.connection(b"100")
        with self.assertLogs("workbot.sources.imap_alert", level="WARNING"):
            self.fetch(connection)
        self.assertEqual(self.store.kv_get("imap_uidvalidity"), "100")
        self.assertEqual(self.store.kv_get("imap_last_uid"), "0")
        self.assertTrue(connection.uid.call_args_list[0].args[2].startswith("(SINCE "))
        with self.assertNoLogs("workbot.sources.imap_alert", level="WARNING"):
            self.fetch(connection)
        self.assertEqual(self.store.kv_get("imap_last_uid"), "0")

    def test_same_or_missing_epoch_keeps_cursor(self) -> None:
        self.set_cursor()
        for validity in (b"100", None, b"invalid", b"0"):
            with self.subTest(validity=validity):
                connection = self.connection(validity)
                self.fetch(connection)
                connection.uid.assert_called_once_with("SEARCH", None, "UID 801:*")
                self.assertEqual(self.store.kv_get("imap_uidvalidity"), "100")
                self.assertEqual(self.store.kv_get("imap_last_uid"), "800")

    def test_epoch_change_rewinds_and_replayed_message_is_not_parsed_twice(self) -> None:
        original = self.connection(b"100")
        recreated = self.connection(b"200")
        original_mail = (
            b"From: notifications@example.test\r\n"
            b"Message-ID: <test-alert@example.test>\r\n\r\nAlert"
        )
        original.uid.side_effect = [("OK", [b"800"]), ("OK", [(b"800", original_mail)])]
        recreated.uid.side_effect = [("OK", [b"2"]), ("OK", [(b"2", original_mail)])]
        with patch("workbot.sources.imap_alert.parse_email") as parse:
            parse.return_value.jobs = []
            parse.return_value.subject = "Alert"
            parse.return_value.notes = []
            self.fetch(original)
            with self.assertLogs("workbot.sources.imap_alert", level="WARNING"):
                self.fetch(recreated)
            parse.assert_called_once()
        self.assertTrue(recreated.uid.call_args_list[0].args[2].startswith("(SINCE "))
        self.assertEqual(self.store.kv_get("imap_uidvalidity"), "200")
        self.assertEqual(self.store.kv_get("imap_last_uid"), "2")

    def test_reused_uid_without_message_id_does_not_hide_new_mail(self) -> None:
        original = self.connection(b"100")
        recreated = self.connection(b"200")
        header = b"From: notifications@example.test\r\n\r\n"
        original.uid.side_effect = [("OK", [b"1"]), ("OK", [(b"1", header + b"Old")])]
        recreated.uid.side_effect = [
            ("OK", [b"1 2"]),
            ("OK", [(b"1", header + b"New")]),
            ("OK", [(b"2", header + b"Old")]),
        ]
        with patch("workbot.sources.imap_alert.parse_email") as parse:
            parse.return_value.jobs = []
            parse.return_value.subject = "Alert"
            parse.return_value.notes = []
            self.fetch(original)
            with self.assertLogs("workbot.sources.imap_alert", level="WARNING"):
                self.fetch(recreated)
        self.assertEqual([call.args[0] for call in parse.call_args_list], [
            header + b"Old", header + b"New",
        ])

    def test_empty_lookback_persists_zero_not_the_old_uid(self) -> None:
        self.set_cursor()
        self.fetch(self.connection(b"200"))
        self.assertEqual(self.store.kv_get("imap_last_uid"), "0")
        self.assertEqual(self.store.kv_get("imap_uidvalidity"), "200")

    def test_failed_search_does_not_replace_the_cursor_or_epoch(self) -> None:
        self.set_cursor()
        connection = self.connection(b"200")
        connection.uid.return_value = ("NO", [b"search failed"])
        with self.assertRaises(SourceError):
            self.fetch(connection)
        self.assertEqual(self.store.kv_get("imap_last_uid"), "800")
        self.assertEqual(self.store.kv_get("imap_uidvalidity"), "100")
