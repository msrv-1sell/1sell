"""Private, disposable installation checks for GitHub-hosted runners."""

from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys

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
        if re.fullmatch(rb"EXTENSIONS_(390|1440)_(WIZARD|PROFILES|FILTERS|PAID_LISTINGS|GALLERY|VERIFIED)", line):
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
        if service in ("core", "storefront"):
            check(env.get("ON_PREM_CHECKOUT_ENABLED") == str(int(enabled))
                  and env.get("ON_PREM_CHECKOUT_SECRET", "") == secret, "SERVER_CHECKOUT_SETTINGS")
        else:
            check("ON_PREM_CHECKOUT_SECRET" not in env and "ON_PREM_CHECKOUT_ENABLED" not in env,
                  "NO_CHECKOUT_IN_OTHER_SERVICES")
    return secret


def expect_checkout_refusal(code, *command):
    state = Path(".local/state.json").read_bytes()
    before = volumes()
    result = subprocess.run([INSTALL, *command, "--confirm"], stdin=subprocess.DEVNULL, capture_output=True)
    check(result.returncode == 1 and b"Cannot replace checkout history." in result.stderr
          and b"Quiescing writers." not in result.stderr, code)
    check(Path(".local/state.json").read_bytes() == state and volumes() == before, code + "_UNCHANGED")


def seller_checkout(action):
    state = json.loads((Path(os.environ["RUNNER_TEMP"]) / "1sell-smoke.json").read_bytes())
    payload = json.dumps([json.loads(Path(".local/owner.json").read_bytes()), state, action])
    command = [INSTALL, "compose", "exec", "-T", "core", "python", "-IB", "-c",
               Path("tests/manual_checkout.py").read_text()]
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


def install():
    check(not Path(".local").exists(), "EMPTY_INSTALLATION")
    run("CONFIG", INSTALL, "check-config")
    run("SOURCES", INSTALL, "verify-sources")
    run("INSTALL", INSTALL)
    key = checkout_mode(True)
    original = owner()
    flow = os.environ.get("CHECKOUT_FLOW")
    check(flow in {"direct", "retry"}, "CHECKOUT_FLOW")
    run("PRODUCT_ORDER", *SMOKE, "--create", "--browser", *(["--retry"] if flow == "retry" else []))
    media("WRITE_MEDIA", write=True)
    filtered_checkout()
    run("REPEAT_INSTALL", INSTALL)
    check(checkout_mode(True) == key, "REPEAT_KEEPS_KEY")
    check(owner() == original, "SAME_PASSWORD")
    run("ORDER_AFTER_REPEAT", *SMOKE, "--verify")
    run("ROTATE_PASSWORD", INSTALL, "rotate-password")
    check(owner() != original, "NEW_PASSWORD")
    run("ORDER_AFTER_ROTATION", *SMOKE, "--verify")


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
    report = Path(".local/ci-storefront-template.json")
    copy = Path(json.loads(report.read_bytes())["copy"]) if report.is_file() else Path(
        run("BACKUP", INSTALL, "backup").decode().strip())
    check(copy.is_absolute() and copy.is_dir(), "COPY_DIRECTORY")
    run("VERIFY_COPY", INSTALL, "verify-backup", copy)
    key = checkout_mode(True)
    check(key not in (copy / "state.json").read_text() and not (copy / "checkout.key").exists(),
          "BACKUP_HAS_NO_CHECKOUT_KEY")
    expect_checkout_refusal("SNAPSHOT_RESTORE_DENIED", "restore", copy)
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
    check(owner() == password, "RESTORED_PASSWORD")
    media("RESTORED_MEDIA")
    run("RESTORED_ORDER", *SMOKE, "--verify", "--browser")
    if report.is_file():
        storefront_mounts(enabled=False)
        run("RESTORED_STOREFRONT_ENTITLEMENT", *TEMPLATE, "restore")
        storefront_mounts(enabled=True)


