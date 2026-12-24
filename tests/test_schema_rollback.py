"""Guard the migration boundary without starting containers or handling store data."""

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
OLD = "0084_seller_legal_receipts"
NEW = "0085_paid_legal_evidence"


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(app, "HOME", self.home))
        self.enterContext(patch.object(app, "STATE", self.home / "state.json"))
        self.run_migrations = app.migrate
        for name in ("docker", "compose", "tls_context", "snapshot", "migrate", "start",
                     "prepare", "copy_settings", "empty_project", "verify", "sql", "volumes"):
            setattr(self, name, self.enterContext(patch.object(app, name)))
        self.active = app.initial()
        self.previous = {**self.active, "BUILD_ID": "f" * 16}
        for cfg, revision in ((self.active, NEW), (self.previous, OLD)):
            folder = app.release(cfg)
            folder.mkdir(parents=True)
            app.write(folder / "schema", revision.encode())
        app.write(app.STATE, self.active)
        app.write(self.home / "previous.json", self.previous)
        self.volumes.return_value = 3
        self.snapshot.return_value = self.home / "safety"
        self.copy = self.home / "restore"
        self.copy.mkdir()
        (self.copy / "versions.json").write_bytes(app.LOCK.read_bytes())
        self.verify.return_value = dict(self.active)

    def test_exact_pair_stops_writers_then_rechecks_and_changes_only_the_copy(self):
        self.sql.side_effect = [NEW, NEW, "t", NEW, "t"]
        result = app.deploy("rollback", self.active)
        self.assertNotEqual(result["DATA_ID"], self.active["DATA_ID"])
        self.assertEqual(result["BUILD_ID"], self.previous["BUILD_ID"])
        self.migrate.assert_called_once_with(result, self.snapshot.return_value,
                                             downgrade_build=self.active["BUILD_ID"])
        self.start.assert_called_once_with(result)

    def test_same_revision_keeps_data_without_downgrade(self):
        app.write(app.release(self.previous) / "schema", NEW.encode())
        self.sql.side_effect = [NEW]
        result = app.deploy("rollback", self.active)
        self.migrate.assert_called_once_with(result, self.snapshot.return_value, downgrade_build=None)

    def test_only_newer_migrator_reverses_the_copy_then_previous_image_checks_head(self):
        self.volumes.return_value = 0
        self.sql.side_effect = [NEW, "t", OLD, OLD]
        for name in ("database.dump", "redis.tar", "media.tar"):
            (self.copy / name).touch()
        candidate = {**self.previous, "DATA_ID": "a" * 16}
        with patch.object(app, "database"), patch.object(app, "archive_command"):
            self.run_migrations(candidate, self.copy, downgrade_build=self.active["BUILD_ID"])
        down, up = self.compose.call_args_list[-2:]
        self.assertEqual(down.args[0], {**candidate, "BUILD_ID": self.active["BUILD_ID"]})
        self.assertEqual(down.args[-4:], ("migrate", "alembic", "downgrade", OLD))
        self.assertEqual(up.args[0], candidate)
        self.assertEqual(up.args[-1], "migrate")
        self.assertEqual((app.release(candidate) / "schema").read_text(), OLD)

    def test_unknown_pair_or_mismatched_metadata_fails_before_stopping(self):
        for active, target in ((OLD, OLD), (NEW, "0083_catalog_ai_drafts"), ("", OLD), (NEW + "\nextra", OLD)):
            app.write(app.release(self.previous) / "schema", target.encode())
            self.sql.return_value = active
            with self.assertRaises(app.Failure):
                app.deploy("rollback", self.active)
        self.snapshot.assert_not_called()

    def test_nonempty_inconsistent_and_unreadable_data_block_replacement(self):
        for action in ("restore", "rollback"):
            for answer in ("f", "", "t\nf", app.Failure("read failed")):
                self.sql.side_effect = ([NEW] if action == "rollback" else []) + [NEW, answer]
                with self.assertRaises(app.Failure):
                    app.deploy(action, self.active, self.copy if action == "restore" else None)
        self.snapshot.assert_not_called()
        self.prepare.assert_not_called()
        self.compose.assert_not_called()
        self.migrate.assert_not_called()

    def test_evidence_written_while_quiescing_restarts_the_original_without_switching(self):
        for action in ("restore", "rollback"):
            self.sql.side_effect = ([NEW] if action == "rollback" else []) + [NEW, "t", NEW, "f"]
            with self.assertRaisesRegex(app.Failure, "Cannot replace hosting evidence"):
                app.deploy(action, self.active, self.copy if action == "restore" else None)
            self.start.assert_called_once_with(self.active)
            self.start.reset_mock()
        self.compose.assert_not_called()
        self.copy_settings.assert_not_called()
        self.migrate.assert_not_called()

    def test_migration_error_returns_to_the_active_volumes_and_preserves_a_retry(self):
        self.sql.side_effect = [NEW, NEW, "t", NEW, "t"] * 2
        self.migrate.side_effect = [app.Failure("migration refused"), None]
        with self.assertRaisesRegex(app.Failure, "migration refused"):
            app.deploy("rollback", self.active)
        self.start.assert_called_once_with(self.active)
        self.assertEqual(json.loads(app.STATE.read_bytes()), self.active)
        self.assertEqual(json.loads((self.home / "previous.json").read_bytes()), self.previous)
        self.assertTrue(all(call.args[1:] == ("down",) for call in self.compose.call_args_list))
        retried = app.deploy("rollback", self.active)
        self.assertNotEqual(retried["DATA_ID"], self.migrate.call_args_list[0].args[0]["DATA_ID"])

    def test_fresh_recovery_does_not_depend_on_the_original_database(self):
        app.deploy("restore", None, self.copy)
        self.sql.assert_not_called()
        self.snapshot.assert_not_called()
        self.migrate.assert_called_once()

    def test_migration_rechecks_backup_and_source_manifest_before_starting_postgres(self):
        target = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA, app.CHECKOUT: app.MANUAL}
        self.volumes.return_value = 0
        self.verify.side_effect = app.Failure("Backup checksum mismatch")
        with self.assertRaisesRegex(app.Failure, "checksum"):
            self.run_migrations(target, self.copy)
        self.verify.side_effect = None
        self.verify.return_value = {**target, app.SCHEMA: app.PREVIOUS_SCHEMA}
        (self.copy / "versions.json").chmod(0o600)
        with self.assertRaisesRegex(app.Failure, "Unsupported source manifest"):
            self.run_migrations(target, self.copy)
        self.compose.assert_not_called()

    def test_unsafe_privileges_on_restored_0093_block_activation(self):
        target = {**self.active, app.SCHEMA: app.CURRENT_SCHEMA, app.CHECKOUT: app.MANUAL}
        self.volumes.return_value = 0
        self.verify.return_value = target
        (self.copy / "versions.json").chmod(0o600)
        for name in ("database.dump", "media.tar", "redis.tar"):
            (self.copy / name).touch()
        self.sql.side_effect = [app.CURRENT_SCHEMA, app.CURRENT_SCHEMA, "f"]
        with patch.object(app, "database"), patch.object(app, "archive_command"):
            with self.assertRaisesRegex(app.Failure, "Unsafe restored application privileges"):
                self.run_migrations(target, self.copy)
        self.assertEqual((app.release(target) / "schema").read_text(), NEW)
        self.start.assert_not_called()

    def test_missing_expected_volumes_cannot_hide_a_live_project(self):
        self.volumes.return_value = 0
        self.empty_project.side_effect = app.Failure("project in use")
        with self.assertRaisesRegex(app.Failure, "project in use"):
            app.deploy("restore", self.active, self.copy)
        self.empty_project.assert_called_once_with(self.active)
        self.prepare.assert_not_called()
        self.migrate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
