"""First-install validation must fail before creating any persistent store state."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("installer", Path(__file__).resolve().parents[1] / "deploy/install.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)


class FirstOwnerTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        for name, path in (("HOME", self.home), ("OWNER", self.home / "owner.json"),
                           ("TLS", self.home / "tls"), ("STATE", self.home / "state.json")):
            self.enterContext(patch.object(app, name, path))

    def test_bad_address_stops_before_configuration_or_download(self):
        with patch.object(app, "configure_tls") as tls, patch.object(app, "prepare") as prepare:
            for email in ("", "user.example.com", "owner@example.invalid", "a..b@example.com",
                          "user@-host.com", "user@example-.com", "x" * 65 + "@example.com",
                          "user@example.com\n", "user@a..example.com", "user@host.localhost"):
                os.environ["OWNER_EMAIL"] = email
                with self.assertRaisesRegex(app.Failure, "OWNER_EMAIL"):
                    app.check_config()
            tls.assert_not_called()
            prepare.assert_not_called()
            self.assertEqual(list(self.home.iterdir()), [])

    def test_image_validation_precedes_materializing_any_credentials(self):
        def reject(*args, data):
            self.assertEqual(args[0], "run")
            self.assertEqual(args[args.index("--network") + 1], "none")
            self.assertEqual(args[args.index("--log-driver") + 1], "none")
            self.assertIn("--read-only", args)
            self.assertIn("read_credentials()", args[-1])
            payload = json.load(data)
            self.assertEqual(payload["email"], "owner@example.com")
            self.assertNotIn(payload["email"], " ".join(args))
            self.assertNotIn(payload["password"], " ".join(args))
            raise app.Failure("Rejected by local image")

        with patch.object(app, "docker", side_effect=reject), patch.object(app, "prepare"), \
                patch.object(app, "empty_project"), patch.object(app, "configure_tls"), \
                patch.object(app, "migrate") as migrate:
            with self.assertRaisesRegex(app.Failure, "^Owner validation failed"):
                app.deploy("install", None, replacement=self.home / "stage")
            migrate.assert_not_called()
            self.assertEqual(list(self.home.iterdir()), [])
            os.environ["OWNER_EMAIL"] = "new.owner+shop@example.org"
            self.assertEqual(app.owner_email(), os.environ["OWNER_EMAIL"])


if __name__ == "__main__":
    unittest.main()