def update():
    password = owner()
    for name in ("update", "rollback"):
        run(name.upper(), INSTALL, name, *(["--confirm"] if name == "rollback" else []))
        check(owner() == password, name.upper() + "_PASSWORD")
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
        images[component] = image
    return images


def protected_rollback(manifest, smoke, previous_images, previous_manifest):
    """Run only on this workflow's disposable project, after a successful clean rollback."""
    check(os.environ.get("RUNNER_KIND") == "github-hosted", "DISPOSABLE_RUNNER")
    run("REPEAT_UPGRADE", INSTALL, "update", "--enable-checkout", "--confirm")
    checkout_mode(True)
    baseline = running_build(manifest)
    copy = Path(run("BACKUP_WITHOUT_EVIDENCE", INSTALL, "backup").decode().strip())
    run("VERIFY_COPY", INSTALL, "verify-backup", copy)
    state = Path(".local/state.json").read_bytes()
    storage = volumes()
    psql = (INSTALL, "compose", "exec", "-T", "postgres", "psql", "-XqAt", "-U", "postgres",
            "-d", "onesell", "-v", "ON_ERROR_STOP=1", "-c")
    run("FIXTURE_OTHER_SHOP", *psql, """
        INSERT INTO tenants(id, name) VALUES ('fixture-other', 'Synthetic');
        INSERT INTO hosting_legal_verifications
            (id, tenant_id, plan, sequence, evidence_sha256, signer_sha256, claims)
        VALUES (gen_random_uuid(), 'fixture-other', 'pro', 1, repeat('a',64), repeat('b',64), '{}');
    """)
    run("SETTLEMENT_FIXTURE", *psql, """
        WITH invoice AS (
            INSERT INTO hosting_invoices (id, tenant_id, external_number, plan, amount_kopecks, period_start, period_end)
            VALUES (gen_random_uuid(), 'fixture-other', 'synthetic', 'pro', 100, now(), now() + interval '30 days')
            RETURNING id, tenant_id
        )
        INSERT INTO hosting_invoice_settlements
            (id, tenant_id, invoice_id, operation, bank_operation_id, amount_kopecks, booked_at, evidence_sha256, signer_sha256)
        SELECT gen_random_uuid(), tenant_id, id, 'receipt', 'fixture-transaction', 100, now(),
               repeat('c', 64), repeat('d', 64) FROM invoice;
    """)

    def journal():
        rows = run("JOURNAL", *psql, """
            SET LOCAL timezone = 'UTC';
            SELECT to_jsonb(v) FROM hosting_legal_verifications v WHERE tenant_id='fixture-other'
            UNION ALL
            SELECT to_jsonb(s) FROM hosting_invoice_settlements s WHERE tenant_id='fixture-other'
            ORDER BY 1;
        """).splitlines()
        check(len(rows) == 2, "BOTH_EVIDENCE_TABLES")
        return rows

    evidence = journal()
    result = subprocess.run([INSTALL, "restore", copy, "--confirm"], stdin=subprocess.DEVNULL, capture_output=True)
    check(result.returncode == 1 and b"Cannot replace hosting evidence." in result.stderr
          and b"Quiescing writers." not in result.stderr, "RESTORE_DENIED")
    check(Path(".local/state.json").read_bytes() == state and volumes() == storage
          and running_build(manifest) == baseline, "RESTORE_UNCHANGED")
    check(journal() == evidence, "EVIDENCE_RETAINED")
    run("ROLLBACK_WITH_EVIDENCE", INSTALL, "rollback", "--confirm", "--allow-unfiltered-core")
    check(running_build(previous_manifest) == previous_images, "PREVIOUS_IMAGES_WITH_EVIDENCE")
    check(journal() == evidence, "ROLLBACK_EVIDENCE_RETAINED")
    run("ORDER_AFTER_PROTECTED_ROLLBACK", sys.executable, "-IB", smoke, "--verify")
    media("MEDIA_AFTER_PROTECTED_ROLLBACK")
    run("REVOCATION_AFTER_PROTECTED_ROLLBACK", *TEMPLATE, "rollback")
    run("REAPPLY_WITH_EVIDENCE", INSTALL, "update", "--enable-checkout", "--confirm")
    running_build(manifest)
    check(journal() == evidence, "UPDATE_EVIDENCE_RETAINED")
    run("PROTECTED_ORDER", sys.executable, "-IB", smoke, "--verify")
    media("PROTECTED_MEDIA")
    run("PROTECTED_REVOCATION", *TEMPLATE, "rollback")
    filtered_checkout()
    seller_checkout("configure")
    expect_checkout_refusal("SETTINGS_ROLLBACK_DENIED", "rollback")
    seller_checkout("transfer")
    expect_checkout_refusal("CONFIRMED_ROLLBACK_DENIED", "rollback")
    check(journal() == evidence, "BOTH_JOURNALS_RETAINED")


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


