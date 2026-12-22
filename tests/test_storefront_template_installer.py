"""Contract checks for the installer's optional storefront mounts and recovery gate."""

import base64
import csv
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID

SPEC = importlib.util.spec_from_file_location("installer", Path(__file__).resolve().parents[1] / "deploy/install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class StorefrontTemplateTest(unittest.TestCase):
    def setUp(self):
        area = self.enterContext(tempfile.TemporaryDirectory(prefix="onesell-$,"))
        self.home = Path(area)
        self.enterContext(patch.object(installer, "HOME", self.home))
        self.enterContext(patch.object(installer, "STATE", self.home / "state.json"))
        self.cfg = {"PROJECT": "synthetic-project", "BUILD_ID": "1" * 16}
        source = installer.release(self.cfg) / "1sell-core"
        card = source / "src/core/data/storefronts.json"
        self.module = source / "src/core/services/storefront_entitlements.py"
        card.parent.mkdir(parents=True)
        self.module.parent.mkdir()
        card.write_text(json.dumps({"items": [{"id": "studio-pro"}]}))
        self.module.touch()
        self.key = self.home / "publisher.pem"
        self.key.write_bytes(b"-----BEGIN PUBLIC KEY-----\nZml4dHVyZQ==\n-----END PUBLIC KEY-----\n")
        self.start = self.enterContext(patch.object(installer, "start"))
        self.args = SimpleNamespace(template_action="init", publisher_id="studio-fixture", public_key=self.key)

    def fake_core(self, *args, data, capture, template_diagnostics):
        self.assertTrue(template_diagnostics)
        self.assertIn("--read-only", args)
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertEqual(args[args.index("--pull") + 1], "never")
        self.assertEqual(args[args.index("--user") + 1], f"{os.getuid()}:{os.getgid()}")
        mounts = [next(csv.reader([args[i + 1]])) for i, value in enumerate(args) if value == "--mount"]
        inputs, ledger = mounts
        self.assertIn("readonly", inputs)
        self.assertNotIn("readonly", ledger)
        state = Path(ledger[1].removeprefix("source="))
        if args[-1] == "init":
            (state / ".initialized").touch()
            (state / "state.json").touch()
            self.assertEqual(data.read(), b"")
            return '{"status":"initialized"}'
        self.assertEqual(data.read(), b"synthetic document\n")
        return '{"status":"imported"}'

    def init(self):
        with patch.object(installer, "docker", side_effect=self.fake_core), patch("builtins.print"):
            installer.manage_template(self.cfg, self.args)
        root = installer.template_root()
        trust = installer.template_existing(root)
        self.assertEqual(UUID(trust["installation_id"]).version, 4)
        self.assertTrue((root / "enabled").is_file())
        return root

    def cli_identity(self):
        with patch.object(sys, "argv", ["install.py", "identity"]), patch("builtins.print") as output:
            installer.main()
        return json.loads(output.call_args.args[0])

    def test_notices_cover_each_change_in_both_languages(self):
        for locale, details in (
            ({"LC_ALL": "ru_RU.UTF-8", "LC_MESSAGES": "en", "LANG": "en"}, {
                "init": "отпечаток", "import": "Отзыв окончателен", "replace": "других магазинов",
                "suspend": "всей установки", "resume": "не продлевает права", "restore": "не восстановятся",
            }),
            ({"LC_ALL": "", "LC_MESSAGES": "en", "LANG": "ru"}, {
                "init": "fingerprint", "import": "Revocation is permanent", "replace": "other stores",
                "suspend": "entire installation", "resume": "without renewing", "restore": "will be lost",
            }),
        ):
            with patch.dict(os.environ, locale):
                for action, phrase in details.items():
                    with self.subTest(action=action, locale=locale):
                        message = installer.template_notice(action)
                        self.assertIn(phrase, message)
                        self.assertIn("./install.sh backup", message)
                        self.assertRegex(message, r"Сторонние данные|Third-party data")
                        self.assertRegex(message, r"стандартная|standard layout")
                        if action != "restore":
                            self.assertRegex(message, r"Товары, заказы|Products, orders")

    def test_cli_warns_before_changes_and_keeps_identity_quiet(self):
        root = installer.template_root()
        installer.STATE.touch()
        with patch.object(installer, "active", return_value=self.cfg), \
                patch.object(installer, "docker", side_effect=self.fake_core), \
                patch.dict(os.environ, {"LC_ALL": "", "LC_MESSAGES": "", "LANG": "ru"}):
            for command, extra, enabled_before in (
                ("init", ["--publisher-id", "fixture", "--public-key", str(self.key)], False),
                ("suspend", [], True), ("resume", ["--confirm-current-ledger"], False),
                ("identity", [], True),
            ):
                def check_before(message):
                    self.assertEqual(message, installer.template_notice(command))
                    self.assertTrue(message.startswith("Внимание!"))
                    self.assertEqual((root / "enabled").is_file(), enabled_before)
                    if command == "init":
                        self.assertFalse((self.home / "installation-identity.json").exists())

                with patch.object(sys, "argv", ["install.py", "storefront-template", command, *extra]), \
                        patch.object(installer, "info", side_effect=check_before) as notice, \
                        redirect_stdout(io.StringIO()) as output:
                    installer.main()
                if command == "identity":
                    notice.assert_not_called()
                    self.assertTrue(json.loads(output.getvalue())["enabled"])
                else:
                    notice.assert_called_once()

    def test_import_notice_precedes_stdin_and_never_consumes_the_document(self):
        self.init()
        card = self.home / "replacement.json"
        card.write_bytes(b'{"id":"studio-pro"}')
        for language, state, replacement, action in (
            ("ru", "active", card, "replace"), ("en", "revoked", None, "import"),
        ):
            payload = base64.urlsafe_b64encode(json.dumps({"status": state}).encode()).rstrip(b"=")
            document = b"fixture." + payload + b".synthetic\n"
            args = SimpleNamespace(template_action="import", document="-", card=replacement)
            with patch.dict(os.environ, {"LC_ALL": language}), redirect_stderr(io.StringIO()) as diagnostics, \
                    redirect_stdout(io.StringIO()) as result, patch.object(sys, "stdin") as source, \
                    patch.object(installer, "run_template_core", return_value="imported") as core:
                def read(limit):
                    self.assertEqual(diagnostics.getvalue(), installer.template_notice(action) + "\n")
                    return document

                source.buffer.read.side_effect = read
                installer.manage_template(self.cfg, args)
                source.buffer.read.assert_called_once()
                source.readline.assert_not_called()
                core.assert_called_once()
                self.assertEqual(core.call_args.kwargs["document"], document)
                self.assertEqual(json.loads(result.getvalue()), {"status": "imported"})
                self.assertNotIn("synthetic", diagnostics.getvalue())

    def test_unavailable_stderr_cannot_stop_a_revocation(self):
        self.init()
        document = self.home / "revocation"
        document.write_bytes(b"synthetic document\n")
        args = SimpleNamespace(template_action="import", document=document, card=None)
        closed = io.StringIO()
        closed.close()
        for stream in (None, closed):
            with redirect_stderr(stream), redirect_stdout(io.StringIO()) as result, \
                    patch.object(installer, "docker", side_effect=self.fake_core) as core:
                installer.manage_template(self.cfg, args)
                core.assert_called_once()
                self.assertEqual(json.loads(result.getvalue()), {"status": "imported"})

    def test_identity_is_created_once_without_a_shop_or_template(self):
        identity = self.cli_identity()
        self.assertEqual(set(identity), {"installation_id"})
        self.assertEqual(UUID(identity["installation_id"]).version, 4)
        self.assertEqual(self.cli_identity(), identity)
        self.assertFalse(installer.template_root().exists())
        self.assertFalse(installer.STATE.exists())
        self.assertNotIn("installation-identity.json", installer.FILES)
        root = self.init()
        self.assertEqual(installer.template_existing(root)["installation_id"], identity["installation_id"])
        self.assertEqual(self.cli_identity(), identity)

    def test_operator_reads_verified_local_image_and_runtime_only_has_read_only_mounts(self):
        root = self.init()
        model = json.loads(installer.template_override(self.cfg).read_bytes())
        self.assertEqual(set(model["services"]), {"core"})
        runtime = model["services"]["core"]
        self.assertEqual(runtime["group_add"], [str(os.getgid())])
        self.assertTrue(all(mount["read_only"] and not mount["bind"]["create_host_path"]
                            for mount in runtime["volumes"]))
        self.assertEqual({mount["source"].replace("$$", "$") for mount in runtime["volumes"]},
                         {str(root / name) for name in ("inputs", "ledger")})
        self.assertNotIn("storefront-entitlements", installer.FILES)
        with self.assertRaises(installer.Failure):
            installer.manage_template(self.cfg, self.args)

    def test_import_while_suspended_and_rollback_preserve_the_operator_state(self):
        root = self.init()
        ledger = root / "ledger/state.json"
        ledger.write_bytes(b"operator state")
        installer.manage_template(self.cfg, SimpleNamespace(template_action="suspend"))
        self.assertIsNone(installer.template_override(self.cfg))
        document = self.home / "incoming"
        document.write_bytes(b"synthetic document\n")
        with patch.object(installer, "docker", side_effect=self.fake_core), patch("builtins.print"):
            installer.manage_template(self.cfg, SimpleNamespace(template_action="import", document=document, card=None))
        self.assertIsNone(installer.template_override(self.cfg))
        installer.set_template_enabled(root, True)
        self.module.unlink()
        self.assertIsNone(installer.template_override(self.cfg))
        self.assertEqual(ledger.read_bytes(), b"operator state")

    def test_missing_ledger_cannot_be_reinitialized_by_resume(self):
        root = self.init()
        installer.set_template_enabled(root, False)
        (root / "ledger/state.json").unlink()
        with patch.object(installer, "docker") as command, self.assertRaises(installer.Failure):
            installer.manage_template(self.cfg, SimpleNamespace(template_action="resume"))
        command.assert_not_called()
        self.assertIsNone(installer.template_override(self.cfg))

    def test_resume_only_enables_read_access_to_the_existing_ledger(self):
        root = self.init()
        installer.set_template_enabled(root, False)
        with patch.object(installer, "docker") as command:
            installer.manage_template(self.cfg, SimpleNamespace(template_action="resume"))
        command.assert_not_called()
        self.assertIsNotNone(installer.template_override(self.cfg))

    def test_loss_of_the_template_directory_preserves_identity_and_denies_reset(self):
        root = self.init()
        identity = self.cli_identity()
        root.rename(self.home / "unavailable-template-operator")
        self.assertEqual(self.cli_identity(), identity)
        with patch.object(installer, "docker") as command, self.assertRaises(installer.Failure):
            installer.manage_template(self.cfg, self.args)
        command.assert_not_called()
        self.assertFalse(root.exists())

    def test_copy_of_store_data_on_a_new_host_does_not_inherit_the_uuid(self):
        original = self.cli_identity()
        self.restore_store(self.cfg)
        self.assertEqual(self.cli_identity(), original)
        with tempfile.TemporaryDirectory() as destination, patch.object(installer, "HOME", Path(destination)):
            self.restore_store(None)
            identity = self.cli_identity()
            self.assertNotEqual(identity, original)
            self.assertEqual(self.cli_identity(), identity)

    def test_loss_of_identity_with_an_existing_ledger_blocks_new_identity(self):
        self.init()
        (self.home / "installation-identity.json").unlink()
        with self.assertRaises(installer.Failure):
            self.cli_identity()
        self.assertIsNone(installer.template_override(self.cfg))

    def restore_store(self, old):
        copy = self.home / "backup"
        copy.mkdir(exist_ok=True)
        lock = self.home / "versions.json"
        lock.write_bytes(b"test manifest")
        (copy / "versions.json").write_bytes(lock.read_bytes())
        with ExitStack() as patches:
            patches.enter_context(patch.object(installer, "LOCK", lock))
            restored = {**installer.initial(), **self.cfg}
            patches.enter_context(patch.object(installer, "verify", return_value=restored))
            patches.enter_context(patch.object(installer, "volumes", return_value=3))
            patches.enter_context(patch.object(installer, "require_empty_evidence", return_value=installer.WITH_EVIDENCE))
            patches.enter_context(patch.object(installer, "snapshot", return_value=copy))
            for name in ("tls_context", "prepare", "compose", "copy_settings", "migrate", "empty_project"):
                patches.enter_context(patch.object(installer, name))
            patches.enter_context(patch.object(installer, "STATE", installer.HOME / "state.json"))
            installer.deploy("restore", old, copy)

    def test_restore_suspends_templates_without_restoring_the_operator_ledger(self):
        root = self.init()
        identity = self.cli_identity()
        ledger = root / "ledger/state.json"
        ledger.write_bytes(b"current operator state after revocation")
        with redirect_stderr(io.StringIO()) as diagnostics:
            self.restore_store(self.cfg)
        self.assertIn(installer.template_notice("restore"), diagnostics.getvalue())
        self.assertFalse((root / "enabled").exists())
        self.assertEqual(ledger.read_bytes(), b"current operator state after revocation")
        self.assertEqual(self.cli_identity(), identity)

    def test_failed_initialization_persists_no_trust(self):
        with patch.object(installer, "docker", side_effect=installer.Failure("rejected")), self.assertRaises(installer.Failure):
            installer.manage_template(self.cfg, self.args)
        self.assertFalse(installer.template_root().exists())
        self.start.assert_not_called()

    def test_docker_diagnostic_contains_only_a_fixed_code(self):
        result = SimpleNamespace(returncode=125, stderr=b"invalid mount config: synthetic path and content")
        with patch.object(installer.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(installer.Failure, "^TEMPLATE_COMMAND_MOUNT$"):
                installer.docker("run", template_diagnostics=True)


if __name__ == "__main__":
    unittest.main()
