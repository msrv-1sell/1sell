"""Install a private 1sell instance from independently verified public sources."""

import argparse
import base64
import contextlib
import csv
import fcntl
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))
import studio_package
import studio_profile

HOME = ROOT / ".local"
STATE = HOME / "state.json"
OWNER = HOME / "owner.json"
TLS = HOME / "tls"
LOCK = ROOT / "versions.json"
COMPONENTS = ("1sell-core", "1sell-admin", "1sell-storefront")
SERVICES = ("postgres", "redis", "core", "worker", "beat", "storefront", "seller", "ingress")
FILES = ("state.json", "owner.json", "server.crt", "server.key", "versions.json",
         "database.dump", "media.tar", "redis.tar")
KEYS = ("PG_PASSWORD", "MIGRATION_PASSWORD", "RUNTIME_PASSWORD", "REDIS_PASSWORD",
        "CURSOR_SECRET", "QUOTE_SECRET", "WEBHOOK_SECRET")
TEMPLATE_MODULE = "src.core.services.storefront_entitlements"
TEMPLATE_MOUNT = "/run/1sell-storefront"
TEMPLATE_LIMIT = 16 * 1024
BEFORE_EVIDENCE = "0084_seller_legal_receipts"
WITH_EVIDENCE = "0085_paid_legal_evidence"
WITH_CHECKOUT = "0086_on_prem_manual_payments"
PREVIOUS_SCHEMA = "0093_yookassa_refund_receipts"
CURRENT_SCHEMA = "0100_checkout_refunds"
MIGRATOR = "MIGRATOR_BUILD_ID"
PREVIOUS_MANIFEST = "ab647b735a22ac0174eec0209a585eff58d7ffe34ff409670914ec7797664692"
CURRENT_MANIFEST = "e355c735f1cd8af540b3a7c62baef2de4afc52d504a838e4a2b40f204b20b868"
SCHEMA = "INSTALLER_SCHEMA"
# Previous installers reject unknown state fields. Never drop this marker while
# an installation needs the newer checkout checks, even on a legacy upgrade.
CHECKOUT = "CHECKOUT_FORMAT"
MANUAL = "manual-v2"
UNFILTERED = "manual-v1"
RESERVING = (UNFILTERED, MANUAL)
# The previous, compatible manual build predates Core's direct-write filter.
RC4_MANIFEST = "0a05f78274e01706f231623175f0b442aafc4e81077ccf1de01a1c177cfb77e9"
# rc.5 and rc.6 have the same filtered Core and storefront on schema 0086.
RC5_MANIFEST = "94afa50eb9d593b4e5dd7144b80c568893998831eae95969378b7d44754a084b"
RC6_MANIFEST = "0a777cd2f2e2a475bc1a803066595949ce11b440b2b689adb2fa8886a21d0842"
LEGACY = "legacy-v1"


