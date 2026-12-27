"""Synthetic coverage for the optional Studio importer and Compose boundary."""

import argparse
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("installer", ROOT / "deploy/install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
package = installer.studio_package
profile = installer.studio_profile


def archive(tmp, extra=None):
    pkg = {"name": package.NAME, "version": "1.0.0", "private": True, "type": "module",
           "exports": {".": {"types": "./dist/index.d.ts", "import": "./dist/index.js"},
                       "./styles.css": "./studio.css", "./schema": "./schema/studio-design-v1.schema.json"},
           "dependencies": {"zod": "4.6.7"}, "peerDependencies": {"react": "^19", "react-dom": "^19"},
           "scripts": {"build": "node scripts/build.mjs"}}
    binary = tmp / "fixture.tgz"
    with tarfile.open(binary, "w:gz") as tar:
        for path in sorted(package.FIXED):
            info = tarfile.TarInfo("package/" + path)
            data = json.dumps(pkg).encode() if path == "package.json" else b"a synthetic fixture\n"
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if extra is not None:
            info = tarfile.TarInfo(extra[0]); info.type = extra[1]; info.linkname = "/outside"
            tar.addfile(info)
    return binary


def evidence(tmp, binary):
    row = {"release_id": 1, "asset_id": 2, "version": "v1.0.0", "name": binary.name,
           "size": binary.stat().st_size, "sha256": package.hash_bytes(binary.read_bytes()), "commit_sha": "d" * 40,
           "published_at": "2025-01-01T00:00:00.000000Z", "asset_created_at": "2025-01-01T00:01:00.000000Z"}
    common = {"schema": "1sell-studio-release-v1", "product_id": "storefront.studio-pro", "publisher_id": "fixture",
              "seller_id": 3, "repo_id": 4, "github_repository_id": 5}
    stamp = "2025-01-01T00:02:00.000000Z"
    pin = tmp / "pin.json"
    pin.write_text(json.dumps(common | {"release": row | {"verified_at": stamp, "available_at": stamp}}))
    release = tmp / "release.json"
    release.write_text(json.dumps(common | {"release": row}))
    return argparse.Namespace(archive=binary, pin=pin, pin_sha256=package.hash_bytes(pin.read_bytes()),
                              release=release, release_sha256=package.hash_bytes(release.read_bytes()))


class StudioInstaller(unittest.TestCase):
    def test_import_idempotent_and_edits_survive(self):
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            args = evidence(tmp, archive(tmp))
            root = tmp / "state"
            root.mkdir(mode=0o700)
            installer.studio_import(root, args)
            pin = json.loads(args.pin.read_bytes())
            store = root / "packages" / pin["release"]["sha256"]
            file = store / "edit/src/index.ts"
            file.write_text("local edit\n")
            installer.studio_import(root, args)
            self.assertEqual((store / "package.tgz").read_bytes(), args.archive.read_bytes())
            self.assertEqual(file.read_text(), "local edit\n")
            self.assertFalse((root / "active.json").exists())

    def test_rejects_bad_pin_evidence_asset_and_paths(self):
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            args = evidence(tmp, archive(tmp))
            with self.assertRaises(package.Invalid):
                package.verified(args.archive, args.pin, "0" * 64, args.release, args.release_sha256)
            data = json.loads(args.release.read_bytes())
            data["release"]["asset_id"] = 9
            args.release.write_text(json.dumps(data))
            with self.assertRaises(package.Invalid):
                package.verified(args.archive, args.pin, args.pin_sha256, args.release, args.release_sha256)
            with self.assertRaises(package.Invalid):
                package.verified(args.archive, args.pin, args.pin_sha256, args.release, package.hash_bytes(args.release.read_bytes()))
            for path, kind in (("package/../../x", tarfile.REGTYPE), ("package/src/linked.ts", tarfile.SYMTYPE),
                               ("package/photo.webp", tarfile.REGTYPE), ("package/docs/notices/extra.md", tarfile.REGTYPE)):
                with self.subTest(path=path), self.assertRaises(package.Invalid):
                    package.unpack(archive(tmp, (path, kind)).read_bytes(), "1.0.0")

    def test_profile_retains_every_registered_store(self):
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            creds = tmp / "private"
            creds.mkdir(mode=0o700)
            for name in profile.FILES.values():
                (creds / name).write_text("synthetic fixture\n")
                (creds / name).chmod(0o400)
            runtime = tmp / "runtime"
            for name in (".next", "studio-pro"):
                (runtime / name).mkdir(parents=True)
            opts = {"service_id": "fixture", "installation_id": "example", "origin": "https://peer.example.test",
                    "stores": ["s1"]}
            for invalid in (opts | {"stores": []}, opts | {"stores": ["s1", "s1"]}, opts | {"stores": ["s/1"]},
                            opts | {"stores": ["s" * 129]}, opts | {"stores": [1]}, opts | {"stores": "s1"},
                            opts | {"origin": "https://peer.example.test/path"}, opts | {"installation_id": "other"}):
                with self.assertRaises(package.Invalid):
                    profile.settings(invalid, "example")
            with patch.object(profile, "CORE_UID", creds.stat().st_uid):
                for count in (1, 2, 3, 4, 5, 12, 40):
                    with self.subTest(count=count):
                        stores = [f"shop-{i:03d}".ljust(128, "x") for i in range(count)]
                        registered = profile.settings(opts | {"stores": stores}, "example")
                        services = profile.override(registered, creds, "1.0.0", runtime)["services"]
                        for name in ("core", "worker"):
                            self.assertEqual(json.loads(services[name]["environment"]["STUDIO_RELEASE_MTLS_REGISTERED_STORES"]),
                                             stores)
                subset = profile.override(opts, creds, "1.0.0", runtime)["services"]
                for name in ("core", "worker"):
                    env = subset[name]["environment"]
                    self.assertEqual(env["STUDIO_DESIGN_ENABLED"], "1")
                    self.assertIn("STUDIO_RELEASE_MTLS_OWNER_REF_KEY_FILE", env)
                    self.assertNotIn("STUDIO_RELEASE_MTLS_OWNER_REF_KEY", env)
                    self.assertNotIn("ports", subset[name])
                    self.assertTrue(all(m["read_only"] and m["target"].startswith(profile.SECRET_MOUNT)
                                        for m in subset[name]["volumes"]))
                self.assertEqual(set(subset["beat"]["environment"]), {"STUDIO_RELEASE_MTLS_ENABLED"})
                self.assertEqual(subset["seller"]["environment"], {"STUDIO_PRO_UI_ENABLED": "1", "STUDIO_PRO_LINKING_ENABLED": "1"})
                self.assertTrue(all(m["read_only"] and not m["target"].startswith(profile.SECRET_MOUNT)
                                    for m in subset["storefront"]["volumes"]))
                (creds / "client.key").chmod(0o644)
                with self.assertRaises(package.Invalid):
                    profile.override(opts, creds, "1.0.0", runtime)

    def test_safe_runtime_aliases(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "build"
            source.mkdir()
            (source / "BUILD_ID").write_text("fixture")
            (source / "node_modules").mkdir()
            link = source / "node_modules/zod-66aa66aa66aa66aa"
            link.symlink_to("../../node_modules/zod")
            target = Path(work) / "out"
            package.next_runtime(source, target)
            self.assertEqual((target / "node_modules" / link.name).readlink(), Path("../../node_modules/zod"))
            link.unlink(); link.symlink_to("/external")
            with self.assertRaises(package.Invalid):
                package.next_runtime(source, Path(work) / "unsafe")

    def test_activation_checks_full_registration_larger_than_old_file_limit(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            archive, identifier, build = "a" * 64, "b" * 16, "c" * 16
            stores = [f"shop-{i:03d}".ljust(128, "x") for i in range(40)]
            config = {"installation_id": "fixture", "service_id": "fixture", "origin": "https://peer.example.test",
                      "stores": stores}
            config_file = root / "config.json"
            installer.write(config_file, config)
            self.assertGreater(config_file.stat().st_size, 4096)
            candidate = root / "builds" / archive / identifier
            runtime = candidate / "runtime"
            package.materialize(runtime, {".next/BUILD_ID": b"fixture", "studio-pro/dist/index.js": b"fixture"})
            installer.write(candidate / "build.json", {"build_id": build, "archive": archive, "runtime": identifier,
                                                       "version": "1.0.0", "manifest_sha256": installer.PREVIOUS_MANIFEST,
                                                       "inventory": package.runtime_digest(runtime)})
            release = {"version": "v1.0.0"}
            args = argparse.Namespace(config=config_file, archive_sha256=archive, runtime=identifier, credentials=root)
            with (patch.object(installer, "studio_release", return_value=(installer.PREVIOUS_MANIFEST, {})),
                  patch.object(installer, "studio_archive", return_value=(None, {"release": release, "publisher_id": "fixture"}, None)),
                  patch.object(installer, "template_root", return_value=root / "template"),
                  patch.object(installer, "installation_identity", return_value={"installation_id": "fixture"}),
                  patch.object(profile, "override", return_value={}),
                  patch.object(installer, "studio_switch") as switch,
                  patch.object(installer, "compose") as compose):
                compose.side_effect = lambda *a, **kw: self.assertEqual(json.load(kw["data"]), [release, "fixture", stores])
                with patch.object(installer, "studio_release", return_value=(installer.CURRENT_MANIFEST, {})):
                    with self.assertRaisesRegex(installer.Failure, "Build Studio"):
                        installer.studio_activate({"BUILD_ID": build}, root, args)
                    compose.assert_not_called()
                    switch.assert_not_called()
                installer.studio_activate({"BUILD_ID": build}, root, args)
                self.assertEqual(switch.call_args.args[2]["settings"], config)

    def test_suspension_recovers_after_interruption(self):
        with tempfile.TemporaryDirectory() as work, patch.object(installer, "HOME", Path(work)):
            root = installer.studio_root()
            root.mkdir(mode=0o700)
            marker = root / "active.json"
            installer.write(marker, {"profile": "fixture"})
            archive = root / "state-to-retain"
            archive.write_text("synthetic original and edits")
            cfg = {"fixture": True}
            with (patch.object(installer, "start", side_effect=[RuntimeError("interrupted"), None]) as start,
                  patch.object(installer, "compose") as compose):
                with self.assertRaises(installer.Failure):
                    installer.studio_suspend(cfg)
                self.assertFalse(marker.exists())
                installer.studio_suspend(cfg)
                self.assertEqual(start.call_count, 2)
                compose.assert_called_once_with(cfg, "stop", "ingress", "storefront", "seller", "core", "worker", "beat")
            self.assertEqual(archive.read_text(), "synthetic original and edits")

    def test_lost_identity_cannot_replace_existing_registration(self):
        with tempfile.TemporaryDirectory() as work, patch.object(installer, "HOME", Path(work)):
            (installer.studio_root() / "registration").mkdir(parents=True)
            with self.assertRaises(installer.Failure):
                installer.installation_identity(create=True)
            self.assertFalse((Path(work) / "installation-identity.json").exists())

    def test_active_profile_detects_runtime_tampering(self):
        with tempfile.TemporaryDirectory() as work, patch.object(installer, "HOME", Path(work)):
            root = installer.studio_root()
            identifier, build, archive = "a" * 16, "b" * 16, "c" * 64
            runtime = root / "builds" / archive / identifier / "runtime"
            package.materialize(runtime, {".next/BUILD_ID": b"fixture", ".next/static/common.js": b"fixture",
                                          "studio-pro/dist/index.js": b"fixture"})
            root.chmod(0o700)
            cfg = {"BUILD_ID": build}
            installer.release(cfg).mkdir(parents=True)
            data = {"build_id": build, "archive": archive, "runtime": identifier, "version": "1.0.0",
                    "manifest_sha256": installer.PREVIOUS_MANIFEST,
                    "inventory": package.runtime_digest(runtime), "settings": {}, "credentials": "/unused"}
            installer.write(root / "active.json", data)
            build_state = {k: v for k, v in data.items() if k not in ("settings", "credentials")}
            installer.write(runtime.parent / "build.json", build_state)
            with (patch.object(installer, "studio_release", return_value=(installer.PREVIOUS_MANIFEST, {})),
                  patch.object(installer, "installation_identity", return_value={"installation_id": "fixture"}),
                  patch.object(profile, "settings", return_value={}),
                  patch.object(profile, "override", return_value={"services": {}}) as overlay):
                self.assertIsNotNone(installer.studio_override(cfg))
                with patch.object(installer, "studio_release", return_value=(installer.CURRENT_MANIFEST, {})):
                    self.assertIsNone(installer.studio_override(cfg))
                    installer.write(root / "active.json", {**data, "manifest_sha256": installer.CURRENT_MANIFEST})
                    self.assertIsNone(installer.studio_override(cfg))
                    installer.write(root / "active.json", data)
                (runtime / ".next/static/common.js").write_bytes(b"changed")
                self.assertIsNone(installer.studio_override(cfg))
                overlay.assert_called_once()

    def test_same_installed_manifest_drives_preflight_build_and_activation(self):
        with tempfile.TemporaryDirectory() as work, patch.object(installer, "HOME", Path(work)):
            root = installer.directory(installer.studio_root())
            for older in (False, True):
                cfg = {"BUILD_ID": ("3" if older else "4") * 16, installer.CHECKOUT: installer.MANUAL,
                       installer.SCHEMA: installer.PREVIOUS_SCHEMA if older else installer.CURRENT_SCHEMA}
                folder = installer.release(cfg)
                core = folder / "1sell-core/src/core/services/studio_release_onprem.py"
                core.parent.mkdir(parents=True)
                installer.write(core, b"synthetic owner module")
                lock = folder / "versions.json"
                if older:
                    previous = json.loads(installer.LOCK.read_bytes())
                    previous["components"]["1sell-storefront"]["commit"] = "1" * 40
                    installer.write(lock, previous)
                else:
                    installer.write(lock, installer.LOCK.read_bytes())
                checksum = installer.digest(lock)
                old_pin = checksum if older else installer.PREVIOUS_MANIFEST
                with (patch.object(installer, "PREVIOUS_MANIFEST", old_pin),
                      patch.object(package, "OWNER_CHECK_SHA256", installer.digest(core))):
                    self.assertTrue(installer.studio_build_supported(cfg))
                    self.assertFalse(installer.studio_build_matches(cfg, {}))
                    self.assertTrue(installer.studio_build_matches(cfg, {"manifest_sha256": checksum}))
                    self.assertFalse(installer.studio_build_matches(cfg, {"manifest_sha256": "0"*64}))
                    archive_id = "a"*64
                    args = argparse.Namespace(archive_sha256=archive_id, dependencies=root, local_edits=False)
                    row = {"release": {"version": "1.0.0"}}
                    inputs = json.loads(lock.read_bytes())
                    host = inputs["components"]["1sell-storefront"]["commit"]
                    sources = {"1sell-storefront": (root, "1sell-storefront-" + host)}
                    with (patch.object(installer, "studio_archive", return_value=(root, row, {})),
                          patch.object(installer, "sources", return_value=sources) as fetch,
                          patch.object(installer, "unpack"), patch.object(package, "build"),
                          patch.object(package, "runtime_digest", return_value="b"*64)):
                        installer.studio_build(cfg, root, args)
                        fetch.assert_called_once_with(inputs)
                        files = (root / "builds" / archive_id).glob("*/build.json")
                        saved, = [v for file in files if (v := json.loads(file.read_bytes()))["build_id"] == cfg["BUILD_ID"]]
                        self.assertEqual(saved["manifest_sha256"], checksum)
                        sources["1sell-storefront"] = (root, "1sell-storefront-" + "0"*40)
                        with self.assertRaisesRegex(installer.Failure, "pinned storefront"):
                            installer.studio_build(cfg, root, args)
                    inputs["components"]["1sell-admin"]["sha256"] = "0"*64
                    installer.write(lock, inputs)
                    self.assertFalse(installer.studio_build_supported(cfg))
                    with self.assertRaises(installer.Failure):
                        installer.studio_build_matches(cfg, saved)

    def test_edited_current_release_rejected_before_fetch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(installer, "LOCK", Path(tmp) / "versions.json"):
            installer.LOCK.write_bytes((ROOT / "versions.json").read_bytes() + b" ")
            with patch.object(installer.urllib.request, "urlopen") as fetch, self.assertRaises(installer.Failure):
                installer.sources()
            fetch.assert_not_called()

    def test_paid_artifacts_must_be_deferred_javascript(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work)
            package.materialize(output, {
                "build-manifest.json": b'{"pages":{"/_app":["static/common.js"],"/":["static/home.js"]}}',
                "static/common.js": b"ordinary entry", "static/home.js": b"ordinary page",
                "static/studio.js": b"data-studio-sheet and --studio-paper",
            })
            package.check_deferred_chunks(output)
            (output / "static/common.js").write_bytes(b"studio-hero")
            with self.assertRaises(package.Invalid):
                package.check_deferred_chunks(output)
            (output / "static/common.js").write_bytes(b"ordinary entry")
            (output / "static/studio.css").write_bytes(b":root{--studio-paper:white}")
            with self.assertRaises(package.Invalid):
                package.check_deferred_chunks(output)

    def test_failed_switch_restores_previous_or_stops_paid_services(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            cfg = {"fixture": True}
            marker = root / "active.json"
            old, new = {"runtime": "old"}, {"runtime": "new"}
            installer.write(marker, old)
            with (patch.object(installer, "studio_override", return_value=True),
                  patch.object(installer, "start", side_effect=[RuntimeError("failed candidate"), None])):
                with self.assertRaises(RuntimeError):
                    installer.studio_switch(cfg, root, new)
            self.assertEqual(json.loads(marker.read_bytes()), old)
            with (patch.object(installer, "studio_override", return_value=True),
                  patch.object(installer, "start", side_effect=[RuntimeError(), RuntimeError(), None])):
                with self.assertRaisesRegex(installer.Failure, "standard storefront is active"):
                    installer.studio_switch(cfg, root, new)
            self.assertFalse(marker.exists())
            installer.write(marker, old)
            with (patch.object(installer, "studio_override", return_value=True),
                  patch.object(installer, "start", side_effect=RuntimeError("failed storefront")),
                  patch.object(installer, "compose") as compose):
                with self.assertRaises(installer.Failure):
                    installer.studio_switch(cfg, root, new)
            self.assertFalse(marker.exists())
            compose.assert_called_once_with(cfg, "stop", "ingress", "storefront", "seller", "core", "worker", "beat")


if __name__ == "__main__":
    unittest.main()
