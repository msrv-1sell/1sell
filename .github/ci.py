"""Private, disposable installation checks for GitHub-hosted runners."""

from http.client import HTTPSConnection
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import uuid

INSTALL = "./install.sh"
SMOKE = (sys.executable, "-IB", "tests/smoke.py")
TEMPLATE = (sys.executable, "-IB", "tests/storefront-template.py")
MEDIA = (INSTALL, "compose", "exec", "-T", "core", "python", "-IB", "-c")
MARKER = "b'1sell media recovery check'"
PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "")
# Never print process output, paths, command arguments, browser traces or credentials.
STAGES = {
    b"Checking the Compose model.": "CONFIG",
    b"Building core.": "BUILD_CORE",
    b"Building seller.": "BUILD_DASHBOARD",
    b"Building storefront.": "BUILD_STOREFRONT",
    b"Checking dependencies.": "DEPENDENCIES",
    b"Starting PostgreSQL and creating separate database roles.": "DATABASE",
    b"Restoring the database, media and queue into new volumes.": "READ_COPY",
    b"Reversing the empty evidence migration on the restored copy.": "EMPTY_EVIDENCE_ROLLBACK",
    b"Reversing the empty checkout migration on the restored copy.": "EMPTY_CHECKOUT_ROLLBACK",
    b"Applying Core migrations.": "MIGRATE",
    b"Creating the first shop owner.": "FIRST_OWNER",
    b"Starting services and verifying HTTPS.": "START_HTTPS",
    b"Backup file set and SHA-256 checksums verified.": "COPY_CHECKSUMS",
    b"Quiescing writers. Do not interrupt the backup.": "QUIESCE",
}
DIAGNOSTICS = {
    b"No space left on device": "DISK_FULL",
    b"Download checksum failed": "SOURCE_CHECKSUM",
    b"Unsafe source member": "SOURCE_ARCHIVE",
    b"TLS handshake failed": "TLS",
    b"Core API probe failed": "CORE_API",
    b"public catalog entry": "CATALOG",
    b"guest order": "ORDER",
    b"guest cart": "CART",
    b"guest order receipt or cart cleanup": "RECEIPT_OR_CART_CLEANUP",
    b"guest order duplicate or API error": "ORDER_DUPLICATE_OR_API",
    b"seller order page": "SELLER_ORDER_PAGE",
    b"browser load": "BROWSER_LOAD",
    b"browser origin": "BROWSER_ORIGIN_OR_JS",
    b"unexpected SaaS": "UNEXPECTED_SAAS",
    b"unexpected hosted": "UNEXPECTED_HOSTED_URL",
    b"Owner validation failed.": "OWNER_VALIDATION",
    b"extension check": "EXTENSION_CHECK",
    b"browser contacted an external service": "UNEXPECTED_EXTERNAL_SERVICE",
    b"seller order": "SELLER_ORDER",
    b"TimeoutError": "TIMEOUT",
}
TEMPLATE_FAILURES = {
    b"LOCAL_COMMAND", b"CORE_RESPONSE", b"EXTENSION_COMPATIBILITY", b"STOREFRONT_SELECTABLE",
    b"STOREFRONT_ERROR_CODE", b"PUBLICATION_DATA", b"PUBLICATION_VERSION", b"PUBLIC_APPEARANCE_RESPONSE",
    b"PUBLIC_LAYOUT", b"PUBLIC_SETTINGS", b"DISPOSABLE_ENTITLEMENT_STATE", b"PERSISTENT_INSTALLATION_ID",
    b"SHARED_INSTALLATION_ID", b"INSTALLATION_IDENTITY", b"RESTORE_RETAINS_INSTALLATION_ID",
    b"ROLLBACK_RETAINS_INSTALLATION_ID", b"EXPECTED_REJECTION", b"STOREFRONT_TEMPLATE_CHECK_FAILED",
    *(b"TEMPLATE_COMMAND_" + name for name in (b"IMAGE", b"MOUNT", b"CONTAINER_START", b"ACCESS", b"KEY",
                                               b"CORE_MODULE", b"CORE", b"DOCKER", b"RESPONSE", b"START_SERVICES")),
}


def check(condition, code):
    if not condition:
        raise SystemExit(f"FAIL {code}")
    print(f"PASS {code}", flush=True)


def run(code, *command):
    print(f"RUN {code}", flush=True)
    proc = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True)
    for line in proc.stderr.splitlines():
        if line in {
            b"ORDER_UNPAID", b"ORDER_SUBMIT", b"ORDER_RESPONSE_LOST", b"ORDER_REPLAY_MATCHED",
            b"SELLER_NEW_PRODUCT", b"SELLER_PRODUCT_FORM", b"SELLER_PRODUCT_ROW",
            b"SELLER_CATALOG", b"SELLER_ORDER_DETAIL",
        }:
            print(f"CHECK {line.decode('ascii')}", flush=True)
        if line in STAGES:
            print(f"STAGE {STAGES[line]}", flush=True)
        if re.fullmatch(rb"EXTENSIONS_(390|1440)_(WIZARD|PROFILES|FILTERS|PAID_LISTINGS|GALLERY|VERIFIED|BUILTIN_DISCLOSURE|STUDIO_DISCLOSURE|"
                        rb"POLICIES|DRAFT|CANCELLED|PUBLISHED)", line):
            print(f"CHECK {line.decode('ascii')}", flush=True)
        if (re.fullmatch(rb"TEMPLATE_STAGE_(BASELINE|SYNTHETIC_KEY|INITIALIZE|FIRST_IMPORT|PUBLISH|RENEW|BACKUP|REVOKE|"
                         rb"RESUME_AFTER_RESTORE|VERIFY_ROLLBACK)", line) or line in TEMPLATE_FAILURES):
            print(f"CHECK {line.decode('ascii')}", flush=True)
    if proc.returncode:
        for pattern, reason in DIAGNOSTICS.items():
            if pattern in proc.stderr or pattern in proc.stdout:
                print(f"CHECK {reason}", flush=True)
        raise SystemExit(f"FAIL {code} exit={proc.returncode}")
    print(f"PASS {code}", flush=True)
    return proc.stdout


