"""Single-instance guard for the daemon.

Uses an OS file lock so two daemons cannot poll the same mailbox at once.
The file also carries the current PID, which `workbot stop` uses.
"""

from __future__ import annotations

import os
from pathlib import Path


class AlreadyRunning(RuntimeError):
    def __init__(self, pid: int | None) -> None:
        super().__init__(f"another daemon is already running (pid {pid})")
        self.pid = pid


def read_pid(path: str | Path) -> int | None:
    try:
        text = Path(path).read_text(encoding="ascii").strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


class InstanceLock:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        # Windows byte-range locks block reads of the locked region, so the PID
        # lives in a sidecar file instead of inside the lock file.
        self.pid_path = self.path.with_suffix(".pid")
        self._handle = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+", encoding="ascii")
        try:
            handle.seek(0)
            if handle.read(1) == "":
                handle.seek(0)
                handle.write("\0")
                handle.flush()
            handle.seek(0)
            self._lock(handle)
        except OSError as exc:
            pid = read_pid(self.pid_path)
            handle.close()
            raise AlreadyRunning(pid) from exc

        self._handle = handle
        self.pid_path.write_text(str(os.getpid()), encoding="ascii")

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            self._unlock(self._handle)
        finally:
            self._handle.close()
            self._handle = None
        try:
            self.pid_path.unlink()
        except OSError:
            pass

    def __enter__(self) -> "InstanceLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()

    # -- platform primitives ----------------------------------------------

    @staticmethod
    def _lock(handle) -> None:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock(handle) -> None:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