class Failure(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Failure(message)


def info(message):
    print(message, file=sys.stderr, flush=True)


def directory(path):
    path.mkdir(exist_ok=True, mode=0o700)
    require(not path.is_symlink() and path.is_dir()
            and path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
            f"Use an owner-only directory (0700) for {path.name}.")
    return path


def private(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o077 == 0, f"Missing or unsafe private file: {path.name}.")
    return path


def write(path, data, mode=0o600):
    if isinstance(data, dict):
        data = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        os.fchmod(out.fileno(), mode)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_lock(raw, approved):
    checksum = hashlib.sha256(raw).hexdigest()
    require(checksum in approved, "Unrecognized release manifest.")
    return checksum, json.loads(raw)


def sources(lock=None):
    if lock is None:
        _, lock = verified_lock(LOCK.read_bytes(), {CURRENT_MANIFEST})
    require(set(lock["components"]) == set(COMPONENTS), "Unexpected source list.")
    cache = directory(HOME / "cache")
    result = {}
    for name in COMPONENTS:
        item = lock["components"][name]
        sha = item["commit"]
        require(re.fullmatch("[0-9a-f]{40}", sha), "Invalid component commit.")
        archive = cache / f"{name}-{sha}.tar.gz"
        if not archive.exists():
            url = f"https://codeload.github.com/msrv-1sell/{name}/tar.gz/{sha}"
            with urllib.request.urlopen(url, timeout=90) as response:
                require(response.geturl() == url, "Unexpected source redirect.")
                data = response.read(64 * 1024 * 1024)
            require(hashlib.sha256(data).hexdigest() == item["sha256"],
                    f"Download checksum failed for {name}.")
            write(archive, data)
        require(digest(private(archive)) == item["sha256"],
                f"Bad cached archive for {name}. Remove the damaged file and retry.")
        info(f"Verified {name} {sha}")
        result[name] = (archive, f"{name}-{sha}")
    return result


def unpack(archive, prefix, context):
    # No links, devices, parent traversals or local checkout files in the build.
    with tarfile.open(archive, "r:gz") as src:
        for member in src:
            path = Path(member.name)
            require(path.parts and path.parts[0] == prefix and ".." not in path.parts
                    and (member.isdir() or member.isfile()), "Unsafe source member.")
            if member.isdir():
                continue
            target = context.joinpath(*path.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                shutil.copyfileobj(src.extractfile(member), out)
            target.chmod(0o755 if member.mode & 0o111 else 0o644)


def validate(cfg):
    require(CHECKOUT not in cfg or cfg[CHECKOUT] in (LEGACY, *RESERVING), "Unknown checkout format.")
    require(SCHEMA not in cfg or (cfg[SCHEMA] in (PREVIOUS_SCHEMA, CURRENT_SCHEMA) and cfg.get(CHECKOUT) == MANUAL),
            "Unknown installer schema or incompatible checkout mode.")
    require(MIGRATOR not in cfg or (cfg.get(SCHEMA) == CURRENT_SCHEMA
            and re.fullmatch("[0-9a-f]{16}", cfg[MIGRATOR]) and cfg[MIGRATOR] != cfg["BUILD_ID"]),
            "Unexpected migration build.")
    require(set(cfg) - {CHECKOUT, SCHEMA, MIGRATOR} == set(KEYS) | {"BIND_ADDRESS", "PROJECT", "STORE_PORT", "SELLER_PORT", "TLS_MODE",
            "STORE_HOST", "SELLER_HOST", "BUILD_ID", "DATA_ID", "PROVIDER_KEY"}
            and cfg["TLS_MODE"] in ("local", "provided"), "Unexpected settings.")

    require(re.fullmatch("[a-z0-9][a-z0-9_-]{0,38}", cfg["PROJECT"]), "Invalid COMPOSE_PROJECT_NAME.")
    for key in ("DATA_ID", "BUILD_ID"):
        require(re.fullmatch("[0-9a-f]{16}", cfg[key]), "Invalid local instance ID.")
    for key in KEYS:
        require(re.fullmatch("[a-f0-9]{64}", cfg[key]), "Invalid service credentials.")
    require(re.fullmatch("[a-zA-Z0-9_-]{43}", cfg["PROVIDER_KEY"]), "Invalid provider key.")
    bind = ipaddress.IPv4Address(cfg["BIND_ADDRESS"])
    require(cfg["STORE_PORT"] != cfg["SELLER_PORT"], "Use different published ports.")
    for site in ("STORE", "SELLER"):
        port, host = cfg[site + "_PORT"], cfg[site + "_HOST"]
        require(re.fullmatch("[1-9][0-9]{0,4}", port) and int(port) <= 65535, "Invalid port.")
        require(len(host) <= 253 and all(re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in host.split(".")), "Invalid site name. Use lowercase DNS names.")
        if not bind.is_loopback or host != "localhost":
            require("." in host and not host.split(".")[-1].isdigit()
                    and cfg["STORE_HOST"] != cfg["SELLER_HOST"] and cfg["TLS_MODE"] == "provided",
                    "Provide distinct DNS names and a certificate for both sites.")
    return cfg


def initial():
    cfg = {key: secrets.token_hex(32) for key in KEYS}
    cfg.update(PROJECT=os.getenv("COMPOSE_PROJECT_NAME", "onesell-" + secrets.token_hex(4)),
               DATA_ID=secrets.token_hex(8), BUILD_ID=secrets.token_hex(8),
               PROVIDER_KEY=secrets.token_urlsafe(32),
               STORE_HOST=os.getenv("STORE_HOST", "localhost"),
               SELLER_HOST=os.getenv("SELLER_HOST", "localhost"),
               STORE_PORT=os.getenv("STORE_PORT", "8443"), SELLER_PORT=os.getenv("SELLER_PORT", "9443"),
               BIND_ADDRESS=os.getenv("BIND_ADDRESS", "127.0.0.1"),
               TLS_MODE="provided" if os.getenv("TLS_CERT_FILE") or os.getenv("TLS_KEY_FILE") else "local")
    return validate(cfg)


def tls_context(cfg, folder=TLS):
    cert, key = private(folder / "server.crt"), private(folder / "server.key")
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key, password=b"")
    client = ssl.create_default_context(cafile=str(cert) if cfg["TLS_MODE"] == "local" else None)
    # Real SNI, chain, hostname and date validation before publishing any port.
    for host in (cfg["STORE_HOST"], cfg["SELLER_HOST"]):
        incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
        a = client.wrap_bio(incoming, outgoing, server_hostname=host)
        b = server.wrap_bio(outgoing, incoming, server_side=True)
        for _ in range(8):
            try:
                a.do_handshake()
                break
            except ssl.SSLWantReadError:
                with contextlib.suppress(ssl.SSLWantReadError):
                    b.do_handshake()
        else:
            raise Failure("TLS handshake failed.")
    return client


def configure_tls(cfg, folder):
    directory(folder)
    if cfg["TLS_MODE"] == "provided":
        for env, name in (("TLS_CERT_FILE", "server.crt"), ("TLS_KEY_FILE", "server.key")):
            require(os.getenv(env), "Set TLS_CERT_FILE and TLS_KEY_FILE together.")
            write(folder / name, Path(os.environ[env]).read_bytes())
    else:
        subprocess.run(["openssl", "req", "-newkey", "rsa:3072", "-x509", "-nodes", "-days", "90",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                        "-keyout", folder / "server.key", "-out", folder / "server.crt"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tls_context(cfg, folder)


def release(cfg):
    return HOME / "releases" / cfg["BUILD_ID"]


def migration_build(cfg):
    # Application rollback never changes the database head or backup version.
    if MIGRATOR not in cfg:
        return cfg
    newer = dict(cfg)
    newer["BUILD_ID"] = newer.pop(MIGRATOR)
    require(newer[SCHEMA] == CURRENT_SCHEMA
            and digest(private(release(newer) / "versions.json")) == CURRENT_MANIFEST
            and private(release(newer) / "schema").read_text() == CURRENT_SCHEMA,
            "Missing compatible migration build.")
    return newer


def check_manual_build(cfg):
    mode = cfg.get(CHECKOUT)
    if mode in RESERVING:
        allowed = {RC4_MANIFEST} if mode == UNFILTERED else {RC5_MANIFEST, RC6_MANIFEST, digest(LOCK)}
        if MIGRATOR in cfg:
            migration_build(cfg)
            allowed = {PREVIOUS_MANIFEST}
        elif cfg.get(SCHEMA) == PREVIOUS_SCHEMA:
            allowed = {PREVIOUS_MANIFEST}
        elif SCHEMA in cfg:
            allowed = {CURRENT_MANIFEST}
        require(digest(private(release(cfg) / "versions.json")) in allowed,
                "Unrecognized manual checkout build. Use the matching installer.")


def checkout_environment(cfg):
    root = release(cfg)
    mode = cfg.get(CHECKOUT)
    marker = root / "checkout.mode"
    key = root / "checkout.key"
    uses_checkout = "INSTALLER_CHECKOUT_MODE" in private(root / "compose.yaml").read_text()
    if mode is None:
        require(not uses_checkout and not os.path.lexists(marker) and not os.path.lexists(key),
                "Missing checkout format. Recover the installation settings.")
        return {}
    require(uses_checkout and mode in (LEGACY, *RESERVING) and private(marker).read_text() == mode,
            "The checkout format does not match the installed build.")
    if mode == LEGACY:
        require(not os.path.lexists(key), "Unexpected checkout key for a legacy build.")
        return {"INSTALLER_CHECKOUT_MODE": "0"}
    check_manual_build(cfg)
    secret = private(key).read_bytes()
    require(re.fullmatch(b"[0-9a-f]{64}", secret), "Invalid private checkout key.")
    return {"INSTALLER_CHECKOUT_MODE": "1", "INSTALLER_CHECKOUT_SECRET": secret.decode("ascii")}


def docker(*args, env=None, data=None, out=None, capture=False, interactive=False, template_diagnostics=False):
    """Keep deployment logs local. Never forward a dump, config or password to stderr."""
    if interactive:
        return subprocess.run(["docker", *args], env=env, check=False).returncode
    result = subprocess.run(["docker", *args], env=env,
                            stdin=data if data is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE if capture else out or subprocess.DEVNULL,
                            stderr=subprocess.PIPE if template_diagnostics else subprocess.DEVNULL)
    if result.returncode and template_diagnostics:
        detail = result.stderr.lower()
        reasons = {
            b"no such image": "IMAGE",
            b"invalid mount": "MOUNT",
            b"oci runtime create failed": "CONTAINER_START",
            b"permission denied": "ACCESS",
            b"unsafe entitlement": "ACCESS",
            b"must own the entitlement": "ACCESS",
            b"rsa public key": "KEY",
            b"no module named": "CORE_MODULE",
        }
        reason = next((name for pattern, name in reasons.items() if pattern in detail),
                      "DOCKER" if result.returncode == 125 else "CORE")
        raise Failure(f"TEMPLATE_COMMAND_{reason}")
    require(result.returncode == 0, "Docker operation failed. Check the last stage and service status locally.")
    if capture:
        return result.stdout.decode().strip()


def compose(cfg, *args, studio_candidate=None, **kwargs):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("COMPOSE_", "INSTALLER_CHECKOUT_", "ON_PREM_CHECKOUT_", "STUDIO_RELEASE_", "STUDIO_DESIGN_", "STUDIO_PRO_"))}
    env.update(cfg, COMPOSE_PARALLEL_LIMIT="1", **checkout_environment(cfg))
    files = ["-f", release(cfg) / "compose.yaml"]
    if extra := template_override(cfg):
        files.extend(("-f", extra))
    if extra := (studio_candidate or studio_override(cfg)):
        files.extend(("-f", extra))
    return docker("compose", "--env-file", "/dev/null", "-p", cfg["PROJECT"],
                  *files, *args, env=env, **kwargs)


def template_root():
    return HOME / "storefront-entitlements"


def studio_root():
    return HOME / "studio-pro"


def studio_release(cfg):
    folder = release(cfg)
    check_manual_build(cfg)
    checksum, lock = verified_lock(private(folder / "versions.json").read_bytes(),
                                    {PREVIOUS_MANIFEST, CURRENT_MANIFEST})
    core = folder / "1sell-core/src/core/services/studio_release_onprem.py"
    require(core.is_file() and not core.is_symlink() and digest(core) == studio_package.OWNER_CHECK_SHA256,
            "The installed Core does not support this owner check.")
    return checksum, lock


def studio_build_supported(cfg):
    try:
        studio_release(cfg)
        return True
    except (Failure, OSError, TypeError, ValueError, KeyError):
        return False


def studio_build_matches(cfg, state):
    checksum, _ = studio_release(cfg)
    return state.get("manifest_sha256") == checksum


def studio_state(root):
    path = root / "active.json"
    return studio_package.json_object(private(path).read_bytes()) if os.path.lexists(path) else None


def studio_override(cfg):
    root = studio_root()
    if not os.path.lexists(root / "active.json"):
        return None
    try:
        directory(root)
        state = studio_state(root)
        if state is None or state["build_id"] != cfg["BUILD_ID"] or not studio_build_matches(cfg, state):
            return None
        require(not (template_root() / "enabled").is_file(), "The offline template is already enabled.")
        require(re.fullmatch(studio_package.DIGEST, state["archive"]) and re.fullmatch(r"[0-9a-f]{16}", state["runtime"]),
                "Invalid Studio runtime selection.")
        config = studio_profile.settings(state["settings"], installation_identity()["installation_id"])
        version = state["version"]
        require(re.fullmatch(studio_package.VERSION, version), "Invalid Studio version.")
        runtime = root / "builds" / state["archive"] / state["runtime"] / "runtime"
        saved = studio_package.json_object(private(runtime.parent / "build.json").read_bytes())
        require(saved == {key: value for key, value in state.items() if key not in ("settings", "credentials")},
                "Studio activation and build records differ.")
        require(state["inventory"] == studio_package.runtime_digest(runtime), "Studio runtime checksum mismatch.")
        override = studio_profile.override(config, Path(state["credentials"]), version, runtime)
        path = release(cfg) / "studio.compose.json"
        # Compose interpolates $ even in JSON. Do not retain a generated override in a backup.
        write(path, override)
        return path
    except (Failure, OSError, TypeError, ValueError, KeyError):
        info("Studio Pro profile disabled. Check the local operator settings.")
        return None


def studio_archive(root, identifier):
    require(re.fullmatch(studio_package.DIGEST, identifier), "Use the Studio archive SHA-256 printed at import.")
    folder = root / "packages" / identifier
    require(folder.is_dir() and not folder.is_symlink(), "Import the Studio archive first.")
    directory(folder)
    pin = studio_package.json_object(private(folder / "pin.json").read_bytes())
    raw = studio_package.read(private(folder / "package.tgz"))
    require(studio_package.hash_bytes(raw) == identifier == pin["release"]["sha256"], "Stored Studio archive checksum mismatch.")
    return folder, pin, raw


def studio_import(root, args):
    raw, pin = studio_package.verified(args.archive, args.pin, args.pin_sha256, args.release, args.release_sha256)
    row = pin["release"]
    files, _ = studio_package.unpack(raw, row["version"].removeprefix("v"))
    parent = directory(root / "packages")
    target = parent / row["sha256"]
    if os.path.lexists(target):
        _, previous, original = studio_archive(root, row["sha256"])
        require(previous == pin and raw == original, "Studio import differs from the accepted original.")
    else:
        with tempfile.TemporaryDirectory(dir=root) as work:
            ready = directory(Path(work) / "verified")
            write(ready / "package.tgz", raw, mode=0o400)
            write(ready / "pin.json", pin, mode=0o400)
            studio_package.materialize(ready / "edit", files)
            ready.rename(target)
            sync_directory(parent)
    print(json.dumps({"archive_sha256": row["sha256"], "version": row["version"].removeprefix("v"), "status": "imported"}))


def studio_build(cfg, root, args):
    manifest, lock = studio_release(cfg)
    package, pin, raw = studio_archive(root, args.archive_sha256)
    version = pin["release"]["version"].removeprefix("v")
    parent = directory(directory(root / "builds") / args.archive_sha256)
    identifier = secrets.token_hex(8)
    with tempfile.TemporaryDirectory(dir=root) as work:
        app = directory(Path(work) / "storefront")
        archive, prefix = sources(lock)["1sell-storefront"]
        require(prefix == "1sell-storefront-" + lock["components"]["1sell-storefront"]["commit"], "Studio requires the pinned storefront source.")
        unpack(archive, prefix, app)
        ready = directory(Path(work) / "ready")
        studio_package.build(ready, app, args.dependencies, raw, version, package / "edit" if args.local_edits else None)
        require(studio_release(cfg)[0] == manifest, "Changed Studio release manifest.")
        write(ready / "build.json", {"build_id": cfg["BUILD_ID"], "archive": args.archive_sha256,
                                    "manifest_sha256": manifest,
                                    "runtime": identifier, "version": version, "edited": args.local_edits,
                                    "inventory": studio_package.runtime_digest(ready / "runtime")})
        ready.rename(parent / identifier)
        sync_directory(parent)
    print(json.dumps({"runtime": identifier, "version": version, "edited": args.local_edits}))


def studio_activate(cfg, root, args):
    require(re.fullmatch(r"[0-9a-f]{16}", args.runtime), "Invalid Studio runtime ID.")
    _, pin, _ = studio_archive(root, args.archive_sha256)
    require(not (template_root() / "enabled").is_file(), "Suspend the offline template before enabling Studio Pro.")
    raw_config = studio_package.read(private(args.config), studio_profile.CONFIG_BYTES)
    config = studio_profile.settings(studio_package.json_object(raw_config),
                                     installation_identity()["installation_id"])
    candidate = root / "builds" / args.archive_sha256 / args.runtime
    state = studio_package.json_object(private(candidate / "build.json").read_bytes())
    row = pin["release"]
    require(studio_build_matches(cfg, state) and state["build_id"] == cfg["BUILD_ID"] and state["archive"] == args.archive_sha256
            and state["runtime"] == args.runtime and state["version"] == row["version"].removeprefix("v"),
            "Build Studio for this installation and release first.")
    require(state["inventory"] == studio_package.runtime_digest(candidate / "runtime"), "Studio runtime checksum mismatch.")
    override = studio_profile.override(config, args.credentials, state["version"], candidate / "runtime")
    state.update(settings=config, credentials=str(args.credentials))
    with tempfile.TemporaryDirectory(dir=root) as work:
        overlay_file = Path(work) / "studio.compose.json"
        write(overlay_file, override)
        with tempfile.TemporaryFile(dir=root) as input:
            input.write(json.dumps([row, pin["publisher_id"], config["stores"]]).encode())
            input.seek(0)
            compose(cfg, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "core",
                    "-IB", "-c", studio_profile.CHECK, data=input, studio_candidate=overlay_file)
    studio_switch(cfg, root, state)
    info("Studio profile active. Confirm ownership separately for each registered store in the dashboard.")


def studio_stop_after_failure(cfg, marker):
    marker.unlink(missing_ok=True)
    sync_directory(marker.parent)
    try:
        compose(cfg, "stop", "ingress", "storefront", "seller", "core", "worker", "beat")
    except Failure:
        raise Failure("Could not stop the Studio services. Check local service status before reopening access.") from None
    raise Failure("Could not restore the previous storefront services. Run the standard installer to resume.")


def studio_switch(cfg, root, state):
    old = studio_state(root)
    marker = root / "active.json"
    write(marker, state)
    try:
        require(studio_override(cfg), "Cannot prepare the private Studio configuration.")
        start(cfg)
    except BaseException:
        if old is None:
            marker.unlink(missing_ok=True)
        else:
            write(marker, old)
        try:
            start(cfg)
        except Exception:
            if old is not None:
                marker.unlink(missing_ok=True)
                sync_directory(root)
                try:
                    start(cfg)
                except Exception:
                    studio_stop_after_failure(cfg, marker)
                raise Failure("The previous Studio runtime could not resume. The standard storefront is active.") from None
            studio_stop_after_failure(cfg, marker)
        raise


def studio_suspend(cfg):
    root = studio_root()
    marker = root / "active.json"
    if os.path.lexists(root):
        directory(root)
        marker.unlink(missing_ok=True)
        sync_directory(root)
    try:
        start(cfg)
    except Exception:
        if root.exists():
            studio_stop_after_failure(cfg, marker)
        raise
    info("Standard storefront active. Studio originals and edits are retained.")


def studio_registration(cfg, root, args):
    identity = installation_identity(create=True)["installation_id"]
    folder = root / "registration"
    helper = ROOT / "deploy/studio_register.py"
    command = ["run", "--rm", "--network", "none", "--pull", "never", "--read-only", "--user", "0:0",
               "--cap-drop", "ALL", "--cap-add", "CHOWN", "--cap-add", "DAC_OVERRIDE",
               "--security-opt", "no-new-privileges", "--entrypoint", "python",
               "--mount", template_bind(helper, "/studio_register.py", True)]
    image = f"{cfg['PROJECT']}-core:{cfg['BUILD_ID']}"
    if args.studio_action == "register":
        if not os.path.lexists(folder):
            with tempfile.TemporaryDirectory(dir=root) as work:
                path = directory(Path(work) / "registration")
                directory(path / "credentials")
                docker(*command, "--mount", template_bind(path, "/work"), image,
                       "-IB", "/studio_register.py", "register", identity)
                write(path / "identity", identity.encode())
                path.rename(folder)
                sync_directory(root)
        require(private(directory(folder) / "identity").read_text() == identity, "Studio registration identity changed.")
        print(json.dumps({"installation_id": identity, "csr": str(folder / "client.csr")}))
        return
    require(os.path.lexists(folder) and private(directory(folder) / "identity").read_text() == identity,
            "Create the local Studio registration first.")
    require(args.reply.resolve(strict=True) == args.reply and args.reply.is_dir(),
            "Use an absolute directory for the Studio operator reply.")
    names = {"publisher.pem", "pins.json", "ca.pem", "client.pem"}
    require({item.name for item in args.reply.iterdir()} == names, "Unexpected or missing Studio registration reply files.")
    with tempfile.TemporaryDirectory(dir=root) as work:
        stage = directory(Path(work) / "reply")
        for name in sorted(names):
            write(stage / name, studio_package.read(args.reply / name, 128 * 1024))
        operation = [*command, "--mount", template_bind(folder, "/work", args.stage),
                     "--mount", template_bind(stage, "/reply", True)]
        if args.stage:
            staged = directory(Path(work) / "credentials")
            docker(*operation, "--mount", template_bind(staged, "/stage"), image,
                   "-IB", "/studio_register.py", "provision", "--stage")
            tuple(studio_profile.credential_paths(staged))
            rotations = directory(root / "rotations")
            credentials = rotations / secrets.token_hex(16)
            sync_directory(staged)
            staged.rename(credentials)
            sync_directory(rotations)
            sync_directory(root)
        else:
            docker(*operation, image, "-IB", "/studio_register.py", "provision")
            credentials = folder / "credentials"
            tuple(studio_profile.credential_paths(credentials))
    print(json.dumps({"credentials": str(credentials), "status": "staged" if args.stage else "provisioned"}))


def manage_studio(cfg, args):
    root = studio_root()
    if args.studio_action == "status":
        print(json.dumps({"enabled": bool(studio_override(cfg)), "supported": studio_build_supported(cfg)}))
        return
    if args.studio_action == "suspend":
        return studio_suspend(cfg)
    require(studio_build_supported(cfg), "Install the matching Core, dashboard and storefront before enabling Studio Pro.")
    directory(root)
    if args.studio_action in {"register", "provision"}:
        return studio_registration(cfg, root, args)
    if args.studio_action == "import":
        return studio_import(root, args)
    if args.studio_action == "build":
        return studio_build(cfg, root, args)
    return studio_activate(cfg, root, args)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_installation_identity(identity):
    write(HOME / "installation-identity.json", identity)
    sync_directory(HOME)


def installation_identity(create=False):
    path = HOME / "installation-identity.json"
    if not os.path.lexists(path):
        require(create and not os.path.lexists(template_root())
                and not any(os.path.lexists(studio_root() / name) for name in ("registration", "active.json")),
                "The installation identity is missing. Recover the current operator state.")
        identity = {"installation_id": str(uuid.uuid4()), "storefront_initialized": False}
        save_installation_identity(identity)
        return identity
    identity = json.loads(private(path).read_bytes())
    require(isinstance(identity, dict) and set(identity) == {"installation_id", "storefront_initialized"}
            and isinstance(identity["installation_id"], str) and type(identity["storefront_initialized"]) is bool,
            "Invalid installation identity.")
    identifier = uuid.UUID(identity["installation_id"])
    require(identifier.version == 4 and str(identifier) == identity["installation_id"], "Invalid installation UUID.")
    return identity


def supports_templates(cfg):
    module = Path(*TEMPLATE_MODULE.split(".")).with_suffix(".py")
    return (release(cfg) / "1sell-core" / module).is_file()


def bundled_template(cfg):
    cards = json.loads((release(cfg) / "1sell-core/src/core/data/storefronts.json").read_bytes())["items"]
    return next(card for card in cards if card["id"] == "studio-pro")


def template_directory(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o750, "Unsafe storefront template directory.")
    return info


def template_configuration(root):
    directory(root)
    trust = json.loads(private(root / "trust.json").read_bytes())
    require(isinstance(trust, dict) and set(trust) == {"installation_id", "publisher_id"}
            and all(isinstance(value, str) for value in trust.values())
            and trust["installation_id"] == installation_identity()["installation_id"]
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", trust["publisher_id"]),
            "Invalid storefront trust configuration.")
    template_directory(root / "inputs")
    template_directory(root / "ledger")
    return trust


def template_environment(trust, has_card):
    values = {
        "INTEGRATION_ACCESS_MODE": "on-prem",
        "STOREFRONT_ENTITLEMENTS_INSTALLATION_ID": trust["installation_id"],
        "STOREFRONT_ENTITLEMENTS_PUBLISHER_ID": trust["publisher_id"],
        "STOREFRONT_ENTITLEMENTS_PUBLIC_KEY_FILE": TEMPLATE_MOUNT + "/inputs/publisher.pem",
        "STOREFRONT_ENTITLEMENTS_STATE_DIR": TEMPLATE_MOUNT + "/ledger",
    }
    if has_card:
        values["STOREFRONT_ENTITLEMENTS_CARD_FILE"] = TEMPLATE_MOUNT + "/inputs/card.json"
    return values


def template_override(cfg):
    root = template_root()
    if not supports_templates(cfg) or not (root / "enabled").is_file():
        return None
    try:
        private(root / "enabled")
        trust = template_existing(root)
        paths = [root / name for name in ("inputs", "ledger")]
        groups = {str(template_directory(path).st_gid) for path in paths}
        override = {"services": {"core": {
            "environment": template_environment(trust, True),
            "group_add": sorted(groups),
            "volumes": [
                {"type": "bind", "source": str(path).replace("$", "$$"), "target": TEMPLATE_MOUNT + "/" + path.name,
                 "read_only": True, "bind": {"create_host_path": False}} for path in paths
            ],
        }}}
        path = release(cfg) / "storefront-entitlements.compose.json"
        write(path, override)
        return path
    except (Failure, OSError, TypeError, ValueError):
        info("Storefront templates disabled. Check the operator state before resuming.")
        return None


def template_input(path, limit=TEMPLATE_LIMIT):
    if path == "-":
        data = sys.stdin.buffer.read(limit + 2)
    else:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Use a regular storefront input file.")
            data = stream.read(limit + 2)
    require(0 < len(data.removesuffix(b"\n")) <= limit, "Invalid storefront input size.")
    return data


def template_bind(path, target, read_only=False):
    row = ["type=bind", "source=" + str(path), "target=" + target]
    if read_only:
        row.append("readonly")
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerow(row)
    return output.getvalue().removesuffix("\n")


def run_template_core(cfg, root, command, inputs=None, document=None):
    trust = template_configuration(root)
    inputs = inputs or root / "inputs"
    arguments = ["run", "--rm", "-i", "--network", "none", "--pull", "never", "--read-only",
                 "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                 "--user", f"{os.getuid()}:{template_directory(root / 'ledger').st_gid}",
                 "--mount", template_bind(inputs, TEMPLATE_MOUNT + "/inputs", True),
                 "--mount", template_bind(root / "ledger", TEMPLATE_MOUNT + "/ledger")]
    for key, value in template_environment(trust, (inputs / "card.json").is_file()).items():
        arguments.extend(("--env", f"{key}={value}"))
    try:
        with tempfile.TemporaryFile(dir=HOME) as stream:
            if document is not None:
                stream.write(document)
                stream.seek(0)
            reply = docker(*arguments, "--entrypoint", "python",
                           f"{cfg['PROJECT']}-core:{cfg['BUILD_ID']}", "-B", "-m", TEMPLATE_MODULE, command,
                           data=stream, capture=True, template_diagnostics=True)
        status = json.loads(reply)["status"]
        require(status in ("initialized", "unchanged", "imported"), "Unexpected storefront command result.")
        return status
    except (ValueError, TypeError, KeyError):
        raise Failure("TEMPLATE_COMMAND_RESPONSE") from None


def template_existing(root):
    require(installation_identity()["storefront_initialized"], "Initialize storefront templates first.")
    require(root.is_dir() and not root.is_symlink(), "Initialize storefront templates first.")
    trust = template_configuration(root)
    ledger = root / "ledger"
    require(all((ledger / name).is_file() and not (ledger / name).is_symlink()
                for name in (".initialized", "state.json")), "The current operator ledger is missing.")
    return trust


def set_template_enabled(root, enabled):
    path = root / "enabled"
    if enabled:
        write(path, b"enabled\n")
    else:
        path.unlink(missing_ok=True)
    sync_directory(root)


def template_notice(action):
    """Keep operator guidance separate from the signed input and machine-readable result."""
    language = os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG") or ""
    if re.match(r"^ru(?:$|[_.@-])", language, re.IGNORECASE):
        effect = {
            "init": "Установка будет доверять ключу этого издателя. Сверьте его отпечаток.",
            "import": "Отзыв окончателен для указанного права. Не откладывайте его применение.",
            "replace": "Замена общей карточки может отключить прежнюю версию и у других магазинов этой установки.",
            "suspend": "Показ платного шаблона приостанавливается для всей установки.",
            "resume": "Включается проверка по текущему журналу. Она не продлевает права.",
            "restore": "Восстановление заменит данные магазина данными копии и приостановит настроенные платные шаблоны.",
        }[action]
        kept = ("Изменения после создания копии не восстановятся. Права из неё не переносятся."
                if action == "restore" else "Товары, заказы, настройки и история публикаций сохраняются.")
        return (
            f"Внимание! {effect}\n{kept}\n"
            "При смене версии, приостановке, отзыве или истечении права вместо платной компоновки "
            "может появиться стандартная.\n"
            "Сторонние данные могут не перенестись. Перед плановым изменением выполните ./install.sh backup "
            "и отдельно сохраните эти данные, файл идентификатора установки и текущий журнал прав. "
            "См. docs/storefront-templates.ru.md."
        )
    effect = {
        "init": "This installation will trust the publisher's key. Verify its fingerprint.",
        "import": "Revocation is permanent for the affected entitlement. Apply it without delay.",
        "replace": "Replacing the shared card can disable the previous version for other stores on this installation.",
        "suspend": "This suspends the paid layout for the entire installation.",
        "resume": "This enables checks against the current ledger without renewing any rights.",
        "restore": "Restore replaces store data with the backup and suspends locally configured paid templates.",
    }[action]
    kept = ("Changes since the backup will be lost. Entitlements do not transfer."
            if action == "restore" else "Products, orders, settings and publication history are kept.")
    return (
        f"Warning! {effect}\n{kept}\n"
        "A version change, suspension, revocation or expiry can replace the paid layout with the standard layout.\n"
        "Third-party data may not transfer. Before planned changes, run ./install.sh backup and separately "
        "save that data, the installation identity file and the current entitlement ledger. "
        "See docs/storefront-templates.md."
    )


def warn_template_change(action):
    # A closed diagnostics pipe must not prevent a signed revocation from taking effect.
    if sys.stderr is not None:
        with contextlib.suppress(OSError, ValueError):
            info(template_notice(action))


def manage_template(cfg, args):
    if args.template_action not in {"identity", "suspend"}:
        require(not studio_override(cfg), "Suspend Studio Pro before enabling offline storefront templates.")
    root = template_root()
    command = args.template_action
    if command != "identity":
        require(supports_templates(cfg), "This Core build does not support storefront entitlements.")
        warn_template_change("replace" if command == "import" and args.card else command)
    if command == "init":
        identity = installation_identity(create=True)
        require(not identity["storefront_initialized"], "This installation already used storefront entitlements. Keep its current ledger.")
        require(not os.path.lexists(root), "Storefront trust already exists. Keep its installation ID and ledger.")
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", args.publisher_id), "Invalid publisher ID.")
        key = template_input(args.public_key)
        require(re.fullmatch(rb"-----BEGIN (RSA )?PUBLIC KEY-----\r?\n[A-Za-z0-9+/=\r\n]+"
                             rb"-----END (RSA )?PUBLIC KEY-----\r?\n?", key), "Provide an RSA public key in PEM format.")
        with tempfile.TemporaryDirectory(dir=HOME) as temp:
            draft = directory(Path(temp) / "trust")
            for name in ("inputs", "ledger"):
                (draft / name).mkdir(mode=0o700)
                (draft / name).chmod(0o750)
            trust = {"installation_id": identity["installation_id"], "publisher_id": args.publisher_id}
            write(draft / "trust.json", trust)
            write(draft / "inputs/publisher.pem", key, 0o640)
            write(draft / "inputs/card.json", bundled_template(cfg), 0o640)
            run_template_core(cfg, draft, "init")
            os.replace(draft, root)
        save_installation_identity({**identity, "storefront_initialized": True})
        set_template_enabled(root, True)
        start(cfg)
        print(json.dumps(trust))
        return
    if command == "suspend":
        require(root.is_dir() and not root.is_symlink(), "Initialize storefront templates first.")
        directory(root)
        set_template_enabled(root, False)
        start(cfg)
        return
    trust = template_existing(root)
    enabled = (root / "enabled").is_file()
    if command == "identity":
        print(json.dumps({**trust, "enabled": enabled and supports_templates(cfg)}))
    elif command == "resume":
        set_template_enabled(root, True)
        start(cfg)
    else:
        document = template_input(args.document)
        if args.card:
            card = template_input(args.card)
            # A staged card can only be installed with a matching, signed active document.
            try:
                encoded = document.strip().split(b".")[1]
                claim = json.loads(base64.b64decode(encoded + b"=" * (-len(encoded) % 4), altchars=b"-_", validate=True))
                require(claim["status"] == "active", "A replacement card requires an active entitlement.")
            except (ValueError, TypeError, IndexError, KeyError, RecursionError):
                raise Failure("Invalid storefront entitlement for the replacement card.") from None
            with tempfile.TemporaryDirectory(dir=HOME) as temp:
                staged = Path(temp)
                write(staged / "publisher.pem", template_input(root / "inputs/publisher.pem"))
                write(staged / "card.json", card)
                status = run_template_core(cfg, root, "import", inputs=staged, document=document)
            current = root / "inputs/card.json"
            write(current, card, 0o640)
        else:
            status = run_template_core(cfg, root, "import", document=document)
        print(json.dumps({"status": status}))


def empty_project(cfg):
    for kind in (("ps", "-aq"), ("volume", "ls", "-q"), ("network", "ls", "-q")):
        existing = docker(*kind, "--filter", "label=com.docker.compose.project=" + cfg["PROJECT"],
                          capture=True)
        require(not existing, "Compose project already exists. Use a separate COMPOSE_PROJECT_NAME.")


def volumes(cfg):
    known = set(docker("volume", "ls", "--format", "{{.Name}}", capture=True).splitlines())
    names = {f"{cfg['PROJECT']}_{cfg['DATA_ID']}_{v}" for v in ("postgres", "media", "redis")}
    return len(names & known)


def prepare(cfg, build=True):
    directory(HOME / "releases")
    target = directory(release(cfg))
    require(cfg.get(CHECKOUT) in (MANUAL, LEGACY), "Missing checkout mode for the new build.")
    write(target / "checkout.mode", cfg[CHECKOUT].encode())
    if cfg[CHECKOUT] == MANUAL:
        write(target / "checkout.key", secrets.token_hex(32).encode())
    raw = LOCK.read_bytes()
    _, lock = verified_lock(raw, {CURRENT_MANIFEST})
    write(target / "versions.json", raw)
    write(target / "compose.yaml", (ROOT / "compose.yaml").read_bytes())
    nginx = (ROOT / "deploy/nginx.conf").read_text()
    nginx = nginx.replace("__STORE_HOST__", cfg["STORE_HOST"]).replace("__SELLER_HOST__", cfg["SELLER_HOST"])
    write(target / "nginx.conf", nginx.encode())
    for name, (archive, prefix) in sources(lock).items():
        context = directory(target / name)
        unpack(archive, prefix, context)
        if name == "1sell-core":
            require((context / "alembic" / "versions" / f"{CURRENT_SCHEMA}.py").is_file(),
                    "The selected Core does not support this installer schema.")
            bootstrap = directory(context / "bootstrap")
            write(bootstrap / "owner.py", (ROOT / "bootstrap/owner.py").read_bytes())
        dockerfile = "Dockerfile.core" if name == "1sell-core" else "Dockerfile.next"
        write(context / "Dockerfile", (ROOT / "deploy" / dockerfile).read_bytes())
    info("Checking the Compose model.")
    compose(cfg, "config", "--quiet")
    if not build:
        return
    for service in ("core", "seller", "storefront"):
        info(f"Building {service}.")
        compose(cfg, "build", service)
    info("Checking dependencies.")
    compose(cfg, "pull", "--policy", "missing", "postgres", "redis", "ingress")


def archive_command(cfg, volume, mode, stream):
    service, path = ("core", "/data/media") if volume == "media" else ("redis", "/data")
    args = ["run", "--rm", "--no-deps", "-T", "--user", "0:0", "--entrypoint", "tar", service,
            "-C", path, "-" + mode + "f", "-"]
    if mode == "c":
        compose(cfg, *args, ".", out=stream)
    else:
        compose(cfg, *args, data=stream)


def database(cfg, command, **kwargs):
    return compose(cfg, "exec", "-T", "postgres", *command, **kwargs)


def sql(cfg, query):
    return database(cfg, ["psql", "-XqAt", "-U", "postgres", "-d", "onesell",
                          "-v", "ON_ERROR_STOP=1", "-c", query], capture=True)


def schema(cfg):
    return sql(cfg, "SELECT version_num FROM alembic_version ORDER BY version_num")


def require_empty_evidence(cfg):
    # Query as the local PostgreSQL administrator, across every tenant. A denied
    # query, missing relation or inconsistent revision must never mean "empty".
    revision = schema(cfg)
    if revision == BEFORE_EVIDENCE:
        safe = sql(cfg, """SELECT to_regclass('public.hosting_legal_verifications') IS NULL
                           AND to_regclass('public.hosting_invoice_settlements') IS NULL""")
    elif revision in (WITH_EVIDENCE, WITH_CHECKOUT):
        safe = sql(cfg, """SET LOCAL row_security = off;
            SELECT NOT EXISTS (SELECT FROM public.hosting_legal_verifications)
               AND NOT EXISTS (SELECT FROM public.hosting_invoice_settlements)""")
    else:
        raise Failure("Unrecognized database revision. Recover on an isolated installation.")
    require(safe == "t", "Cannot replace hosting evidence. Preserve this instance and recover separately.")
    return revision


def require_empty_checkout(cfg):
    """Only a provably unused checkout can be replaced by an incompatible one."""
    require(schema(cfg) == WITH_CHECKOUT, "Cannot verify the active checkout schema.")
    # Inspect the entire instance as the local PostgreSQL administrator. A
    # filtered view, unavailable relation, extra settings row or partial query
    # is not proof of an empty shop. Even cancelled orders keep their history.
    safe = sql(cfg, """
        SET LOCAL search_path = pg_catalog;
        SET LOCAL row_security = off;
        SET LOCAL lock_timeout = '5s';
        SET LOCAL statement_timeout = '30s';
        SELECT current_user = 'postgres' AND session_user = current_user
          AND (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
          AND NOT pg_is_in_recovery()
          AND (SELECT count(*) = 8 AND bool_and(c.relkind='r' AND c.relpersistence='p'
               AND NOT c.relhassubclass AND NOT row_security_active(c.oid))
               FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='public' AND c.relname IN (
                  'on_prem_manual_payment_settings', 'on_prem_manual_payment_snapshots',
                  'on_prem_manual_payment_confirmations', 'agent_stock_reservations',
                  'agent_stock_reservation_items', 'payments', 'payment_events', 'payment_refunds'))
          AND (SELECT count(*) = 1 AND count(*) FILTER (
                WHERE tenant_id='default' AND version=1 AND receipt_enabled AND receipt_hours=24
                 AND NOT transfer_enabled AND transfer_hours=72 AND transfer_instructions IS NULL
                 AND transfer_require_confirmation) = 1
                FROM public.on_prem_manual_payment_settings)
          AND NOT EXISTS (SELECT FROM public.on_prem_manual_payment_snapshots)
          AND NOT EXISTS (SELECT FROM public.on_prem_manual_payment_confirmations)
          AND NOT EXISTS (SELECT FROM public.agent_stock_reservations)
          AND NOT EXISTS (SELECT FROM public.agent_stock_reservation_items)
          AND NOT EXISTS (SELECT FROM public.payments)
          AND NOT EXISTS (SELECT FROM public.payment_events)
          AND NOT EXISTS (SELECT FROM public.payment_refunds)
    """)
    require(safe == "t", "Cannot replace checkout history. Recover in a separate empty project.")


def require_rc1_compatible(cfg):
    # Query as the local PostgreSQL administrator, across all tenants. Even
    # offboarded UNF rows still fence delayed absolute stock writes in rc.2.
    # Core tracks receipt status separately from payments and refunds.
    status = sql(cfg, """SET LOCAL row_security = off;
        SELECT CASE
          WHEN EXISTS (SELECT FROM public.unf_stock_guards) THEN 'stock'
          WHEN EXISTS (SELECT FROM public.checkout_adapter_operations
              WHERE NOT COALESCE(CASE kind
                WHEN 'payment' THEN result->>'status' IN ('succeeded','failed','cancelled')
                WHEN 'shipping' THEN result->>'status' IN ('delivered','failed','cancelled')
              END, false)) THEN 'operation'
          WHEN EXISTS (SELECT FROM public.checkout_adapter_refunds
              WHERE NOT COALESCE(result->>'status' IN ('succeeded','failed'), false)) THEN 'refund'
          WHEN EXISTS (SELECT FROM (
              SELECT DISTINCT ON (tenant_id, kind, operation_id) status
              FROM public.checkout_adapter_receipt_events
              ORDER BY tenant_id, kind, operation_id, id DESC
          ) latest WHERE status NOT IN ('succeeded','cancelled')) THEN 'receipt'
          ELSE 'ready'
        END""")
    reasons = {
        "stock": "rc.1 cannot enforce existing UNF stock guards, including offboarded rows.",
        "operation": "Reconcile unfinished adapter payments or shipments in rc.2 first.",
        "refund": "Reconcile unfinished adapter refunds in rc.2 first.",
        "receipt": "Resolve pending adapter receipts in rc.2 first.",
    }
    require(status == "ready", "Application rollback blocked. " +
            reasons.get(status, "Cannot verify compatibility with rc.1."))


def migrate(cfg, copy=None, *, downgrade_build=None, check_checkout=False):
    if copy and SCHEMA in cfg:
        source = verify(copy)
        expected = source.get(SCHEMA)
        manifests = {PREVIOUS_SCHEMA: PREVIOUS_MANIFEST, CURRENT_SCHEMA: CURRENT_MANIFEST}
        require(expected in manifests and digest(private(copy / "versions.json")) == manifests[expected],
                "Unsupported source manifest for migration.")
    info("Starting PostgreSQL and creating separate database roles.")
    require(volumes(cfg) == 0, "Expected fresh data volumes.")
    compose(cfg, "up", "-d", "--wait", "--wait-timeout", "120", "postgres")
    with (ROOT / "deploy/roles.sql").open("rb") as roles:
        database(cfg, ["psql", "-X", "-U", "postgres", "-d", "onesell",
                       "-v", "ON_ERROR_STOP=1"], data=roles)
    if copy:
        info("Restoring the database, media and queue into new volumes.")
        with (copy / "database.dump").open("rb") as dump:
            database(cfg, ["pg_restore", "--exit-on-error", "--single-transaction",
                           "-U", "postgres", "-d", "onesell"], data=dump)
        for volume in ("redis", "media"):
            with (copy / (volume + ".tar")).open("rb") as src:
                archive_command(cfg, volume, "x", src)
    compose(cfg, "up", "-d", "--wait", "--wait-timeout", "120", "redis")
    if copy and SCHEMA in cfg:
        # A restore or upgrade must start from the same revision we inspected
        # before stopping writers. Never migrate an unexpected dump.
        require(schema(cfg) == expected, "Unexpected schema in restored copy.")
    if MIGRATOR in cfg:
        require_rc1_compatible(cfg)
    if check_checkout:
        require(copy, "Missing checkout rollback copy.")
        require_empty_checkout(cfg)
    if downgrade_build:
        # Only the newer Core knows the guarded downgrade. It connects to the
        # candidate PostgreSQL service, never to the retained original volumes.
        newer = {**cfg, "BUILD_ID": downgrade_build}
        if check_checkout:
            source = validate(json.loads(private(copy / "state.json").read_bytes()))
            require(source["PROJECT"] == cfg["PROJECT"] and source["BUILD_ID"] == downgrade_build
                    and CHECKOUT in source, "Unexpected checkout rollback copy.")
            newer[CHECKOUT] = source[CHECKOUT]
            target = WITH_EVIDENCE
            info("Reversing the empty checkout migration on the restored copy.")
        else:
            require(copy and require_empty_evidence(cfg) == WITH_EVIDENCE, "Unexpected rollback copy.")
            target = BEFORE_EVIDENCE
            info("Reversing the empty evidence migration on the restored copy.")
        compose(newer, "run", "--rm", "--no-deps", "-T", "migrate", "alembic", "downgrade", target)
        require(schema(cfg) == target, "Rollback did not restore the expected schema.")
    info("Applying Core migrations.")
    migrator = migration_build(cfg)
    compose(migrator, "run", "--rm", "--no-deps", "-T", "migrate")
    version = schema(cfg)
    require(version and (CHECKOUT not in cfg or version == cfg.get(SCHEMA, WITH_CHECKOUT)),
            "Migration did not set the expected schema revision.")
    if downgrade_build:
        require(version == target, "Previous build requires a different schema.")
    if version == CURRENT_SCHEMA:
        require(sql(cfg, """SELECT NOT has_sequence_privilege(
            'onesell_runtime', 'saas_connector_owner_revision_seq', 'USAGE,UPDATE')
            AND has_table_privilege('onesell_runtime', 'yookassa_refund_receipts', 'SELECT')
            AND has_table_privilege('onesell_runtime', 'yookassa_refund_receipts', 'INSERT')
            AND NOT EXISTS (
                SELECT FROM unnest(ARRAY[
                    'unf_stock_guards', 'unf_stock_movements', 'checkout_adapter_profiles',
                    'checkout_adapter_quotes', 'checkout_adapter_operations', 'checkout_packaging_rules',
                    'checkout_adapter_refunds', 'checkout_adapter_receipt_events'
                ]) tables(name)
                LEFT JOIN pg_class c ON c.oid=to_regclass('public.' || name)
                WHERE c.oid IS NULL OR NOT c.relrowsecurity OR NOT c.relforcerowsecurity
                   OR NOT has_table_privilege('onesell_runtime', c.oid, 'SELECT')
                   OR NOT has_table_privilege('onesell_runtime', c.oid, 'INSERT')
                   OR NOT has_table_privilege('onesell_runtime', c.oid, 'UPDATE')
            )
            AND (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
                 WHERE oid='public.yookassa_refund_receipts'::regclass)""") == "t",
                "Unsafe restored application privileges.")
    write(release(migrator) / "schema", version.encode())
    if not copy:
        info("Creating the first shop owner.")
        with private(OWNER).open("rb") as src:
            compose(cfg, "run", "--rm", "--no-deps", "-T", "core",
                    "python", "-m", "bootstrap.owner", data=src)


def check_https(cfg):
    ctx = tls_context(cfg)
    ip = cfg["BIND_ADDRESS"]
    for site, path in (("STORE", "/api/catalog/products"), ("SELLER", "/")):
        host, port = cfg[site + "_HOST"], int(cfg[site + "_PORT"])
        for _ in range(20):
            try:
                with socket.create_connection(("127.0.0.1" if ip == "0.0.0.0" else ip, port), 5) as conn:
                    with ctx.wrap_socket(conn, server_hostname=host) as stream:
                        stream.sendall(f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode())
                        if stream.recv(128).startswith(b"HTTP/1.1 200 "):
                            break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise Failure(f"{site} did not pass HTTPS verification.")


def start(cfg, refresh=True):
    info("Starting services and verifying HTTPS.")
    tls_context(cfg)
    # A recreated frontend can receive a different IP. Always refresh nginx upstreams.
    compose(cfg, "up", "-d", "--no-build", "--wait", "--wait-timeout", "240", *SERVICES[:-1])
    compose(cfg, "up", "-d", "--no-deps", *(["--force-recreate"] if refresh else []), "ingress")
    check_https(cfg)
    running = compose(cfg, "ps", "--status", "running", "--services", capture=True)
    require(set(SERVICES) <= set(running.splitlines()), "Some services did not start.")


def verify(copy):
    require(copy.is_dir() and not copy.is_symlink() and copy.stat().st_mode & 0o077 == 0,
            "The backup must be a private directory.")
    require({p.name for p in copy.iterdir()} == set(FILES) | {"SHA256SUMS"}, "Unexpected backup contents.")
    manifest = "".join(f"{digest(private(copy / name))}  {name}\n" for name in FILES)
    require(private(copy / "SHA256SUMS").read_text() == manifest, "Backup checksum mismatch.")
    with (copy / "database.dump").open("rb") as db:
        require(db.read(5) == b"PGDMP", "Invalid PostgreSQL archive.")
    for volume in ("media", "redis"):
        file = copy / (volume + ".tar")
        with tarfile.open(file, "r:") as archive:
            members = archive.getmembers()
            require(members and all((m.isfile() or m.isdir()) and not Path(m.name).is_absolute()
                    and ".." not in Path(m.name).parts for m in members), "Unsafe volume archive.")
            if volume == "redis":
                require(any(m.name.endswith(".manifest") for m in members), "Missing Redis AOF manifest.")
    source = validate(json.loads((copy / "state.json").read_bytes()))
    checksum = digest(copy / "versions.json")
    if checksum == CURRENT_MANIFEST or source.get(SCHEMA) == CURRENT_SCHEMA:
        require(source.get(SCHEMA) == CURRENT_SCHEMA and checksum == CURRENT_MANIFEST,
                "The backup is missing the current schema marker.")
    elif checksum == PREVIOUS_MANIFEST or SCHEMA in source:
        require(source.get(SCHEMA) == PREVIOUS_SCHEMA and checksum == PREVIOUS_MANIFEST,
                "The backup does not match schema 0093.")
    info("Backup file set and SHA-256 checksums verified.")
    return source


def snapshot(cfg):
    require(volumes(cfg) == 3, "Missing volumes. Restore a verified backup before continuing.")
    base = directory(HOME / "backups")
    target = directory(base / (time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4)))
    info("Quiescing writers. Do not interrupt the backup.")
    compose(cfg, "stop", "ingress", "beat")
    compose(cfg, "stop", "storefront", "seller")
    compose(cfg, "stop", "core", "worker")
    compose(cfg, "stop", "redis")
    for name, path in (("owner.json", OWNER), ("state.json", STATE),
                       ("server.crt", TLS / "server.crt"), ("server.key", TLS / "server.key"),
                       ("versions.json", release(migration_build(cfg)) / "versions.json")):
        write(target / name, private(path).read_bytes())
    with (target / "database.dump").open("xb") as out:
        database(cfg, ["pg_dump", "--format=custom", "-U", "postgres", "onesell"], out=out)
    with (target / "database.dump").open("rb") as src:
        database(cfg, ["pg_restore", "--file=-"], data=src)
    for volume in ("media", "redis"):
        with (target / (volume + ".tar")).open("xb") as out:
            archive_command(cfg, volume, "c", out)
    manifest = "".join(f"{digest(target / name)}  {name}\n" for name in FILES)
    write(target / "SHA256SUMS", manifest.encode())
    verify(target)
    return target


