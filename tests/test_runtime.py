import unittest

from workbot.runtime import CA_BUNDLE_CANDIDATES, hydrate_runtime


class RuntimeTests(unittest.TestCase):
    def test_hydrates_missing_user_values(self) -> None:
        env = {}
        user = {
            "WORKBOT_IMAP_PASSWORD": "fixture-value",
            "WORKBOT_CONFIG": r"C:\repo\config.toml",
            "WORKBOT_PROFILE": r"C:\repo\profile.toml",
        }

        hydrate_runtime(
            env,
            read_user_env=user.get,
            exists=lambda path: False,
            platform="win32",
        )

        self.assertEqual(env["WORKBOT_IMAP_PASSWORD"], "fixture-value")
        self.assertEqual(env["WORKBOT_CONFIG"], r"C:\repo\config.toml")
        self.assertEqual(env["WORKBOT_PROFILE"], r"C:\repo\profile.toml")
        self.assertNotIn("SSL_CERT_FILE", env)

    def test_does_not_overwrite_process_values(self) -> None:
        env = {
            "WORKBOT_IMAP_PASSWORD": "process-value",
            "WORKBOT_CONFIG": r"D:\other\config.toml",
        }

        hydrate_runtime(
            env,
            read_user_env=lambda name: "user-value",
            exists=lambda path: False,
            platform="win32",
        )

        self.assertEqual(env["WORKBOT_IMAP_PASSWORD"], "process-value")
        self.assertEqual(env["WORKBOT_CONFIG"], r"D:\other\config.toml")

    def test_sets_only_existing_ca_bundle(self) -> None:
        env = {}
        wanted = CA_BUNDLE_CANDIDATES[0]

        hydrate_runtime(
            env,
            read_user_env=lambda name: None,
            exists=lambda path: path == wanted,
            platform="win32",
        )

        self.assertEqual(env["SSL_CERT_FILE"], wanted)

    def test_non_windows_is_noop(self) -> None:
        env = {}

        hydrate_runtime(
            env,
            read_user_env=lambda name: "should-not-be-read",
            exists=lambda path: True,
            platform="linux",
        )

        self.assertEqual(env, {})


if __name__ == "__main__":
    unittest.main()