def media(code, write=False):
    probe = f"p.open('xb').write({MARKER})" if write else f"raise SystemExit(p.read_bytes() != {MARKER})"
    run(code, *MEDIA, "from pathlib import Path; p = Path('/data/media/ci-probe.bin'); " + probe)


def owner():
    info = json.loads(Path(".local/owner.json").read_bytes())
    check(info["email"] == "owner@example.com" and info["password"], "SYNTHETIC_OWNER")
    return info["password"]


def checkout_mode(enabled, *, previous=False):
    state = json.loads(Path(".local/state.json").read_bytes())
    manual = "manual-v1" if previous else "manual-v2"
    check(state["CHECKOUT_FORMAT"] == (manual if enabled else "legacy-v1"), "CHECKOUT_FORMAT")
    root = Path(".local/releases") / state["BUILD_ID"]
    path = root / "checkout.key"
    check(path.exists() == enabled and (not enabled or path.stat().st_mode & 0o777 == 0o600),
          "PRIVATE_CHECKOUT_KEY")
    secret = path.read_text() if enabled else ""
    check(not enabled or (re.fullmatch("[0-9a-f]{64}", secret)
                          and secret not in json.dumps(state)), "CHECKOUT_KEY_GENERATED")
    model = json.loads(run("COMPOSE_MODEL", INSTALL, "compose", "config", "--format", "json"))
    for service, spec in model["services"].items():
        env = spec.get("environment", {})
        check(not any(name.startswith(("STUDIO_", "SAAS_EXTENSION_", "CHECKOUT_ADAPTERS_", "UNF_STOCK_GUARD_")) for name in env),
              "NO_STUDIO_HOSTED_OR_EXTERNAL_ADAPTERS")
        if service in ("core", "storefront"):
            check(env.get("ON_PREM_CHECKOUT_ENABLED") == str(int(enabled))
                  and env.get("ON_PREM_CHECKOUT_SECRET", "") == secret, "SERVER_CHECKOUT_SETTINGS")
        else:
            check("ON_PREM_CHECKOUT_SECRET" not in env and "ON_PREM_CHECKOUT_ENABLED" not in env,
                  "NO_CHECKOUT_IN_OTHER_SERVICES")
    return secret


def expect_refusal(code, reason, *command):
    state = Path(".local/state.json").read_bytes()
    before = volumes()
    result = subprocess.run([INSTALL, *command], stdin=subprocess.DEVNULL, capture_output=True)
    check(result.returncode == 1 and reason in result.stderr
          and b"Quiescing writers." not in result.stderr, code)
    check(Path(".local/state.json").read_bytes() == state and volumes() == before, code + "_UNCHANGED")


def seller_checkout(action, *, buyer=None):
    state = json.loads((Path(os.environ["RUNNER_TEMP"]) / "1sell-smoke.json").read_bytes())
    payload = json.dumps([json.loads(Path(".local/owner.json").read_bytes()), state, action, buyer])
    command = [INSTALL, "compose", "exec", "-T", "core", "python", "-IB", "-c",
               (Path(__file__).resolve().parents[1] / "tests/manual_checkout.py").read_text()]
    result = subprocess.run(command, input=payload.encode(), capture_output=True, timeout=90)
    check(result.returncode == 0, "CHECKOUT_" + action.upper())


def filtered_checkout():
    seller_checkout("filter")
    state = json.loads(Path(".local/state.json").read_bytes())
    context = ssl.create_default_context(cafile=".local/tls/server.crt")
    client = HTTPSConnection("localhost", int(state["STORE_PORT"]), context=context, timeout=15)
    try:
        client.request("GET", "/media/ci-probe.bin")
        with client.getresponse() as response:
            check(response.status == 200 and response.read() == b"1sell media recovery check",
                  "PUBLIC_MEDIA_AVAILABLE")
    finally:
        client.close()
    routes = ("/api/v1/orders", "/internal/on-prem/checkout", "/api/orders", "/api/checkout")
    for key in ("STORE_PORT", "SELLER_PORT"):
        for route in routes:
            client = HTTPSConnection("localhost", int(state[key]), context=context, timeout=15)
            try:
                client.request("POST", route, b"{}", {"Content-Type": "application/json"})
                expected = 403 if key == "STORE_PORT" and route in routes[2:] else 404
                with client.getresponse() as response:
                    response.read()
                    check(response.status == expected, "PRIVATE_ROUTING")
            finally:
                client.close()


