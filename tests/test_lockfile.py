import os
import unittest

from tests.helpers import cleanup_data_dir, make_data_dir
from workbot.lockfile import AlreadyRunning, InstanceLock, read_pid


class LockfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data_dir = make_data_dir()
        self.path = self.data_dir / "daemon.lock"

    def tearDown(self) -> None:
        cleanup_data_dir(self.data_dir)

    def test_acquire_writes_pid_and_releases(self) -> None:
        lock = InstanceLock(self.path)
        lock.acquire()
        try:
            self.assertEqual(read_pid(lock.pid_path), os.getpid())
        finally:
            lock.release()
        self.assertIsNone(read_pid(lock.pid_path))

    def test_reacquire_after_release(self) -> None:
        first = InstanceLock(self.path)
        first.acquire()
        first.release()
        second = InstanceLock(self.path)
        second.acquire()
        second.release()

    def test_second_instance_is_rejected(self) -> None:
        first = InstanceLock(self.path)
        first.acquire()
        try:
            second = InstanceLock(self.path)
            with self.assertRaises(AlreadyRunning):
                second.acquire()
        finally:
            first.release()

    def test_read_pid_missing_or_invalid(self) -> None:
        self.assertIsNone(read_pid(self.path))
        self.path.write_text("not-a-pid", encoding="ascii")
        self.assertIsNone(read_pid(self.path))


if __name__ == "__main__":
    unittest.main()
