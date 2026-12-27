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

    def test_old_and_abbreviated_transition_flags_are_rejected(self):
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
                self.assertFalse(any(name.startswith(("CHECKOUT_ADAPTERS_", "UNF_STOCK_GUARD_", "STUDIO_"))
                                     for name in env))
                if name in {"core", "storefront"}:
                    self.assertEqual(env["ON_PREM_CHECKOUT_ENABLED"], str(int(mode == app.MANUAL)))
                    self.assertTrue(env["ON_PREM_CHECKOUT_SECRET"] == secret)
                else:
                    self.assertNotIn("ON_PREM_CHECKOUT_ENABLED", env)
                    self.assertNotIn("ON_PREM_CHECKOUT_SECRET", env)
            if secret:
                self.assertEqual(raw.count(secret), 2)
            core = model["services"]["core"]["environment"]
            self.assertEqual(core["INTEGRATION_ACCESS_MODE"], "on-prem")
            self.assertFalse("API_KEYS" in core)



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
            app.write(folder / "versions.json", app.LOCK.read_bytes())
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

    def test_schema_upgrade_requires_exact_rc1_and_explicit_confirmation(self):
        manifest = app.release(self.active) / "versions.json"
        app.write(manifest, b"synthetic release rc.1")
        self.sql.return_value = app.WITH_CHECKOUT
        with self.assertRaisesRegex(app.Failure, "Unsupported update source"):
            app.deploy("update", self.active, confirm_schema=True)
        self.active[app.SCHEMA] = app.PREVIOUS_SCHEMA
        app.write(app.release(self.active) / "schema", app.PREVIOUS_SCHEMA.encode())
        self.sql.return_value = app.PREVIOUS_SCHEMA
        with self.assertRaisesRegex(app.Failure, "Unsupported update source"):
            app.deploy("update", self.active, confirm_schema=True)
        with patch.object(app, "PREVIOUS_MANIFEST", app.digest(manifest)), patch.object(app, "migrate"):
            with self.assertRaisesRegex(app.Failure, "--confirm-schema-upgrade"):
                app.deploy("update", self.active)
            self.snapshot.assert_not_called()
            self.prepare.assert_not_called()
            cfg = app.deploy("update", self.active, confirm_schema=True)
        self.assertEqual(cfg[app.CHECKOUT], app.MANUAL)
        self.assertEqual(cfg[app.SCHEMA], app.CURRENT_SCHEMA)
        self.assertNotEqual(cfg["DATA_ID"], self.active["DATA_ID"])

    def test_no_downgrade_or_in_place_recovery_from_0093(self):
        active = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA}
        app.write(app.release(active) / "schema", app.CURRENT_SCHEMA.encode())
        self.sql.return_value = app.CURRENT_SCHEMA
        app.write(self.home / "previous.json", {**self.previous, app.CHECKOUT: app.MANUAL})
        app.write(app.release(self.previous) / "schema", app.WITH_CHECKOUT.encode())
        with self.assertRaisesRegex(app.Failure, "Cannot roll back schema 0093"):
            app.deploy("rollback", active)
        self.verify.return_value = dict(active)
        with self.assertRaisesRegex(app.Failure, "Cannot replace an active installation"):
            app.deploy("restore", active, self.copy)
        self.snapshot.assert_not_called()
        self.prepare.assert_not_called()
        self.compose.assert_not_called()

    def test_current_update_checks_schema_and_marker_before_stopping(self):
        active = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA}
        self.sql.return_value = app.CURRENT_SCHEMA
        with self.assertRaisesRegex(app.Failure, "Unsupported update source"):
            app.deploy("update", active)
        app.write(app.release(active) / "schema", app.CURRENT_SCHEMA.encode())
        with self.assertRaisesRegex(app.Failure, "Use update without"):
            app.deploy("update", active, confirm_schema=True)
        with self.assertRaises(app.Failure):
            app.validate({**active, app.SCHEMA: app.WITH_CHECKOUT})
        self.snapshot.assert_not_called()
        with patch.object(app, "migrate"):
            cfg = app.deploy("update", active)
        self.assertEqual(cfg[app.SCHEMA], app.CURRENT_SCHEMA)
        self.assertNotEqual(cfg["DATA_ID"], active["DATA_ID"])

    def test_only_exact_rc1_may_return_as_apps_on_current_schema(self):
        active = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA}
        prior = {**self.previous, app.SCHEMA: app.PREVIOUS_SCHEMA, app.CHECKOUT: app.MANUAL}
        self.sql.return_value = app.CURRENT_SCHEMA
        app.write(self.home / "previous.json", prior)
        for cfg in (active, prior):
            root = app.release(cfg)
            app.write(root / "schema", cfg[app.SCHEMA].encode())
            app.write(root / "compose.yaml", (ROOT / "compose.yaml").read_bytes())
            app.write(root / "checkout.mode", app.MANUAL.encode())
            app.write(root / "checkout.key", os.urandom(32).hex().encode())
        manifest = app.release(prior) / "versions.json"
        app.write(manifest, b"other release")
        with self.assertRaisesRegex(app.Failure, "Unrecognized manual"):
            app.check_manual_build(prior)
        with self.assertRaisesRegex(app.Failure, "Unsupported update source"):
            app.deploy("update", prior)
        with self.assertRaisesRegex(app.Failure, "reviewed rc.1"):
            app.deploy("rollback", active)
        self.sql.side_effect = lambda cfg, q: "ready" if "unf_stock_guards" in q else app.CURRENT_SCHEMA
        app.write(manifest, b"synthetic 0093 rc.1")
        with patch.object(app, "PREVIOUS_MANIFEST", app.digest(manifest)), patch.object(app, "migrate") as migrate:
            app.write(app.release(prior) / "checkout.mode", app.LEGACY.encode())
            with self.assertRaisesRegex(app.Failure, "checkout format"):
                app.deploy("rollback", active)
            self.snapshot.assert_not_called()
            app.write(app.release(prior) / "checkout.mode", app.MANUAL.encode())
            restored = app.deploy("rollback", active)
            self.assertEqual(restored["BUILD_ID"], prior["BUILD_ID"])
            self.assertEqual(restored[app.MIGRATOR], active["BUILD_ID"])
            self.assertEqual(restored[app.SCHEMA], app.CURRENT_SCHEMA)
            self.assertEqual(app.migration_build(restored)["BUILD_ID"], active["BUILD_ID"])
            self.assertNotEqual(restored["DATA_ID"], active["DATA_ID"])
            migrate.assert_called_once_with(restored, self.copy, downgrade_build=None)
            resumed = app.deploy("rollback", restored)
            self.assertEqual(resumed["BUILD_ID"], active["BUILD_ID"])
            self.assertNotIn(app.MIGRATOR, resumed)
            upgraded = app.deploy("update", restored)
            self.assertEqual(upgraded[app.SCHEMA], app.CURRENT_SCHEMA)
            self.assertNotIn(app.MIGRATOR, upgraded)
            self.assertNotEqual(restored["DATA_ID"], upgraded["DATA_ID"])
            app.write(app.release(active) / "versions.json", b"altered")
            with self.assertRaisesRegex(app.Failure, "migration build"):
                app.check_manual_build(restored)

    def test_rc1_safety_errors_are_specific_and_fail_closed(self):
        for result, message in (("stock", "stock guards"), ("operation", "payments or shipments"),
                                ("refund", "refunds"), ("receipt", "receipts"),
                                ("", "Cannot verify"), ("ready\nother", "Cannot verify")):
            with self.subTest(result=result), self.assertRaisesRegex(app.Failure, message):
                self.sql.return_value = result
                app.require_rc1_compatible(self.active)
        self.sql.side_effect = app.Failure("read failed")
        with self.assertRaisesRegex(app.Failure, "read failed"):
            app.require_rc1_compatible(self.active)

    def test_incompatible_state_before_quiesce_after_quiesce_or_on_copy(self):
        active = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA}
        prior = {**self.previous, app.SCHEMA: app.PREVIOUS_SCHEMA, app.CHECKOUT: app.MANUAL}
        app.write(app.STATE, active)
        app.write(self.home / "previous.json", prior)
        for cfg in (active, prior):
            root = app.release(cfg)
            app.write(root / "schema", cfg[app.SCHEMA].encode())
            app.write(root / "compose.yaml", (ROOT / "compose.yaml").read_bytes())
            app.write(root / "checkout.mode", app.MANUAL.encode())
            app.write(root / "checkout.key", os.urandom(32).hex().encode())
        manifest = app.release(prior) / "versions.json"
        app.write(manifest, b"synthetic 0093 rc.1")
        self.verify.return_value = active
        with patch.object(app, "PREVIOUS_MANIFEST", app.digest(manifest)):
            self.sql.side_effect = [app.CURRENT_SCHEMA, "receipt"]
            with self.assertRaisesRegex(app.Failure, "receipts"):
                app.deploy("rollback", active)
            self.snapshot.assert_not_called()
            self.sql.side_effect = [app.CURRENT_SCHEMA, "ready", "stock"]
            with self.assertRaisesRegex(app.Failure, "stock guards"):
                app.deploy("rollback", active)
            self.start.assert_called_once_with(active)
            self.start.reset_mock()
            self.compose.assert_not_called()
            self.sql.side_effect = [app.CURRENT_SCHEMA, "ready", "ready", app.CURRENT_SCHEMA, "operation"]
            self.volumes.side_effect = [3, 0]
            with self.assertRaisesRegex(app.Failure, "payments or shipments"):
                app.deploy("rollback", active)
            self.start.assert_called_once_with(active)
            self.assertFalse(any("migrate" in call.args for call in self.compose.call_args_list))
            self.assertEqual(json.loads(app.STATE.read_bytes()), active)
            self.assertEqual(json.loads((self.home / "previous.json").read_bytes()), prior)

    def test_wrong_schema_in_dump_stops_before_alembic_and_restarts_original(self):
        self.active[app.SCHEMA] = app.PREVIOUS_SCHEMA
        app.write(app.STATE, self.active)
        app.write(app.release(self.active) / "schema", app.PREVIOUS_SCHEMA.encode())
        app.write(self.copy / "state.json", self.active)
        self.verify.return_value = dict(self.active)
        self.sql.side_effect = [app.PREVIOUS_SCHEMA, app.WITH_EVIDENCE]
        self.volumes.side_effect = [3, 0]
        with patch.object(app, "PREVIOUS_MANIFEST", app.digest(app.LOCK)):
            with self.assertRaisesRegex(app.Failure, "Unexpected schema in restored copy"):
                app.deploy("update", self.active, confirm_schema=True)
        self.start.assert_called_once_with(self.active)
        self.assertFalse(any("migrate" in call.args for call in self.compose.call_args_list))
        self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)

    def previous_manual(self):
        earlier = {**self.previous, app.CHECKOUT: app.UNFILTERED}
        app.write(self.home / "previous.json", earlier)
        root = app.release(earlier)
        app.write(root / "schema", app.WITH_CHECKOUT.encode())
        app.write(root / "compose.yaml", (ROOT / "compose.yaml").read_bytes())
        app.write(root / "checkout.mode", app.UNFILTERED.encode())
        app.write(root / "checkout.key", os.urandom(32).hex().encode())
        self.sql.return_value = app.WITH_CHECKOUT
        return earlier

    def test_older_and_legacy_builds_must_use_their_own_transition(self):
        earlier = self.previous_manual()
        for source in (self.previous, earlier, {**self.active, app.CHECKOUT: app.LEGACY}):
            with self.assertRaisesRegex(app.Failure, "Unsupported update source"):
                app.deploy("update", source, confirm_schema=True)
        self.prepare.assert_not_called()
        self.snapshot.assert_not_called()

    def test_prior_manual_build_needs_verified_manifest_and_risk_acknowledgement(self):
        earlier = self.previous_manual()
        with patch.object(app, "RC4_MANIFEST", "0" * 64):
            with self.assertRaisesRegex(app.Failure, "Unrecognized manual"):
                app.deploy("rollback", self.active, allow_unfiltered=True)
        with patch.object(app, "RC4_MANIFEST", app.digest(app.LOCK)):
            with self.assertRaisesRegex(app.Failure, "allow-unfiltered-core"):
                app.deploy("rollback", self.active)
            self.snapshot.assert_not_called()
            self.start.assert_not_called()
            with patch.object(app, "migrate") as migrate:
                result = app.deploy("rollback", self.active, allow_unfiltered=True)
            self.assertEqual(result[app.CHECKOUT], app.UNFILTERED)
            self.assertEqual(result["BUILD_ID"], earlier["BUILD_ID"])
            self.assertNotEqual(result["DATA_ID"], self.active["DATA_ID"])
            migrate.assert_called_once_with(result, self.copy, downgrade_build=None)

    def test_missing_rollback_key_stops_before_downtime(self):
        earlier = self.previous_manual()
        (app.release(earlier) / "checkout.key").unlink()
        with patch.object(app, "RC4_MANIFEST", app.digest(app.LOCK)):
            with self.assertRaisesRegex(app.Failure, "checkout.key"):
                app.deploy("rollback", self.active, allow_unfiltered=True)
        self.snapshot.assert_not_called()
        self.start.assert_not_called()
        self.compose.assert_not_called()

    def test_return_to_filtered_build_requires_exact_manifest_without_unfiltered_opt_in(self):
        earlier = {**self.previous_manual(), app.CHECKOUT: app.MANUAL}
        app.write(self.home / "previous.json", earlier)
        root = app.release(earlier)
        app.write(root / "checkout.mode", app.MANUAL.encode())
        manifest = root / "versions.json"
        app.write(manifest, b"synthetic filtered release")
        with patch.object(app, "RC5_MANIFEST", app.digest(manifest)):
            app.write(manifest, b"synthetic filtered release ")
            with self.assertRaisesRegex(app.Failure, "Unrecognized manual"):
                app.deploy("rollback", self.active, allow_unfiltered=True)
            self.snapshot.assert_not_called()
            self.start.assert_not_called()
            app.write(manifest, b"synthetic filtered release")
            with patch.object(app, "migrate") as migrate:
                result = app.deploy("rollback", self.active)
            self.assertEqual(result[app.CHECKOUT], app.MANUAL)
            self.assertEqual(result["BUILD_ID"], earlier["BUILD_ID"])
            self.assertNotEqual(result["DATA_ID"], self.active["DATA_ID"])
            migrate.assert_called_once_with(result, self.copy, downgrade_build=None)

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
                    app.deploy(action, self.active, self.copy if action == "restore" else None,
                               allow_unfiltered=action == "rollback")
        self.snapshot.assert_not_called()
        self.start.assert_not_called()
        self.prepare.assert_not_called()

    def test_late_payment_keeps_previous_build_and_volumes(self):
        head = app.WITH_CHECKOUT
        for action in ("rollback", "restore"):
            self.sql.side_effect = ([head, head, "t", head, "f"] if action == "rollback"
                                    else [head, "t", head, "t", head, "t", head, "f"])
            with self.assertRaisesRegex(app.Failure, "Cannot replace checkout history"):
                app.deploy(action, self.active, self.copy if action == "restore" else None,
                           allow_unfiltered=action == "rollback")
            self.start.assert_called_once_with(self.active)
            self.start.reset_mock()
            self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)
        self.compose.assert_not_called()

    def test_cannot_turn_off_manual_checkout_by_rolling_back_within_same_schema(self):
        app.write(self.home / "previous.json", {**self.previous, app.CHECKOUT: app.LEGACY})
        app.write(app.release(self.previous) / "schema", app.WITH_CHECKOUT.encode())
        self.sql.return_value = app.WITH_CHECKOUT
        with self.assertRaisesRegex(app.Failure, "Cannot change the checkout mode"):
            app.deploy("rollback", self.active, allow_unfiltered=True)
        self.snapshot.assert_not_called()

    def test_newer_image_downgrades_only_a_rechecked_copy(self):
        old, new = app.WITH_EVIDENCE, app.WITH_CHECKOUT
        self.sql.side_effect = [new, new, "t", new, "t", new, "t", old, old]
        self.volumes.side_effect = [3, 0]
        result = app.deploy("rollback", self.active, allow_unfiltered=True)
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
            app.deploy("rollback", self.active, allow_unfiltered=True)
        self.start.assert_called_once_with(self.active)
        self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)
        self.assertFalse(any("downgrade" in record.args for record in self.compose.call_args_list))


if __name__ == "__main__":
    unittest.main()
