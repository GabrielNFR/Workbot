"""IMAP source for Upwork job alert e-mails.

The mailbox is the only thing this source touches. It is stateful: e-mails are
never lost while the daemon is offline, so a machine that spends the night off
still catches up on the next start.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import logging
from datetime import timedelta

from ..config import ImapSettings, resolve_secret
from ..i18n import t
from ..models import Job, utcnow
from ..parse.upwork_email import PARSE_VERSION, parse_email
from ..store import Store
from . import SourceError

LOGGER = logging.getLogger(__name__)
LAST_UID_KEY = "imap_last_uid"
UIDVALIDITY_KEY = "imap_uidvalidity"


class ImapAlertSource:
    def __init__(self, settings: ImapSettings, store: Store) -> None:
        self.settings = settings
        self.store = store

    def fetch(self) -> list[Job]:
        password = resolve_secret(self.settings.password_env)
        if not password:
            raise SourceError(
                f"variable {self.settings.password_env} is missing (e-mail app password)"
            )

        last_uid = int(self.store.kv_get(LAST_UID_KEY) or 0)
        previous_epoch = self.store.kv_get(UIDVALIDITY_KEY) or None
        jobs: list[Job] = []

        try:
            with imaplib.IMAP4_SSL(self.settings.host, self.settings.port) as connection:
                connection.login(self.settings.user, password)
                status, _ = connection.select(self.settings.mailbox, readonly=True)
                if status != "OK":
                    raise SourceError(f"could not open folder {self.settings.mailbox}")

                _, response = connection.response("UIDVALIDITY")
                raw_epoch = response[0] if response else None
                epoch = (
                    str(int(raw_epoch))
                    if raw_epoch and raw_epoch.isdigit() and int(raw_epoch) > 0
                    else None
                )
                epoch_changed = bool(epoch and previous_epoch and epoch != previous_epoch)
                # A cursor written by an older version has no recorded
                # UIDVALIDITY. Replay the lookback once so an upgrade also
                # recovers mail missed after an earlier epoch change.
                epoch_missing = bool(epoch and not previous_epoch and last_uid > 0)
                if epoch_changed:
                    LOGGER.warning(t("imap.uidvalidity_changed", old=previous_epoch, new=epoch))
                elif epoch_missing:
                    LOGGER.warning(t("imap.uidvalidity_initial", uid=last_uid))
                if epoch_changed or epoch_missing:
                    last_uid = 0
                highest_uid = last_uid

                uids = self._search(connection, last_uid)
                if uids:
                    LOGGER.info("IMAP: %d new e-mail(s)", len(uids))

                for raw_uid in uids:
                    uid = raw_uid.decode("ascii", errors="ignore")
                    if not uid.isdigit() or int(uid) <= last_uid:
                        continue
                    job_batch = self._fetch_one(connection, uid)
                    jobs.extend(job_batch)
                    highest_uid = max(highest_uid, int(uid))
        except imaplib.IMAP4.error as exc:
            raise SourceError(f"IMAP failure: {exc}") from exc
        except OSError as exc:
            raise SourceError(f"IMAP network failure: {exc}") from exc

        updates = {}
        if epoch is not None and epoch != previous_epoch:
            updates[UIDVALIDITY_KEY] = epoch
        if epoch_changed or epoch_missing or highest_uid > last_uid:
            updates[LAST_UID_KEY] = str(highest_uid)
        if updates:
            self.store.kv_set_many(updates)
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
            raise SourceError("IMAP search failed")

        raw_uids = list(data[0].split()) if data and data[0] else []
        if last_uid <= 0:
            return raw_uids
        # UID n:* always returns the highest UID even when nothing is newer.
        return [uid for uid in raw_uids if uid.isdigit() and int(uid) > last_uid]

    def _fetch_one(self, connection: imaplib.IMAP4_SSL, uid: str) -> list[Job]:
        status, fetched = connection.uid("FETCH", uid, "(RFC822)")
        if status != "OK" or not fetched:
            LOGGER.warning("IMAP: empty fetch for uid %s", uid)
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

        # UIDs are only unique within a mailbox epoch. When the sender supplies
        # no Message-ID, dedupe identical messages by bytes, not the reused UID.
        message_id = (message.get("Message-ID") or "").strip()
        if not message_id:
            message_id = f"sha256:{hashlib.sha256(raw).hexdigest()}"
        received_at = message.get("Date")
        if not self.store.save_email(message_id, uid, received_at, raw, PARSE_VERSION):
            LOGGER.debug("IMAP: e-mail %s already processed", message_id)
            return []

        parsed = parse_email(raw, now=utcnow())
        self.store.set_email_job_count(message_id, len(parsed.jobs))
        if parsed.notes:
            LOGGER.warning("IMAP: %s", "; ".join(parsed.notes))
        LOGGER.info(
            "IMAP: '%s' from %s -> %d job(s)",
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