def active():
    cfg = validate(json.loads(private(STATE).read_bytes()))
    project = os.getenv("COMPOSE_PROJECT_NAME", cfg["PROJECT"])
    require(cfg["PROJECT"] == project, "This installation belongs to a different Compose project.")
    return cfg


def owner_email():
    email = os.getenv("OWNER_EMAIL", "owner@example.com")
    local, _, domain = email.partition("@")
    require(len(email) <= 254 and 0 < len(local) <= 64
            and re.fullmatch(r"[a-zA-Z0-9_+-]+(?:\.[a-zA-Z0-9_+-]+)*", local)
            and re.fullmatch(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", domain)
            and domain.lower().rsplit(".", 1)[-1] not in {"invalid", "localhost", "local", "test"},
            "Set a valid OWNER_EMAIL. Use owner@example.com for a disposable test.")
    return email


def verify_owner(cfg, owner):
    # Use the exact bootstrap parser in the pinned image before writing the
    # installation identity or creating volumes. No network, mounts or logs.
    with tempfile.TemporaryFile(dir=HOME) as src:
        src.write(json.dumps(owner).encode())
        src.seek(0)
        try:
            docker("run", "--rm", "-i", "--network", "none", "--pull", "never",
                   "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   "--log-driver", "none", "--entrypoint", "python",
                   f"{cfg['PROJECT']}-core:{cfg['BUILD_ID']}", "-B", "-c",
                   "from bootstrap.owner import read_credentials; read_credentials()", data=src)
        except Failure:
            raise Failure("Owner validation failed. Check OWNER_EMAIL and the local Core image.") from None


def copy_settings(copy, replacement=None):
    directory(TLS)
    write(OWNER, private(copy / "owner.json").read_bytes())
    for name in ("server.crt", "server.key"):
        write(TLS / name, private((replacement or copy) / name).read_bytes())


def check_update_source(old, confirmed):
    root = release(old)
    expected = old.get(SCHEMA)
    crossing = expected == PREVIOUS_SCHEMA
    application = PREVIOUS_SCHEMA if MIGRATOR in old else expected
    allowed = PREVIOUS_MANIFEST if application == PREVIOUS_SCHEMA else CURRENT_MANIFEST
    require(old.get(CHECKOUT) == MANUAL and expected in (PREVIOUS_SCHEMA, CURRENT_SCHEMA)
            and digest(private(root / "versions.json")) == allowed
            and private(root / "schema").read_text() == application and schema(old) == expected,
            "Unsupported update source. Switch to the exact 0.1.47-rc.1 applications on schema 0093 first.")
    migration_build(old)
    if crossing:
        info("WARNING: Schema 0100 cannot return to 0093. Retain the pre-upgrade backup. "
             "Roll back only the applications. Recover the previous schema separately.")
        info("Переход на схему 0100 необратим. Сохраните резервную копию. Вернуть можно только приложения.")
        require(confirmed, "After reviewing docs/operations.md, use update --confirm-schema-upgrade.")
    else:
        require(not confirmed, "Use update without --confirm-schema-upgrade on schema 0100.")


def deploy(action, old, copy=None, replacement=None, *, confirm_schema=False, allow_unfiltered=False):
    """Prepare before downtime. Every replacement uses new, distinct volumes."""
    previous = HOME / "previous.json"
    exists = volumes(old) if old else 0
    require(exists == 3 or (not exists and (not old or copy)), "Incomplete volumes. Recover before replacing data.")
    checked = None
    check_checkout = False
    if copy:
        warn_template_change("restore")
        cfg = verify(copy)
        if replacement:
            configure_tls(cfg, replacement)
        else:
            tls_context(cfg, copy)
        require(digest(copy / "versions.json") == digest(LOCK),
                "Restore from the matching installer release first.")
        require(not old or cfg["PROJECT"] == old["PROJECT"], "Different backup project.")
        if SCHEMA in cfg or (old and SCHEMA in old):
            require(not exists, "Cannot replace an active installation. Restore to a separate empty project.")
        if exists:
            require(old.get(CHECKOUT) == cfg.get(CHECKOUT),
                    "Restore the different checkout mode in a separate empty project.")
            checked = require_empty_evidence(old)
            check_checkout = checked == WITH_CHECKOUT
            if check_checkout:
                require_empty_checkout(old)
        elif old:
            # Missing expected volumes alone do not prove the project is empty.
            empty_project(old)
        if not old:
            cfg["PROJECT"] = os.getenv("COMPOSE_PROJECT_NAME", cfg["PROJECT"])
            validate(cfg)
            require(cfg["BIND_ADDRESS"] == os.getenv("BIND_ADDRESS", "127.0.0.1"),
                    "Explicitly set BIND_ADDRESS to accept the original published interfaces.")
    elif old:
        cfg = dict(old)
        if action == "update":
            check_update_source(old, confirm_schema)
            cfg[SCHEMA] = CURRENT_SCHEMA
        tls_context(old)
    else:
        cfg = initial()
        cfg[CHECKOUT] = MANUAL
        cfg[SCHEMA] = CURRENT_SCHEMA

    if not old:
        empty_project(cfg)
        if not copy:
            require(not OWNER.exists() and not TLS.exists(), "Found unpaired local files. Recover before installing.")
            owner = {"email": owner_email(), "password": secrets.token_urlsafe(36)}
            # Stage credentials so even an interrupted download leaves no partial identity.
            require(replacement, "Missing first-install staging directory.")
            configure_tls(cfg, replacement)
    downgrade_build = None
    if action == "rollback":
        prior = validate(json.loads(private(previous).read_bytes()))
        require(prior["PROJECT"] == cfg["PROJECT"], "Different rollback project.")
        require(prior.get(CHECKOUT) not in RESERVING or old.get(CHECKOUT) in RESERVING,
                "Use update --enable-checkout --confirm to enable manual checkout.")
        cfg.pop(CHECKOUT, None)
        if CHECKOUT in prior:
            cfg[CHECKOUT] = prior[CHECKOUT]
        cfg["BUILD_ID"] = prior["BUILD_ID"]
        target = private(release(cfg) / "schema").read_text()
        current = schema(old)
        require(current and current == private(release(migration_build(old)) / "schema").read_text(),
                "Active schema does not match the installed build.")
        if SCHEMA in old or SCHEMA in prior or current in (PREVIOUS_SCHEMA, CURRENT_SCHEMA):
            require(old.get(SCHEMA) == current == CURRENT_SCHEMA
                    and prior.get(SCHEMA) in (PREVIOUS_SCHEMA, CURRENT_SCHEMA)
                    and old.get(CHECKOUT) == prior.get(CHECKOUT) == MANUAL,
                    "Cannot roll back schema 0093 or 0100. Use a matching installer.")
            check_manual_build(old)
            cfg.pop(MIGRATOR, None)
            if target == PREVIOUS_SCHEMA:
                require(MIGRATOR not in old and (prior[SCHEMA] == PREVIOUS_SCHEMA
                        or prior.get(MIGRATOR) == old["BUILD_ID"])
                        and digest(private(release(cfg) / "versions.json")) == PREVIOUS_MANIFEST,
                        "Only the reviewed rc.1 applications can run on schema 0100.")
                require_rc1_compatible(old)
                cfg[MIGRATOR] = old["BUILD_ID"]
                docker("image", "inspect", f"{cfg['PROJECT']}-core:{cfg[MIGRATOR]}")
                target = CURRENT_SCHEMA
                info("Returning to rc.1 applications. Database and backups remain on schema 0100.")
            else:
                require(prior[SCHEMA] == target == CURRENT_SCHEMA and MIGRATOR not in prior,
                        "Cannot roll back schema 0093 or 0100.")
        require((CHECKOUT in old) == (current in (WITH_CHECKOUT, CURRENT_SCHEMA))
                and (CHECKOUT in cfg) == (target in (WITH_CHECKOUT, CURRENT_SCHEMA)),
                "The installed checkout format does not match the schema.")
        if current == target and current in (WITH_CHECKOUT, CURRENT_SCHEMA):
            require((old[CHECKOUT] in RESERVING) == (cfg[CHECKOUT] in RESERVING),
                    "Cannot change the checkout mode by rolling back applications.")
            # Validate the target's mode, manifest and key before stopping any service.
            checkout_environment(cfg)
        check_checkout = current == WITH_CHECKOUT and current != target
        if check_checkout:
            require_empty_checkout(old)
        if old.get(CHECKOUT) == MANUAL and cfg.get(CHECKOUT) != MANUAL:
            info("WARNING: the previous Core allows direct order creation without a stock reservation.")
            require(allow_unfiltered,
                    "Isolate Core first. To accept the risk use rollback --confirm --allow-unfiltered-core.")
        if current != target:
            require((current, target) in ((WITH_EVIDENCE, BEFORE_EVIDENCE), (WITH_CHECKOUT, WITH_EVIDENCE)),
                    "Unsupported rollback. Reconcile changes and recover separately.")
            downgrade_build = old["BUILD_ID"]
            if current == WITH_EVIDENCE:
                checked = require_empty_evidence(old)
                require(checked == WITH_EVIDENCE, "Unexpected rollback revision.")
            docker("image", "inspect", f"{cfg['PROJECT']}-core:{downgrade_build}")
        for component in ("core", "storefront", "seller"):
            docker("image", "inspect", f"{cfg['PROJECT']}-{component}:{cfg['BUILD_ID']}")
    else:
        cfg.pop(MIGRATOR, None)
        cfg["BUILD_ID"] = secrets.token_hex(8)
        prepare(cfg)
        if not old and not copy:
            verify_owner(cfg, owner)
            directory(TLS)
            for name in ("server.crt", "server.key"):
                write(TLS / name, (replacement / name).read_bytes())
            write(OWNER, owner)
    cfg["DATA_ID"] = secrets.token_hex(8)
    safety = None
    switched = False
    changing_settings = False
    former_studio = None
    try:
        if exists:
            safety = snapshot(old)
            info(f"Pre-change backup: .local/backups/{safety.name}")
            if MIGRATOR in cfg:
                require_rc1_compatible(old)
            if checked:
                require(require_empty_evidence(old) == checked, "Database revision changed during backup.")
            if check_checkout:
                require_empty_checkout(old)
            # Remove stopped containers, never their volumes. Enforce fresh mounts.
            compose(old, "down")
        marker = studio_root() / "active.json"
        if os.path.lexists(marker):
            former_studio = private(marker).read_bytes()
            marker.unlink()
            sync_directory(marker.parent)
            info("Studio Pro suspended for this data or build change. The original and edits are retained.")
        if copy:
            root = template_root()
            if os.path.lexists(root):
                directory(root)
                set_template_enabled(root, False)
            changing_settings = True
            copy_settings(copy, replacement)
        switched = True
        options = {"check_checkout": True} if check_checkout and action == "rollback" else {}
        migrate(cfg, copy or safety, downgrade_build=downgrade_build, **options)
        start(cfg)
        if exists and not copy:
            write(previous, old)
        elif previous.exists():
            previous.unlink()
        write(STATE, cfg)
    except BaseException:
        if switched:
            info("Activation failed. Stopping the candidate; previous volumes are retained.")
            compose(cfg, "down")
        if exists:
            info("Restarting the previous installation.")
            if safety and changing_settings:
                copy_settings(safety)
            if former_studio is not None and not copy:
                write(marker, former_studio)
            start(old)
        raise
    return cfg


def rotate(cfg):
    pending = HOME / "owner.pending"
    if not pending.exists():
        owner = json.loads(private(OWNER).read_bytes())
        owner["password"] = secrets.token_urlsafe(36)
        write(pending, owner)
    with private(pending).open("rb") as src:
        compose(cfg, "exec", "-T", "core", "python", "-m", "bootstrap.owner", "rotate", data=src)
    os.replace(pending, OWNER)
    info("Password rotated. Store the new credential from .local/owner.json securely.")


def renew(cfg):
    with tempfile.TemporaryDirectory(dir=HOME) as temp:
        folder = Path(temp)
        configure_tls(cfg, folder)
        names = ("server.crt", "server.key")
        old = {name: private(TLS / name).read_bytes() for name in names}
        try:
            for name in names:
                write(TLS / name, (folder / name).read_bytes())
            compose(cfg, "exec", "-T", "ingress", "nginx", "-t")
            compose(cfg, "exec", "-T", "ingress", "nginx", "-s", "reload")
            check_https(cfg)
        except BaseException:
            for name in names:
                write(TLS / name, old[name])
            compose(cfg, "exec", "-T", "ingress", "nginx", "-s", "reload")
            raise
    info("TLS certificate renewed. Refresh local trust if you use the private test certificate.")


def check_config():
    global HOME
    owner_email()
    with tempfile.TemporaryDirectory(dir=HOME) as temp:
        original = HOME
        try:
            HOME = Path(temp)
            cfg = initial()
            cfg[CHECKOUT] = MANUAL
            cfg[SCHEMA] = CURRENT_SCHEMA
            configure_tls(cfg, HOME / "tls")
            prepare(cfg, build=False)
            model = json.loads(compose(cfg, "config", "--format", "json", capture=True))
            require({key for key, service in model["services"].items() if service.get("ports")} == {"ingress"},
                    "Only ingress may publish ports.")
            secret = checkout_environment(cfg)["INSTALLER_CHECKOUT_SECRET"]
            for name, service in model["services"].items():
                values = service.get("environment", {})
                if name in ("core", "storefront"):
                    require(values.get("ON_PREM_CHECKOUT_ENABLED") == "1"
                            and values.get("ON_PREM_CHECKOUT_SECRET") == secret,
                            "Missing server checkout configuration.")
                else:
                    require(secret not in json.dumps(service), "Unexpected checkout key exposure.")
            info("Configuration and certificate checks passed. No services started.")
        finally:
            HOME = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action")
    for mode in ("install", "verify-sources", "check-config", "backup", "rotate-password", "renew-tls"):
        sub.add_parser(mode)
    update = sub.add_parser("update", allow_abbrev=False)
    update.add_argument("--confirm-schema-upgrade", action="store_true",
                        help="Confirm the one-way move from 0.1.47-rc.1 to schema 0100.")
    sub.add_parser("identity", help="Show the persistent local installation UUID")
    for mode in ("restore", "rollback"):
        command = sub.add_parser(mode)
        if mode == "restore":
            command.add_argument("path", type=Path)
            command.add_argument("--renew-tls", action="store_true")
        command.add_argument("--confirm", action="store_true", required=True)
    sub.add_parser("verify-backup").add_argument("path", type=Path)
    sub.add_parser("compose").add_argument("args", nargs=argparse.REMAINDER)
    templates = sub.add_parser("storefront-template", help="Manage offline storefront entitlements",
                               epilog=template_notice("replace"))
    commands = templates.add_subparsers(dest="template_action", required=True)
    init = commands.add_parser("init")
    init.add_argument("--publisher-id", required=True)
    init.add_argument("--public-key", type=Path, required=True)
    commands.add_parser("identity")
    commands.add_parser("suspend")
    resume = commands.add_parser("resume")
    resume.add_argument("--confirm-current-ledger", action="store_true", required=True)
    document = commands.add_parser("import")
    document.add_argument("document", nargs="?", default="-")
    document.add_argument("--card", type=Path, help="Install a matching updated declaration with this signed document")
    studio = sub.add_parser("studio", help="Manage an optional self-hosted Studio Pro release", allow_abbrev=False)
    actions = studio.add_subparsers(dest="studio_action", required=True)
    command = actions.add_parser("import", allow_abbrev=False)
    for name in ("archive", "pin", "release"):
        command.add_argument("--" + name, type=Path, required=True)
    command.add_argument("--pin-sha256", required=True)
    command.add_argument("--release-sha256", required=True)
    command = actions.add_parser("build", allow_abbrev=False)
    command.add_argument("--archive-sha256", required=True)
    command.add_argument("--dependencies", type=Path, required=True)
    command.add_argument("--local-edits", action="store_true")
    command = actions.add_parser("activate", allow_abbrev=False)
    command.add_argument("--archive-sha256", required=True)
    command.add_argument("--runtime", required=True)
    command.add_argument("--config", type=Path, required=True)
    command.add_argument("--credentials", type=Path, required=True)
    command.add_argument("--confirm", action="store_true", required=True)
    actions.add_parser("status")
    actions.add_parser("suspend")
    actions.add_parser("register")
    command = actions.add_parser("provision", allow_abbrev=False)
    command.add_argument("--reply", type=Path, required=True)
    command.add_argument("--stage", action="store_true", help="Prepare a separate credential directory without switching the active profile.")
    args = parser.parse_args()
    action = args.action or "install"
    directory(HOME)
    with open(HOME / "install.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "identity":
            identity = installation_identity(create=True)
            print(json.dumps({"installation_id": identity["installation_id"]}))
            return
        if action == "verify-sources":
            sources()
            return
        if action == "check-config":
            check_config()
            return
        if action == "verify-backup":
            verify(args.path)
            return
        cfg = active() if STATE.exists() else None
        if action == "rollback":
            require(cfg and SCHEMA in cfg, "Roll back an older schema with its matching installer.")
        if action == "compose" and cfg:
            return compose(cfg, *args.args, interactive=True)
        require(cfg or action in ("install", "restore"), "Run ./install.sh or restore a backup first.")
        require(action == "rotate-password" or not (HOME / "owner.pending").exists(),
                "Finish the interrupted password rotation before continuing.")
        if action == "storefront-template":
            return manage_template(cfg, args)
        if action == "studio":
            return manage_studio(cfg, args)
        if action == "backup":
            require(volumes(cfg) == 3, "Missing volumes. Restore a verified backup before continuing.")
            try:
                path = snapshot(cfg)
            finally:
                start(cfg)
            print(path)
            return
        if action == "rotate-password":
            return rotate(cfg)
        if action == "renew-tls":
            return renew(cfg)
        if action == "install" and cfg:
            require(volumes(cfg) == 3, "Missing data. Restore a verified backup before continuing.")
            require(digest(private(release(migration_build(cfg)) / "versions.json")) == digest(LOCK) == CURRENT_MANIFEST,
                    "Release changed. Use ./install.sh update.")
            start(cfg, refresh=False)
        else:
            with tempfile.TemporaryDirectory(dir=HOME) as temp:
                renew_cert = (action == "install" and not cfg) or getattr(args, "renew_tls", False)
                cfg = deploy(action, cfg, getattr(args, "path", None), Path(temp) if renew_cert else None,
                             confirm_schema=action == "update" and args.confirm_schema_upgrade)
        info(f"Storefront https://{cfg['STORE_HOST']}:{cfg['STORE_PORT']}/")
        info(f"Dashboard https://{cfg['SELLER_HOST']}:{cfg['SELLER_PORT']}/")
        info("Protect the owner credentials in .local/owner.json.")
        if action == "install":
            info("See docs/install.md (English) or docs/install.ru.md (Русский) for first steps.")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(sys.version_info >= (3, 11), "Python 3.11 or later is required.")
        sys.exit(main())
    except (Failure, studio_package.Invalid) as exc:
        info(str(exc))
    except BlockingIOError:
        info("Another operation is in progress.")
    except ssl.SSLError:
        info("TLS verification failed. Check the names, trust chain, expiry and private key.")
    except Exception as exc:
        info(f"Operation failed ({type(exc).__name__}). Check local files, network access and Docker.")
    sys.exit(1)