def manual_records():
    """Compare complete rows privately. Keep values and even their hashes out of CI logs."""
    tables = ("on_prem_manual_payment_settings", "on_prem_manual_payment_snapshots",
              "on_prem_manual_payment_confirmations", "orders", "order_items",
              "agent_stock_reservations", "agent_stock_reservation_items", "stocks")
    columns = [f"(SELECT jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text) FROM {name} t)" for name in tables]
    output = run("MANUAL_ROWS", INSTALL, "compose", "exec", "-T", "postgres", "psql", "-XqAt",
                 "-U", "postgres", "-d", "onesell", "-v", "ON_ERROR_STOP=1",
                 "-c", "SET LOCAL timezone='UTC'; SELECT jsonb_build_array(" + ",".join(columns) + ")")
    rows = json.loads(output)
    check([len(group) for group in rows] == [1, 2, 1, 2, 2, 2, 2, 1], "MANUAL_COUNTS")
    check(sorted(item["state"] for item in rows[5]) == ["consumed", "held"], "BOTH_RESERVATIONS")
    return output


def upgrade_manual(original, before, after, baseline, password, *, unfiltered):
    """Keep the original held order and a second paid order across both directions."""
    checkout_mode(True, previous=unfiltered)
    seller_checkout("configure")
    seller_checkout("transfer")
    sample = manual_records()
    run("UPDATE_MANUAL", INSTALL, "update")
    active = running_build(after)
    check(active["1sell-admin"] != baseline["1sell-admin"], "CHANGED_ADMIN")
    if unfiltered:
        check(active["1sell-core"] != baseline["1sell-core"], "CHANGED_CORE")
    checkout_mode(True)
    if unfiltered:
        check_older_installer(original, b"Unknown checkout format.")
    else:
        check_older_installer(original, b"Unrecognized manual checkout build.", with_manifest=True)
    filtered_checkout()
    check(manual_records() == sample, "MANUAL_UPGRADE_RETAINED")
    # Change policy on the new version. Restoring a pre-upgrade dump would lose this edit.
    seller_checkout("edit")
    updated = manual_records()
    check(updated != sample, "POST_UPDATE_POLICY_CHANGED")
    if unfiltered:
        state = Path(".local/state.json").read_bytes()
        storage = volumes()
        rejected = subprocess.run([INSTALL, "rollback", "--confirm"], stdin=subprocess.DEVNULL, capture_output=True)
        check(rejected.returncode == 1 and b"--allow-unfiltered-core" in rejected.stderr
              and b"Quiescing writers." not in rejected.stderr, "UNFILTERED_ROLLBACK_BLOCKED")
        check(Path(".local/state.json").read_bytes() == state and volumes() == storage
              and running_build(after) == active, "UNFILTERED_ROLLBACK_UNCHANGED")
    run("MANUAL_ROLLBACK", INSTALL, "rollback", "--confirm", *(["--allow-unfiltered-core"] if unfiltered else []))
    check(running_build(before) == baseline, "PREVIOUS_MANUAL_IMAGES")
    checkout_mode(True, previous=unfiltered)
    if not unfiltered:
        filtered_checkout()
    seller_checkout("check")
    check(manual_records() == updated and owner() == password, "MANUAL_ROLLBACK_RETAINED")
    media("MANUAL_ROLLBACK_MEDIA")
    run("REAPPLY_MANUAL", INSTALL, "update")
    running_build(after)
    checkout_mode(True)
    seller_checkout("check")
    filtered_checkout()
    check(manual_records() == updated and owner() == password, "MANUAL_REAPPLY_RETAINED")
    media("MANUAL_REAPPLY_MEDIA")