def declarations():
    run("CORE_SNAPSHOT", INSTALL, "compose", "exec", "-T", "core", "python", "-IB",
        "scripts/sync_storefront_policies.py")
    manifest = run("CLIENT_DECLARATION", INSTALL, "compose", "exec", "-T", "storefront",
                   "node", "-e", "process.stdout.write(require('fs').readFileSync('1sell.storefront.json'))")
    build = json.loads(Path(".local/state.json").read_bytes())["BUILD_ID"]
    release = Path(".local/releases") / build
    source = release / "1sell-storefront" / "1sell.storefront.json"
    # The dashboard reads both files from its working directory at request time.
    for name in ("registry.json", "delivery.json"):
        path = "src/app/integrations/" + name
        raw = run("SELLER_CATALOG_INPUT", INSTALL, "compose", "exec", "-T", "seller",
                  "node", "-e", "process.stdout.write(require('fs').readFileSync(process.argv[1]))", path)
        check(raw == (release / "1sell-admin" / path).read_bytes(), "SELLER_CATALOG_EXACT")
    data = json.loads(manifest)
    check(manifest == source.read_bytes() and data["id"] == "1sell-storefront"
          and data["version"] == "0.1.0" and data["self_hosted"] is True and "verified" not in data,
          "CLIENT_DECLARATION_EXACT")


def identity():
    response = json.loads(run("IDENTITY", INSTALL, "identity"))
    value = response["installation_id"]
    identifier = uuid.UUID(value)
    check(set(response) == {"installation_id"} and identifier.version == 4 and str(identifier) == value,
          "CANONICAL_INSTALLATION_UUID")
    return value


def install():
    check(not Path(".local").exists(), "EMPTY_INSTALLATION")
    run("CONFIG", INSTALL, "check-config")
    run("SOURCES", INSTALL, "verify-sources")
    run("INSTALL", INSTALL)
    declarations()
    key = checkout_mode(True)
    schema_check(True)
    original = owner()
    original_identity = identity()
    studio_registration()
    flow = os.environ.get("CHECKOUT_FLOW")
    check(flow in {"direct", "retry"}, "CHECKOUT_FLOW")
    run("PRODUCT_ORDER", *SMOKE, "--create", "--browser", "--review", *(["--retry"] if flow == "retry" else []))
    check_history_project(write=True)
    # The manual product form has no description field. Simulate an imported
    # description for the single disposable SKU and check it after recovery.
    result = run("SEED_DESCRIPTION", INSTALL, "compose", "exec", "-T", "postgres",
                 "psql", "-XqAt", "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1",
                 "-c", """UPDATE products SET description_md='**Ceramic** <button>Extra</button>'
                          WHERE tenant_id='default' AND title LIKE 'Sample mug %' RETURNING 1""")
    check(result.strip() == b"1", "SINGLE_PREVIEW_PRODUCT")
    media("WRITE_MEDIA", write=True)
    filtered_checkout()
    run("REPEAT_INSTALL", INSTALL)
    check(checkout_mode(True) == key, "REPEAT_KEEPS_KEY")
    check(owner() == original and identity() == original_identity, "SAME_PASSWORD_AND_IDENTITY")
    run("ORDER_AFTER_REPEAT", *SMOKE, "--verify")
    run("ROTATE_PASSWORD", INSTALL, "rotate-password")
    check(owner() != original, "NEW_PASSWORD")
    run("ORDER_AFTER_ROTATION", *SMOKE, "--verify")


def studio_registration_reply(folder, csr, name):
    reply = folder / name
    reply.mkdir(mode=0o700)
    key = folder / (name + ".key")
    ca = reply / "ca.pem"
    run("STUDIO_TEST_CA", "openssl", "req", "-new", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "1",
        "-subj", f"/CN=Studio Test {name}", "-keyout", key, "-out", ca)
    run("STUDIO_SIGN_TEST_CSR", "openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", key, "-set_serial", "1",
        "-days", "1", "-out", reply / "client.pem")
    public_key = run("STUDIO_TEST_PUBLIC_KEY", "openssl", "x509", "-in", ca, "-pubkey", "-noout")
    (reply / "publisher.pem").write_bytes(public_key)
    (reply / "pins.json").write_text("{}\n")
    return reply


def studio_credential_inventory(folder):
    return {path.name: (info.st_ino, info.st_uid, info.st_gid, info.st_mode, info.st_size, info.st_mtime_ns)
            for path in folder.iterdir() for info in (path.stat(),)}


