"""IMAP source for Upwork job alert e-mails.

The mailbox is the only thing this source touches. It is stateful: e-mails are
never lost while the daemon is offline, so a machine that spends the night off
still catches up on the next start.
"""

from __future__ import annotations

import email
import imaplib
import logging
from datetime import timedelta

from ..config import ImapSettings, resolve_secret
from ..models import Job, utcnow
from ..parse.upwork_email import PARSE_VERSION, parse_email
from ..store import Store
from . import SourceError

LOGGER = logging.getLogger(__name__)
LAST_UID_KEY = "imap_last_uid"


class ImapAlertSource:
    def __init__(self, settings: ImapSettings, store: Store) -> None:
        self.settings = settings
        self.store = store

    def fetch(self) -> list[Job]:
        password = resolve_secret(self.settings.password_env)
        if not password:
            raise SourceError(
                f"variavel {self.settings.password_env} ausente (senha de app do e-mail)"
            )

        last_uid = int(self.store.kv_get(LAST_UID_KEY) or 0)
        jobs: list[Job] = []
        highest_uid = last_uid

        try:
            with imaplib.IMAP4_SSL(self.settings.host, self.settings.port) as connection:
                connection.login(self.settings.user, password)
                status, _ = connection.select(self.settings.mailbox, readonly=True)
                if status != "OK":
                    raise SourceError(f"nao consegui abrir a pasta {self.settings.mailbox}")

                uids = self._search(connection, last_uid)
                LOGGER.info("IMAP: %d e-mail(s) novo(s)", len(uids))

                for raw_uid in uids:
                    uid = raw_uid.decode("ascii", errors="ignore")
                    if not uid.isdigit() or int(uid) <= last_uid:
                        continue
                    job_batch = self._fetch_one(connection, uid)
                    jobs.extend(job_batch)
                    highest_uid = max(highest_uid, int(uid))
        except imaplib.IMAP4.error as exc:
            raise SourceError(f"falha IMAP: {exc}") from exc
        except OSError as exc:
            raise SourceError(f"falha de rede no IMAP: {exc}") from exc

        if highest_uid > last_uid:
            self.store.kv_set(LAST_UID_KEY, str(highest_uid))
        return jobs

    def _search(self, connection: imaplib.IMAP4_SSL, last_uid: int) -> list[bytes]:
        if last_uid > 0:
            criteria = f"UID {last_uid + 1}:*"
            status, data = connection.uid("SEARCH", None, criteria)
        else:
            since = (utcnow() - timedelta(days=self.settings.initial_lookback_days)).strftime(
                "%d-%b-%Y"
            )
            status, data = connection.uid("SEARCH", None, f'(SINCE "{since}")')

        if status != "OK":
            raise SourceError("busca IMAP falhou")
        return list(data[0].split()) if data and data[0] else []

    def _fetch_one(self, connection: imaplib.IMAP4_SSL, uid: str) -> list[Job]:
        status, fetched = connection.uid("FETCH", uid, "(RFC822)")
        if status != "OK" or not fetched:
            LOGGER.warning("IMAP: fetch vazio para uid %s", uid)
            return []

        raw = next(
            (part[1] for part in fetched if isinstance(part, tuple) and len(part) > 1),
            None,
        )
        if not isinstance(raw, bytes):
            return []

        message = email.message_from_bytes(raw)
        if not self._matches(message):
            return []

        message_id = (message.get("Message-ID") or f"uid:{uid}").strip()
        received_at = message.get("Date")
        if not self.store.save_email(message_id, uid, received_at, raw, PARSE_VERSION):
            LOGGER.debug("IMAP: e-mail %s ja processado", message_id)
            return []

        parsed = parse_email(raw, now=utcnow())
        self.store.set_email_job_count(message_id, len(parsed.jobs))
        if parsed.notes:
            LOGGER.warning("IMAP: %s", "; ".join(parsed.notes))
        LOGGER.info(
            "IMAP: '%s' de %s -> %d vaga(s)",
            parsed.subject[:60],
            parsed.sender,
            len(parsed.jobs),
        )
        return parsed.jobs

    def _matches(self, message: email.message.Message) -> bool:
        sender = (message.get("From") or "").lower()
        subject = (message.get("Subject") or "").lower()
        if self.settings.sender_contains and self.settings.sender_contains.lower() not in sender:
            return False
        if self.settings.subject_contains and self.settings.subject_contains.lower() not in subject:
            return False
        return True
