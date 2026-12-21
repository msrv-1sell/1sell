"""Offline checks for private, per-build checkout settings and legacy transitions."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("installer", ROOT / "deploy/install.py")
app = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(app)


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"PATH": os.defpath}, clear=True))
        self.enterContext(patch.object(app, "HOME", self.home))
        self.enterContext(patch.object(app, "STATE", self.home / "state.json"))
        self.legacy = app.initial()
        self.manual = {**self.legacy, app.CHECKOUT: app.MANUAL}

    def prepare(self, cfg):
        with patch.object(app, "sources", return_value={}), patch.object(app, "docker"):
            app.prepare(cfg, build=False)
        return app.release(cfg)

    def test_strict_settings_and_previous_release(self):
        self.assertEqual(app.validate(dict(self.legacy)), self.legacy)
        for value in (None, "", "1", True, "unknown"):
            with self.assertRaises(app.Failure):
                app.validate({**self.manual, app.CHECKOUT: value})
        root = app.release(self.legacy)
        root.mkdir(parents=True)
        app.write(root / "compose.yaml", b"services: {}")
        self.assertEqual(app.checkout_environment(self.legacy), {})
        with self.assertRaises(app.Failure):
            app.checkout_environment(self.manual)
        app.write(root / "checkout.mode", app.MANUAL.encode())
        with self.assertRaises(app.Failure):
            app.checkout_environment(self.legacy)

    def test_generated_server_key_never_part_of_state_or_backup(self):
        root = self.prepare(self.manual)
        original = app.checkout_environment(self.manual)
        key = original["INSTALLER_CHECKOUT_SECRET"]
        self.assertRegex(key, "^[a-f0-9]{64}$")
        self.assertEqual(original["INSTALLER_CHECKOUT_MODE"], "1")
        self.assertEqual((root / "checkout.key").stat().st_mode & 0o777, 0o600)
        self.assertNotIn("checkout.key", app.FILES)
        self.assertNotIn(key, json.dumps(self.manual))
        self.assertNotIn(key, (root / "compose.yaml").read_text())
        self.assertEqual(original, app.checkout_environment(self.manual))
        another = {**self.manual, "BUILD_ID": "a" * 16}
        self.prepare(another)
        self.assertTrue(app.checkout_environment(another)["INSTALLER_CHECKOUT_SECRET"] != key)

    def test_missing_or_changed_marker_or_key_never_selects_old_path(self):
        root = self.prepare(self.manual)
        with patch.object(app, "docker") as docker:
            for cfg in (self.legacy, {**self.manual, app.CHECKOUT: app.LEGACY}):
                with self.assertRaises(app.Failure):
                    app.compose(cfg, "ps")
            key = root / "checkout.key"
            key.chmod(0o644)
            with self.assertRaises(app.Failure):
                app.compose(self.manual, "ps")
            for bad in (b"", b" ", b"a" * 63, b"a" * 64 + b"\n", b"X" * 64):
                app.write(key, bad)
                with self.assertRaises(app.Failure):
                    app.compose(self.manual, "ps")
            key.unlink()
            with self.assertRaises(app.Failure):
                app.compose(self.manual, "ps")
            docker.assert_not_called()

    def test_environment_cannot_enable_checkout_on_upgrade(self):
        cfg = {**self.legacy, app.CHECKOUT: app.LEGACY}
        root = self.prepare(cfg)
        os.environ.update(ON_PREM_CHECKOUT_ENABLED="1", ON_PREM_CHECKOUT_SECRET="unexpected",
                          INSTALLER_CHECKOUT_MODE="1", INSTALLER_CHECKOUT_SECRET="unexpected")
        with patch.object(app, "docker") as docker:
            app.compose(cfg, "ps")
            env = docker.call_args.kwargs["env"]
            self.assertEqual(env["INSTALLER_CHECKOUT_MODE"], "0")
            for key in ("ON_PREM_CHECKOUT_ENABLED", "ON_PREM_CHECKOUT_SECRET", "INSTALLER_CHECKOUT_SECRET"):
                self.assertNotIn(key, env)
        self.assertFalse((root / "checkout.key").exists())

    def test_explicit_transition_requires_both_options(self):
        with patch.object(sys, "argv", ["install", "update"]), patch.object(app, "directory") as directory:
            for flag in ("--enable-checkout", "--confirm"):
                sys.argv[2:] = [flag]
                with patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
                    app.main()
                self.assertEqual(exc.exception.code, 2)
            directory.assert_not_called()

    def test_real_compose_secret_scope(self):
        if not shutil.which("docker"):
            self.skipTest("Compose CLI not installed")
        for mode in (app.LEGACY, app.MANUAL):
            cfg = {**self.legacy, app.CHECKOUT: mode, "BUILD_ID": mode[:1].encode().hex() * 8}
            self.prepare(cfg)
            raw = app.compose(cfg, "--profile", "maintenance", "config", "--format", "json", capture=True)
            model = json.loads(raw)
            self.assertEqual(set(model["services"]), set(app.SERVICES) | {"migrate"})
            secret = app.checkout_environment(cfg).get("INSTALLER_CHECKOUT_SECRET", "")
            for name, service in model["services"].items():
                env = service.get("environment", {})
                if name in {"core", "storefront"}:
                    self.assertEqual(env["ON_PREM_CHECKOUT_ENABLED"], str(int(mode == app.MANUAL)))
                    self.assertTrue(env["ON_PREM_CHECKOUT_SECRET"] == secret)
                else:
                    self.assertNotIn("ON_PREM_CHECKOUT_ENABLED", env)
                    self.assertNotIn("ON_PREM_CHECKOUT_SECRET", env)
            if secret:
                self.assertEqual(raw.count(secret), 2)
            self.assertEqual(model["services"]["core"]["environment"]["INTEGRATION_ACCESS_MODE"], "on-prem")



class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(app, "HOME", self.home))
        self.enterContext(patch.object(app, "STATE", self.home / "state.json"))
        for name in ("docker", "compose", "tls_context", "snapshot", "start", "prepare", "database",
                     "archive_command", "verify", "sql", "volumes"):
            setattr(self, name, self.enterContext(patch.object(app, name)))
        self.active = {**app.initial(), app.CHECKOUT: app.MANUAL}
        self.previous = {**self.active, "BUILD_ID": "f" * 16}
        self.previous.pop(app.CHECKOUT)
        for cfg, rev in ((self.active, app.WITH_CHECKOUT), (self.previous, app.WITH_EVIDENCE)):
            folder = app.release(cfg)
            folder.mkdir(parents=True)
            app.write(folder / "schema", rev.encode())
        app.write(app.STATE, self.active)
        app.write(self.home / "previous.json", self.previous)
        self.volumes.return_value = 3
        self.copy = self.home / "safety"
        self.copy.mkdir()
        self.snapshot.return_value = self.copy
        app.write(self.copy / "state.json", self.active)
        app.write(self.copy / "versions.json", app.LOCK.read_bytes())
        for name in ("database.dump", "media.tar", "redis.tar"):
            (self.copy / name).touch()
        self.verify.return_value = dict(self.active)

    def test_upgrade_preserves_legacy_and_requires_explicit_opt_in(self):
        with patch.object(app, "migrate"):
            self.sql.return_value = app.WITH_EVIDENCE
            legacy = app.deploy("update", self.previous)
            self.assertEqual(legacy[app.CHECKOUT], app.LEGACY)
            self.sql.return_value = app.WITH_CHECKOUT
            manual = app.deploy("update", legacy, enable_checkout=True)
            self.assertEqual(manual[app.CHECKOUT], app.MANUAL)
            self.assertEqual(app.deploy("update", manual)[app.CHECKOUT], app.MANUAL)
            with self.assertRaises(app.Failure):
                app.deploy("update", manual, enable_checkout=True)

    def test_no_unknown_jump_from_rc1(self):
        self.sql.return_value = app.BEFORE_EVIDENCE
        with self.assertRaises(app.Failure):
            app.deploy("update", self.previous)
        self.prepare.assert_not_called()
        self.snapshot.assert_not_called()

    def test_checkout_fences_cover_rollback_and_restore_even_after_cancellation(self):
        head = app.WITH_CHECKOUT
        for action in ("rollback", "restore"):
            for answer in ("f", "", "t\nf", app.Failure("database unavailable")):
                self.sql.side_effect = [head] + (["t"] if action == "restore" else []) + [head, answer]
                with self.assertRaises(app.Failure):
                    app.deploy(action, self.active, self.copy if action == "restore" else None)
        self.snapshot.assert_not_called()
        self.start.assert_not_called()
        self.prepare.assert_not_called()

    def test_late_payment_keeps_previous_build_and_volumes(self):
        head = app.WITH_CHECKOUT
        for action in ("rollback", "restore"):
            self.sql.side_effect = ([head, head, "t", head, "f"] if action == "rollback"
                                    else [head, "t", head, "t", head, "t", head, "f"])
            with self.assertRaisesRegex(app.Failure, "Cannot replace checkout history"):
                app.deploy(action, self.active, self.copy if action == "restore" else None)
            self.start.assert_called_once_with(self.active)
            self.start.reset_mock()
            self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)
        self.compose.assert_not_called()

    def test_cannot_turn_off_manual_checkout_by_rolling_back_within_same_schema(self):
        app.write(self.home / "previous.json", {**self.previous, app.CHECKOUT: app.LEGACY})
        app.write(app.release(self.previous) / "schema", app.WITH_CHECKOUT.encode())
        self.sql.side_effect = [app.WITH_CHECKOUT, app.WITH_CHECKOUT, "f"]
        with self.assertRaisesRegex(app.Failure, "Cannot replace checkout history"):
            app.deploy("rollback", self.active)
        self.snapshot.assert_not_called()

    def test_newer_image_downgrades_only_a_rechecked_copy(self):
        old, new = app.WITH_EVIDENCE, app.WITH_CHECKOUT
        self.sql.side_effect = [new, new, "t", new, "t", new, "t", old, old]
        self.volumes.side_effect = [3, 0]
        result = app.deploy("rollback", self.active)
        self.assertNotEqual(result["DATA_ID"], self.active["DATA_ID"])
        self.assertNotIn(app.CHECKOUT, result)
        down, up = self.compose.call_args_list[-2:]
        self.assertEqual(down.args[0], {**self.active, "DATA_ID": result["DATA_ID"]})
        self.assertEqual(down.args[-4:], ("migrate", "alembic", "downgrade", old))
        self.assertEqual(up.args[0], result)
        self.assertEqual(up.args[-1], "migrate")
        self.start.assert_called_once_with(result)

    def test_copy_failure_recovers_original_without_record_loss(self):
        new = app.WITH_CHECKOUT
        self.sql.side_effect = [new, new, "t", new, "t", new, "f"]
        self.volumes.side_effect = [3, 0]
        with self.assertRaisesRegex(app.Failure, "Cannot replace checkout history"):
            app.deploy("rollback", self.active)
        self.start.assert_called_once_with(self.active)
        self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)
        self.assertFalse(any("downgrade" in record.args for record in self.compose.call_args_list))


if __name__ == "__main__":
    unittest.main()