def studio_registration():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
    from studio_profile import CHECK

    print("RUN STUDIO_UNCONFIGURED_CHECK", flush=True)
    result = subprocess.run([INSTALL, "compose", "run", "--rm", "--no-deps", "-T", "--entrypoint", "python", "core",
                             "-IB", "-c", CHECK], input=b'[{"release_id":1},"synthetic",["shop"]]\n',
                            capture_output=True, timeout=90)
    check(result.returncode == 4 and not result.stdout and
          b"STUDIO_PROFILE_UNCONFIGURED" in result.stderr.splitlines(), "STUDIO_UNCONFIGURED_CHECK_REACHED_CORE")
    # A separate worker process must execute the task rather than selecting
    # its disabled branch. No signing material or external feed is configured.
    worker = run("STUDIO_WORKER_TASK", INSTALL, "compose", "run", "--rm", "--no-deps", "-T",
                 "-e", "STUDIO_DESIGN_ENABLED=1", "-e", "STUDIO_RELEASE_ENABLED=1", "-e", "STUDIO_RELEASE_MTLS_ENABLED=1",
                 "--entrypoint", "python", "worker", "-IB", "-c",
                 "import sys; sys.path.insert(0, '/app'); "
                 "from src.core.celery_app import celery_app; "
                 "assert celery_app.conf.beat_schedule['studio-onprem-release']['schedule'] == 30.0; "
                 "from src.core.tasks.studio_release import refresh_onprem_release; print(refresh_onprem_release())")
    check(worker.strip() == b"unavailable", "STUDIO_WORKER_TASK_ENABLED_WITHOUT_PIN")

    stores = [f"studio-{i:02d}".ljust(110, "x") for i in range(12)]
    core = run("STUDIO_TWELVE_REGISTERED_STORES", INSTALL, "compose", "run", "--rm", "--no-deps", "-T",
               "-e", "STUDIO_RELEASE_MTLS_REGISTERED_STORES=" + json.dumps(stores),
               "--entrypoint", "python", "core", "-IB", "-c",
               "import sys; sys.path.insert(0, '/app'); import json; "
               "from src.core.services.studio_release_onprem import registered_stores; print(json.dumps(registered_stores()))")
    check(json.loads(core) == stores, "STUDIO_CORE_RETAINS_FULL_STORE_LIST")

    first = json.loads(run("STUDIO_CSR", INSTALL, "studio", "register"))
    check(first == json.loads(run("STUDIO_CSR_REPEATED", INSTALL, "studio", "register")), "STUDIO_SAME_REGISTRATION")
    check(first["installation_id"] == json.loads(run("LOCAL_IDENTITY", INSTALL, "identity"))["installation_id"],
          "STUDIO_INSTALLATION_BINDING")
    csr = Path(first["csr"])
    check(csr.is_relative_to(Path.cwd() / ".local"), "STUDIO_LOCAL_CSR")
    run("STUDIO_CHECK_CSR", "openssl", "req", "-in", csr, "-noout", "-verify")
    for name in ("client.key", "owner-ref.key"):
        info = (csr.parent / "credentials" / name).stat()
        check((info.st_uid, info.st_gid, info.st_nlink, info.st_mode & 0o777) == (10001, 10001, 1, 0o400),
              "STUDIO_LOCAL_KEY_PERMISSIONS")
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        reply = studio_registration_reply(folder, csr, "initial")
        registered = json.loads(run("STUDIO_PROVISION", INSTALL, "studio", "provision", "--reply", reply))
        original = Path(registered["credentials"])
        check(original == csr.parent / "credentials", "STUDIO_PROVISIONED_LOCAL_FILES")
        run("STUDIO_PROVISION_REPEATED", INSTALL, "studio", "provision", "--reply", reply)
        original_files = studio_credential_inventory(original)

        updated = studio_registration_reply(folder, csr, "rotated")
        result = subprocess.run([INSTALL, "studio", "provision", "--reply", updated], capture_output=True, timeout=90)
        check(result.returncode != 0, "STUDIO_ROTATION_NO_IN_PLACE_REPLACEMENT")
        rotated = json.loads(run("STUDIO_PROVISION_ROTATION", INSTALL, "studio", "provision", "--reply", updated, "--stage"))
        staged = Path(rotated["credentials"])
        check(rotated["status"] == "staged" and staged != original and staged.parent.name == "rotations" and
              staged.is_relative_to(Path.cwd() / ".local") and staged.stat().st_mode & 0o777 == 0o700,
              "STUDIO_ROTATION_SEPARATE_DIRECTORY")
        check({file.name for file in staged.iterdir()} == set(original_files), "STUDIO_ROTATION_FILE_SET")
        for file in staged.iterdir():
            info = file.stat()
            check((info.st_uid, info.st_gid, info.st_nlink, info.st_mode & 0o777) == (10001, 10001, 1, 0o400),
                  "STUDIO_ROTATION_FILE_PERMISSIONS")
        (updated / "client.pem").write_bytes((updated / "ca.pem").read_bytes())
        result = subprocess.run([INSTALL, "studio", "provision", "--reply", updated, "--stage"], capture_output=True, timeout=90)
        check(result.returncode != 0 and list(staged.parent.iterdir()) == [staged], "STUDIO_ROTATION_WRONG_CSR_REFUSED")
        check(studio_credential_inventory(original) == original_files, "STUDIO_ROTATION_ORIGINAL_UNCHANGED")
    status = json.loads(run("STUDIO_DISABLED", INSTALL, "studio", "status"))
    check(status == {"enabled": False, "supported": True}, "STUDIO_REGISTRATION_IS_NOT_ACTIVATION")


def volumes():
    listing = run("LIST_VOLUMES", "docker", "volume", "ls", "-q",
                  "--filter", f"label=com.docker.compose.project={PROJECT}")
    return set(listing.decode().splitlines())