def upgrade():
    # Keep the original API test and state format throughout. Never recreate the order.
    current = Path.cwd()
    original = current.with_name("original")
    candidate = current.with_name("candidate")
    check(not any((p / ".local").exists() for p in (current, candidate)), "CLEAN_TREES")
    before = Path("versions.json").read_bytes()
    after = (candidate / "versions.json").read_bytes()
    old, new = json.loads(before), json.loads(after)
    check(old["release"] in {"0.1.45-rc.2", "0.1.45-rc.3", "0.1.45-rc.4", "0.1.45-rc.5"}
          and new["release"] != old["release"], "ROLLBACK_BASE")
    changed = [key for key, pin in old["components"].items() if pin != new["components"][key]]
    check(old["release"] != new["release"] and changed, "DISTINCT_COMPONENT_RELEASES")
    if old["release"] == "0.1.45-rc.5":
        check(changed == ["1sell-admin"] and old["api"] == new["api"]
              and old["components"].keys() == new["components"].keys(), "ADMIN_ONLY")
    run("INSTALL_PREVIOUS", INSTALL)
    baseline = running_build(before)
    password = owner()
    run("CREATE_BASELINE_ORDER", *SMOKE, "--create")
    media("WRITE_BASELINE_MEDIA", write=True)

    # Replace the installer in place without carrying obsolete scripts into the new release.
    current.rename(original)
    candidate.rename(current)
    (original / ".local").rename(current / ".local")
    os.chdir(current)
    if old["release"] in {"0.1.45-rc.4", "0.1.45-rc.5"}:
        upgrade_manual(original, before, after, baseline, password, unfiltered=old["release"] == "0.1.45-rc.4")
        return
    for action, manifest in (("update", after), ("rollback", before)):
        run(action.upper(), INSTALL, action, *(["--confirm"] if action == "rollback" else []))
        images = running_build(manifest)
        if action == "update":
            checkout_mode(False)
            seller_checkout("legacy")
            check_older_installer(original, b"Unexpected settings.")
            check(all(images[k] != baseline[k] for k in changed), "NEW_COMPONENT_IMAGES")
            storefront_import_as_operator()
            run("CANDIDATE_STOREFRONT_ENTITLEMENT", *TEMPLATE, "exercise")
            storefront_mounts(enabled=True)
        else:
            check(images == baseline, "ORIGINAL_IMAGES")
            storefront_mounts(enabled=True)
            run("ROLLED_BACK_STOREFRONT_ENTITLEMENT", *TEMPLATE, "rollback")
        check(owner() == password, action.upper() + "_PASSWORD")
        media(action.upper() + "_MEDIA")
        run(action.upper() + "_ORIGINAL_ORDER", sys.executable, "-IB",
            original / "tests/smoke.py", "--verify")
    protected_rollback(after, original / "tests/smoke.py", baseline, before)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        check(os.getenv("GITHUB_ACTIONS") == "true" and re.fullmatch("onesell[0-9]+x[0-9]+", PROJECT)
              and Path.cwd() == Path(os.environ["RUNNER_TEMP"]).resolve() / "onesell", "CI_CONTEXT")
        {"install": install, "restore": restore, "update": update, "upgrade": upgrade,
         "entitlements": entitlements}[sys.argv[1]]()
    except Exception:
        raise SystemExit("FAIL UNEXPECTED_CHECK_ERROR") from None