def storefront_mounts(enabled):
    cid = run("FIND_CORE_FOR_ENTITLEMENTS", INSTALL, "compose", "ps", "-q", "core").decode().strip()
    check(re.fullmatch("[a-f0-9]{64}", cid), "CORE_CONTAINER_ID")
    mounts = json.loads(run("READ_CORE_MOUNTS", "docker", "inspect", "--type", "container",
                            "--format", "{{json .Mounts}}", cid))
    template = {row["Destination"]: row for row in mounts if row["Destination"].startswith("/run/1sell-storefront/")}
    paths = {"/run/1sell-storefront/inputs", "/run/1sell-storefront/ledger"} if enabled else set()
    check(set(template) == paths and all(row["Type"] == "bind" and not row["RW"] for row in template.values()),
          "STOREFRONT_RUNTIME_MOUNTS")


def storefront_import_as_operator():
    state = json.loads(Path(".local/state.json").read_bytes())
    build = state["BUILD_ID"]
    check(state["PROJECT"] == PROJECT and re.fullmatch("[a-f0-9]{16}", build), "ACTIVE_PROJECT")
    check(os.getuid() not in (0, 10001), "DISTINCT_OPERATOR_UID")
    run("ENTITLEMENT_MODULE_AS_OPERATOR", "docker", "run", "--rm", "--network", "none", "--pull", "never",
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", f"{os.getuid()}:{os.getgid()}", "--entrypoint", "python",
        f"{PROJECT}-core:{build}", "-B", "-c", "import src.core.services.storefront_entitlements")


def entitlements():
    storefront_import_as_operator()
    run("STOREFRONT_ENTITLEMENT", *TEMPLATE, "backup")
    storefront_mounts(enabled=True)


def restore():
    password = owner()
    original_identity = identity()
    report = Path(".local/ci-storefront-template.json")
    copy = Path(json.loads(report.read_bytes())["copy"]) if report.is_file() else Path(
        run("BACKUP", INSTALL, "backup").decode().strip())
    check(copy.is_absolute() and copy.is_dir(), "COPY_DIRECTORY")
    run("VERIFY_COPY", INSTALL, "verify-backup", copy)
    key = checkout_mode(True)
    check(key not in (copy / "state.json").read_text() and not (copy / "checkout.key").exists(),
          "BACKUP_HAS_NO_CHECKOUT_KEY")
    expect_refusal("SNAPSHOT_RESTORE_DENIED", b"Cannot replace an active installation", "restore", copy, "--confirm")
    # Down with volumes is restricted to this run's unique project and three volumes.
    check(os.environ.get("RUNNER_KIND") == "github-hosted", "DISPOSABLE_RUNNER")
    state = json.loads(Path(".local/state.json").read_bytes())
    check(state["PROJECT"] == PROJECT and re.fullmatch("[a-f0-9]{16}", state["DATA_ID"]), "PROJECT")
    prefix = f"{PROJECT}_{state['DATA_ID']}_"
    check(volumes() == {prefix + kind for kind in ("postgres", "media", "redis")}, "VOLUME_SCOPE")
    run("DROP_TEST_VOLUMES", INSTALL, "compose", "down", "--volumes", "--remove-orphans")
    check(not volumes(), "EMPTY_STORAGE")
    run("RESTORE", INSTALL, "restore", copy, "--confirm")
    check(checkout_mode(True) != key, "RECOVERY_REGENERATED_KEY")
    schema_check(True)
    check(owner() == password and identity() == original_identity, "RESTORED_PASSWORD_AND_IDENTITY")
    media("RESTORED_MEDIA")
    run("RESTORED_ORDER", *SMOKE, "--verify", "--browser", "--preview")
    if report.is_file():
        storefront_mounts(enabled=False)
        run("RESTORED_STOREFRONT_ENTITLEMENT", *TEMPLATE, "restore")
        storefront_mounts(enabled=True)


def update():
    password = owner()
    for name in ("update", "rollback"):
        run(name.upper(), INSTALL, name, *(["--confirm"] if name == "rollback" else []))
        check(owner() == password, name.upper() + "_PASSWORD")
        schema_check(True)
        media(name.upper() + "_MEDIA")
        run(name.upper() + "_ORDER", *SMOKE, "--verify")


def running_build(manifest):
    state = json.loads(Path(".local/state.json").read_bytes())
    build = state["BUILD_ID"]
    check(state["PROJECT"] == PROJECT and re.fullmatch("[a-f0-9]{16}", build), "ACTIVE_PROJECT")
    installed = Path(".local/releases") / build / "versions.json"
    check(installed.read_bytes() == manifest, "ACTIVE_MANIFEST")
    images = {}
    for component, service in (("1sell-admin", "seller"), ("1sell-core", "core"),
                               ("1sell-storefront", "storefront")):
        cid = run("FIND_" + service.upper(), INSTALL, "compose", "ps", "-q", service).decode().strip()
        check(re.fullmatch("[a-f0-9]{64}", cid), "CONTAINER_ID")
        tag, image = run("INSPECT_" + service.upper(), "docker", "inspect", "--type", "container",
                         "--format", "{{.Config.Image}} {{.Image}}", cid).decode().split()
        check(tag == f"{PROJECT}-{service}:{build}" and re.fullmatch("sha256:[a-f0-9]{64}", image),
              "ACTIVE_" + service.upper())
        check(run("INSPECT_IMAGE_" + service.upper(), "docker", "image", "inspect", "--format", "{{.Id}}", tag)
              .decode().strip() == image, "ACTIVE_IMAGE_" + service.upper())
        images[component] = image
    return images


def check_older_installer(original, reason, *, with_manifest=False):
    (original / ".local").mkdir(mode=0o700)
    state = Path(".local/state.json").read_bytes()
    (original / ".local/state.json").write_bytes(state)
    if with_manifest:
        # A previous installer using the same mode must still reject the new manifest.
        root = Path(".local/releases") / json.loads(state)["BUILD_ID"]
        (original / root).mkdir(parents=True, mode=0o700)
        for name in ("checkout.mode", "compose.yaml", "versions.json"):
            (original / root / name).write_bytes((root / name).read_bytes())
    refused = subprocess.run([original / "install.sh", "compose", "ps"],
                             env={"PATH": os.environ["PATH"], "DOCKER_HOST": "unix:///nonexistent"},
                             stdin=subprocess.DEVNULL, capture_output=True)
    check(refused.returncode and reason in refused.stderr, "OLD_INSTALLER_REFUSED")


def manual_records(*, transfers=1):
    """Compare complete rows privately. Keep values and even their hashes out of CI logs."""
    tables = ("on_prem_manual_payment_settings", "on_prem_manual_payment_snapshots",
              "on_prem_manual_payment_confirmations", "orders", "order_items",
              "agent_stock_reservations", "agent_stock_reservation_items", "stocks")
    columns = [f"(SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text) FROM {name} t)" for name in tables]
    output = run("MANUAL_ROWS", INSTALL, "compose", "exec", "-T", "postgres", "psql", "-XqAt",
                 "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1",
                 "-c", "SET LOCAL timezone='UTC'; SELECT jsonb_build_array(" + ",".join(columns) + ")")
    rows = json.loads(output)
    count = 1 + transfers
    check([len(group) for group in rows] == [1, count, transfers, count, count, count, count, 1],
          "MANUAL_COUNTS")
    check(sorted(item["state"] for item in rows[5]) == ["consumed"] * transfers + ["held"],
          "BOTH_RESERVATIONS")
    return output


def schema_check(upgraded):
    state = json.loads(Path(".local/state.json").read_bytes())
    version = "0100_checkout_refunds" if upgraded else "0093_yookassa_refund_receipts"
    marker = Path(".local/releases") / state.get("MIGRATOR_BUILD_ID", state["BUILD_ID"]) / "schema"
    check(marker.read_text() == version and state.get("INSTALLER_SCHEMA") == version,
          "SCHEMA_MARKER")
    args = [INSTALL, "compose", "exec", "-T", "postgres", "psql", "-XqAt",
            "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1", "-c"]
    check(run("READ_SCHEMA", *args, "SELECT version_num FROM alembic_version").strip() == version.encode(),
          "EXACT_SCHEMA")
    if upgraded:
        check(run("READ_OWNER_REVISION", *args, """
            SELECT count(*) = 1 AND bool_and(revision > 0)
                   AND NOT has_sequence_privilege('onesell_runtime', 'saas_connector_owner_revision_seq', 'USAGE')
            FROM saas_connector_owner_revisions WHERE tenant_id='default'
        """).strip() == b"t", "OWNER_REVISION")
    # Compare locally. Do not send user data, verifiers or hashes to the log.
    return run("READ_ACCOUNTS", *args, """
        SET LOCAL timezone='UTC';
        SELECT jsonb_build_array(
            (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM users t),
            (SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text) FROM seller_memberships t)
        )
    """)


def check_history_project(write):
    project = os.environ["COMPOSE_PROJECT_NAME"]
    allowed = {PROJECT} if write else {PROJECT, PROJECT + "newcopy", PROJECT + "reverted"}
    check(os.environ.get("RUNNER_KIND") == "github-hosted" and project in allowed
          and json.loads(Path(".local/state.json").read_bytes())["PROJECT"] == project,
          "ISOLATED_HISTORY_PROJECT")


def refund_fixture(*, write=False):
    # Synthetic local rows exercise the history that an application rollback
    # must preserve. No provider or payment API is involved.
    check_history_project(write)
    query = """
        SELECT to_jsonb(r) FROM yookassa_refund_receipts r WHERE refund_id='ci-refund';
    """
    if write:
        query = """
            INSERT INTO payments(id,order_id,tenant_id,amount,currency,status,provider)
              SELECT 'ci-payment',id,tenant_id,1250.50,'RUB','succeeded','test'
              FROM orders WHERE tenant_id='default' ORDER BY id LIMIT 1;
            INSERT INTO payment_refunds(id,payment_id,amount,status)
              VALUES ('ci-refund','ci-payment',125.00,'succeeded');
            INSERT INTO yookassa_refund_receipts(refund_id,tenant_id,owner_revision,lines)
              VALUES ('ci-refund','default',1,'[{}]'::jsonb);
        """ + query
    return json.loads(run("REFUND_HISTORY", INSTALL, "compose", "exec", "-T", "postgres", "psql",
                          "-XqAt", "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1", "-c", query))


def receipt_events(status=None):
    """Retain the complete 0100 history and resolve its pending event, without a provider."""
    check_history_project(status is not None)
    query = """
        SELECT jsonb_agg(to_jsonb(e) ORDER BY id) FROM checkout_adapter_receipt_events e;
    """
    if status is not None:
        check(status in ("pending", "succeeded"), "EXPECTED_RECEIPT_STATE")
        query = """
            INSERT INTO checkout_adapter_receipt_events(tenant_id, operation_id, kind, status)
              VALUES ('default','00000000-0000-4000-8000-000000000001','refund','%s');
        """ % status + query
    return json.loads(run("RECEIPT_EVENTS", INSTALL, "compose", "exec", "-T", "postgres", "psql",
                          "-XqAt", "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1", "-c", query))


def upgrade():
    check(os.environ.get("RUNNER_KIND") == "github-hosted", "DISPOSABLE_RUNNER")
    current = Path.cwd()
    original = current.with_name("original")
    candidate = current.with_name("candidate")
    check(not any((p / ".local").exists() for p in (current, candidate)), "CLEAN_TREES")
    before = Path("versions.json").read_bytes()
    after = (candidate / "versions.json").read_bytes()
    old, new = json.loads(before), json.loads(after)
    check(old["release"] == "0.1.47-rc.2" and new["release"] == "0.1.47-rc.3"
          and new["api"] == "0.1.47"
          and hashlib.sha256(before).hexdigest() == "e355c735f1cd8af540b3a7c62baef2de4afc52d504a838e4a2b40f204b20b868"
          and hashlib.sha256(after).hexdigest() == "a2b6d3a53a7486ff8118f3d5de2eedfaeb470a2dfb7145aa80719271e2d70ef0",
          "EXACT_UPGRADE_PAIR")
    run("INSTALL_PREVIOUS", INSTALL)
    baseline = running_build(before)
    original_identity = identity()
    registration = json.loads(run("RC2_STUDIO_REGISTER", INSTALL, "studio", "register"))
    check(registration["installation_id"] == original_identity, "REGISTERED_IDENTITY")
    csr = Path(registration["csr"])
    original_csr = csr.read_bytes()
    original_keys = studio_credential_inventory(csr.parent / "credentials")

    def verify_registration():
        check(json.loads(run("STUDIO_REGISTER_REPEATED", INSTALL, "studio", "register")) == registration
              and csr.read_bytes() == original_csr
              and studio_credential_inventory(csr.parent / "credentials") == original_keys,
              "STUDIO_REGISTRATION_AND_LOCAL_KEYS_RETAINED")

    password = owner()
    run("CREATE_BASELINE_ORDER", *SMOKE, "--create")
    buyer = {"email": "buyer@example.com", "password": secrets.token_urlsafe(34)}
    seller_checkout("seed_buyer", buyer=buyer)
    media("WRITE_BASELINE_MEDIA", write=True)
    checkout_mode(True)
    seller_checkout("configure")
    seller_checkout("transfer")
    sample = manual_records()
    accounts = schema_check(True)
    old_volumes = volumes()
    pre = Path(run("BACKUP_PREVIOUS", INSTALL, "backup").decode().strip())
    run("VERIFY_PREVIOUS", INSTALL, "verify-backup", pre)
    check(pre.is_relative_to(current / ".local"), "BACKUP_LOCATION")

    current.rename(original)
    candidate.rename(current)
    (original / ".local").rename(current / ".local")
    os.chdir(current)
    expect_refusal("NO_MIGRATION_ON_0100", b"Use update without", "update", "--confirm-schema-upgrade")
    run("UPDATE_0100", INSTALL, "update")
    active = running_build(after)
    # Unchanged component inputs may reuse the image ID. running_build checks
    # the exact new build tag for every service, including reused images.
    changed = {name for name in new["components"] if new["components"][name] != old["components"][name]}
    check(changed and all(active[name] != baseline[name] for name in changed), "CHANGED_APPLICATIONS_UPDATED")
    declarations()
    check(old_volumes < volumes(), "PREVIOUS_VOLUMES_RETAINED")
    check(identity() == original_identity, "INSTALLATION_ID_RETAINED")
    verify_registration()
    check(schema_check(True) == accounts, "ACCOUNTS_RETAINED")
    seller_checkout("verify_buyer", buyer=buyer)
    check(manual_records() == sample and owner() == password, "CHECKOUT_RETAINED")
    check_older_installer(original, b"Unrecognized manual checkout build", with_manifest=True)
    checkout_mode(True)
    filtered_checkout()
    media("UPDATE_MEDIA")
    seller_checkout("transfer")
    before_edit = manual_records(transfers=2)
    seller_checkout("edit")
    updated = manual_records(transfers=2)
    check(updated != before_edit, "POST_UPDATE_POLICY_CHANGED")
    expect_refusal("NO_PREVIOUS_RESTORE", b"matching installer release", "restore", pre, "--confirm")
    receipt = refund_fixture(write=True)
    check(receipt["refund_id"] == "ci-refund", "HISTORY_CREATED_AFTER_UPGRADE")
    check([event["status"] for event in receipt_events("pending")] == ["pending"], "PENDING_RECEIPT")
    expect_refusal("PENDING_RECEIPT_BLOCKS_ROLLBACK", b"pending adapter receipts", "rollback", "--confirm")
    events = receipt_events("succeeded")
    check([event["status"] for event in events] == ["pending", "succeeded"], "SETTLED_RECEIPT")
    before_rollback = volumes()
    run("ROLLBACK_APPS_ONLY", INSTALL, "rollback", "--confirm")
    check(running_build(before) == baseline and before_rollback < volumes(), "PREVIOUS_IMAGES_NEW_VOLUMES")
    check(identity() == original_identity, "ROLLBACK_SAME_IDENTITY")
    check(schema_check(True) == accounts and owner() == password, "ROLLBACK_ACCOUNTS")
    verify_registration()
    seller_checkout("verify_buyer", buyer=buyer)
    check(manual_records(transfers=2) == updated and refund_fixture() == receipt, "ROLLBACK_KEPT_LATEST_CHECKOUT_AND_REFUND")
    check(receipt_events() == events, "ROLLBACK_KEPT_SETTLED_HISTORY")
    checkout_mode(True)
    filtered_checkout()
    media("ROLLBACK_MEDIA")
    seller_checkout("check")
    latest = Path(run("BACKUP_ROLLBACK", INSTALL, "backup").decode().strip())
    run("VERIFY_ROLLBACK", INSTALL, "verify-backup", latest)
    check((latest / "versions.json").read_bytes() == before, "BACKUP_MATCHES_ROLLBACK_APPLICATION")
    expect_refusal("ROLLED_BACK_REQUIRES_RC2", b"Release changed", "install")
    run("RETURN_0100", INSTALL, "rollback", "--confirm")
    check(running_build(after) == active and manual_records(transfers=2) == updated, "REPEAT_WITHOUT_DATA_LOSS")
    check(schema_check(True) == accounts and owner() == password, "RETURN_ACCOUNTS")
    check(identity() == original_identity and refund_fixture() == receipt, "RETURN_IDENTITY_AND_REFUND")
    verify_registration()

    check(receipt_events() == events, "RETURN_KEPT_SETTLED_HISTORY")
    media("RETURN_MEDIA")
    seller_checkout("check")
    post = Path(run("BACKUP_CURRENT", INSTALL, "backup").decode().strip())
    run("VERIFY_CURRENT", INSTALL, "verify-backup", post)
    check((post / "versions.json").read_bytes() == after, "BACKUP_MATCHES_CURRENT_APPLICATION")
    # Keep the application and database volumes intact. Restore each backup
    # under its own matched installer, with just one project serving at a time.
    run("STOP_CANDIDATE", INSTALL, "compose", "down")
    check(old_volumes < volumes(), "BOTH_VOLUME_SETS_RETAINED")
    shutil.copytree(current, candidate, ignore=shutil.ignore_patterns(".local"))
    os.chdir(candidate)

    def recover_latest(suffix, path):
        os.environ["COMPOSE_PROJECT_NAME"] = PROJECT + suffix
        run("RESTORE_" + suffix.upper(), INSTALL, "restore", path, "--confirm", "--renew-tls")
        check(schema_check(True) == accounts and owner() == password, "ACCOUNTS_RECOVERED")
        check(manual_records(transfers=2) == updated and refund_fixture() == receipt and receipt_events() == events,
              "CHECKOUT_AND_HISTORY_RECOVERED")
        seller_checkout("verify_buyer", buyer=buyer)
        seller_checkout("check")
        media("MEDIA_RECOVERED")
        run("STOP_RECOVERY", INSTALL, "compose", "down")

    recover_latest("newcopy", post)
    os.chdir(original)
    # check_older_installer left only a rejected synthetic settings file and build metadata.
    (original / ".local/state.json").unlink()
    os.environ["COMPOSE_PROJECT_NAME"] = PROJECT + "reverted"
    rejected = subprocess.run([INSTALL, "restore", post, "--confirm"], stdin=subprocess.DEVNULL,
                              capture_output=True)
    check(rejected.returncode == 1 and b"current schema marker" in rejected.stderr
          and not (original / ".local/state.json").exists(), "RC2_REFUSES_RC3")
    recover_latest("reverted", latest)
    oldcopy = original.with_name("oldcopy")
    shutil.copytree(original, oldcopy, ignore=shutil.ignore_patterns(".local"))
    os.chdir(oldcopy)
    os.environ["COMPOSE_PROJECT_NAME"] = PROJECT + "recovery"
    run("RESTORE_RC2", INSTALL, "restore", pre, "--confirm")
    recovered_identity = identity()
    check(recovered_identity != original_identity and recovered_identity == identity(), "SEPARATE_RECOVERY_IDENTITY")
    check(schema_check(True) == accounts, "RC2_ACCOUNTS_RECOVERED")
    seller_checkout("verify_buyer", buyer=buyer)
    check(manual_records() == sample and owner() == password, "RC2_CHECKOUT_RECOVERED")
    media("RC2_MEDIA_RECOVERED")
    # The pre-update fixture still has exactly two orders.
    seller_checkout("recovered")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        check(os.getenv("GITHUB_ACTIONS") == "true" and re.fullmatch("onesell[0-9]+x[0-9]+", PROJECT)
              and Path.cwd() == Path(os.environ["RUNNER_TEMP"]).resolve() / "onesell", "CI_CONTEXT")
        {"install": install, "restore": restore, "update": update, "upgrade": upgrade,
         "entitlements": entitlements}[sys.argv[1]]()
    except Exception:
        raise SystemExit("FAIL UNEXPECTED_CHECK_ERROR") from None
