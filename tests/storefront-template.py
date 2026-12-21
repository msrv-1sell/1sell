"""Exercise the synthetic Studio Pro entitlement on a disposable installation."""

import base64
from contextlib import closing
import hashlib
from http.client import HTTPConnection, HTTPSConnection
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import time
import uuid

COMMAND = ("./install.sh", "storefront-template")
ROOT = Path(".local/storefront-entitlements")
PROOF = Path(".local/ci-storefront-template.json")
SHOP = "/api/v1/seller/shops/default"
BRAND = "Fixture Studio"


def require(condition, label):
    if not condition:
        raise SystemExit(label)


def stage(name):
    print(f"TEMPLATE_STAGE_{name}", file=sys.stderr, flush=True)


def local(*command, data=None, expected=0):
    result = subprocess.run(command, input=data or b"", capture_output=True, timeout=300)
    if expected:
        require(result.returncode == expected, "EXPECTED_REJECTION")
    else:
        if result.returncode:
            for line in result.stderr.splitlines():
                if line in {b"TEMPLATE_COMMAND_IMAGE", b"TEMPLATE_COMMAND_MOUNT", b"TEMPLATE_COMMAND_CONTAINER_START",
                            b"TEMPLATE_COMMAND_ACCESS", b"TEMPLATE_COMMAND_KEY", b"TEMPLATE_COMMAND_CORE_MODULE",
                            b"TEMPLATE_COMMAND_CORE", b"TEMPLATE_COMMAND_DOCKER", b"TEMPLATE_COMMAND_RESPONSE",
                            b"CORE_RESPONSE", b"EXTENSION_COMPATIBILITY", b"STOREFRONT_SELECTABLE",
                            b"STOREFRONT_ERROR_CODE", b"PUBLICATION_DATA", b"PUBLICATION_VERSION"}:
                    raise SystemExit(line.decode())
            if b"Starting services and verifying HTTPS." in result.stderr.splitlines():
                raise SystemExit("TEMPLATE_COMMAND_START_SERVICES")
            raise SystemExit("LOCAL_COMMAND")
    return result.stdout


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def signed(private_key, claims):
    def b64(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")
    message = b"1sell-storefront-v1." + b64(canonical(claims))
    signature = local("openssl", "dgst", "-sha256", "-sign", private_key, data=message)
    return message + b"." + b64(signature)


def probe(request):
    credentials, operation, expected = request

    def call(method, path, body=None, token=None, status=200):
        with closing(HTTPConnection("127.0.0.1", 8000, timeout=20)) as conn:
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            conn.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = conn.getresponse()
            require(response.status == status, "CORE_RESPONSE")
            return json.load(response)

    token = call("POST", "/api/v1/auth/login", credentials)["access_token"]
    if operation == "card":
        compatibility = call("GET", SHOP + "/access", token=token)["extension_compatibility"]
        require(compatibility == {"core": expected["api"], "connector_api": "1", "appearance": "appearance-v1"},
                "EXTENSION_COMPATIBILITY")
    cards = call("GET", SHOP + "/appearance/storefronts", token=token)["items"]
    card, = (item for item in cards if item["id"] == "studio-pro")
    selectable = card.pop("selectable", False)
    require(selectable is expected["selectable"], "STOREFRONT_SELECTABLE")
    if operation in ("publish", "deny"):
        state = call("GET", SHOP + "/appearance", token=token)
        change = {"expected_draft_version": state["draft_version"], "settings": {
            "storefront_id": card["id"], "storefront_version": card["version"], "brand": BRAND,
        }}
        draft = call("PUT", SHOP + "/appearance/draft", change, token, status=200 if operation == "publish" else 422)
        if operation == "deny":
            error = draft.get("error", draft.get("detail", {}))
            require(error.get("code") == "appearance_storefront_unavailable", "STOREFRONT_ERROR_CODE")
        else:
            call("POST", SHOP + "/appearance/publish", {
                "draft_version": draft["draft_version"],
                "expected_published_version": draft["published_version"], "confirmed": True,
            }, token)
    if expected.get("published"):
        state = call("GET", SHOP + "/appearance", token=token)
        require(state["published"]["brand"] == BRAND and state["published"]["storefront_id"] == card["id"]
                and state["published_version"] in {row["version"] for row in state["history"]},
                "PUBLICATION_DATA")
        if expected.get("version"):
            require(state["published_version"] == expected["version"], "PUBLICATION_VERSION")
        return state["published_version"]
    return card


def core(operation, selectable, **expected):
    owner = json.loads(Path(".local/owner.json").read_bytes())
    return json.loads(local("./install.sh", "compose", "exec", "-T", "core", "python", "-IB",
                            "-c", Path(__file__).read_text(), "probe",
                            data=canonical([owner, operation, {"selectable": selectable, **expected}])))


def public(layout, *, published=False):
    port = int(json.loads(Path(".local/state.json").read_bytes())["STORE_PORT"])
    context = ssl.create_default_context(cafile=".local/tls/server.crt")
    with closing(HTTPSConnection("localhost", port, context=context, timeout=20)) as conn:
        conn.request("GET", "/api/appearance")
        response = conn.getresponse()
        require(response.status == 200, "PUBLIC_APPEARANCE_RESPONSE")
        appearance = json.load(response)
        require(appearance["layout"] == layout, "PUBLIC_LAYOUT")
        if published:
            require(appearance["settings"]["brand"] == BRAND, "PUBLIC_SETTINGS")


def ledger_digest():
    return hashlib.sha256((ROOT / "ledger/state.json").read_bytes()).hexdigest()


def exercise(backup):
    stage("BASELINE")
    require(not PROOF.exists() and not ROOT.exists(), "DISPOSABLE_ENTITLEMENT_STATE")
    api_version = json.loads(Path("versions.json").read_bytes())["api"]
    card = core("card", False, api=api_version)
    public("standard")
    identity = json.loads(local("./install.sh", "identity"))
    require(set(identity) == {"installation_id"} and uuid.UUID(identity["installation_id"]).version == 4
            and json.loads(local("./install.sh", "identity")) == identity, "PERSISTENT_INSTALLATION_ID")
    with tempfile.TemporaryDirectory(dir=".local") as folder:
        folder = Path(folder)
        private_key = folder / "test-rsa.key"
        public_key = folder / "test-rsa.pem"
        stage("SYNTHETIC_KEY")
        local("openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", private_key)
        local("openssl", "pkey", "-in", private_key, "-pubout", "-out", public_key)
        stage("INITIALIZE")
        trust = json.loads(local(*COMMAND, "init", "--publisher-id", "studio-ci", "--public-key", public_key))
        require(trust["publisher_id"] == "studio-ci" and trust["installation_id"] == identity["installation_id"],
                "SHARED_INSTALLATION_ID")
        require(json.loads(local(*COMMAND, "identity")) == {**trust, "enabled": True}, "INSTALLATION_IDENTITY")
        now = int(time.time())
        claims = {
            **trust, "license_id": str(uuid.uuid4()), "tenant_id": "default", "purchase_id": 1,
            "storefront_id": card["id"], "storefront_version": card["version"],
            "storefront_sha256": hashlib.sha256(canonical(card)).hexdigest(),
            "status": "active", "sequence": 1, "issued_at": now - 60,
            "valid_until": now + 2400, "expires_at": now + 7200,
        }
        claim = signed(private_key, claims)
        stage("FIRST_IMPORT")
        local(*COMMAND, "import", data=signed(private_key, {**claims, "installation_id": str(uuid.uuid4())}), expected=1)
        local(*COMMAND, "import", data=signed(private_key, {**claims, "valid_until": now - 1}), expected=1)
        require(json.loads(local(*COMMAND, "import", data=claim))["status"] == "imported", "INITIAL_ENTITLEMENT")
        require(json.loads(local(*COMMAND, "import", data=claim))["status"] == "unchanged", "IDENTICAL_REPEAT")
        stage("PUBLISH")
        core("publish", True)
        public("editorial", published=True)

        stage("RENEW")
        updated = {**card, "version": "1.0.1", "preset": {**card["preset"], "accent": "#392DA0"}}
        card_path = folder / "card.json"
        card_path.write_bytes(canonical(updated))
        renewal = {**claims, "sequence": 2, "issued_at": now - 30, "valid_until": now + 3000,
                   "storefront_version": updated["version"], "storefront_sha256": hashlib.sha256(canonical(updated)).hexdigest()}
        document = folder / "renewal.signed"
        document.write_bytes(signed(private_key, renewal))
        digest = ledger_digest()
        local(*COMMAND, "import", document, expected=1)
        require(ledger_digest() == digest, "MISMATCH_PRESERVES_LEDGER")
        require(json.loads(local(*COMMAND, "import", document, "--card", card_path))["status"] == "imported",
                "REPLACE_WITH_SIGNED_CARD")
        publication = core("publish", True, published=True)
        public("editorial", published=True)
        if backup:
            stage("BACKUP")
        copy = local("./install.sh", "backup").decode().strip() if backup else None
        stage("REVOKE")
        revocation = signed(private_key, {**renewal, "status": "revoked", "sequence": 3, "issued_at": now})
        require(json.loads(local(*COMMAND, "import", data=revocation))["status"] == "imported", "REVOCATION")
        require(json.loads(local(*COMMAND, "import", data=revocation))["status"] == "unchanged", "REVOCATION_REPEAT")
        digest = ledger_digest()
        local(*COMMAND, "import", document, expected=1)
        local(*COMMAND, "import", "--card", card_path, data=claim, expected=1)
        require(ledger_digest() == digest, "REPLAY_PRESERVES_REVOCATION")
        core("deny", False, published=True, version=publication)
        public("standard", published=True)
        PROOF.write_bytes(canonical({"copy": copy, "ledger": digest, "publication": publication, "identity": identity}))


def verify_restored():
    stage("RESUME_AFTER_RESTORE")
    saved = json.loads(PROOF.read_bytes())
    require(json.loads(local("./install.sh", "identity")) == saved["identity"], "RESTORE_RETAINS_INSTALLATION_ID")
    require(json.loads(local(*COMMAND, "identity"))["enabled"] is False, "RESTORE_SUSPENDED")
    require(ledger_digest() == saved["ledger"], "RESTORE_RETAINS_OPERATOR_LEDGER")
    public("standard", published=True)
    local(*COMMAND, "resume", "--confirm-current-ledger")
    core("deny", False, published=True, version=saved["publication"])
    public("standard", published=True)
    require(ledger_digest() == saved["ledger"], "RESUME_RETAINS_OPERATOR_LEDGER")


def verify_rollback():
    stage("VERIFY_ROLLBACK")
    saved = json.loads(PROOF.read_bytes())
    require(json.loads(local("./install.sh", "identity")) == saved["identity"], "ROLLBACK_RETAINS_INSTALLATION_ID")
    require(ledger_digest() == saved["ledger"], "ROLLBACK_RETAINS_OPERATOR_LEDGER")
    require(json.loads(local(*COMMAND, "identity"))["enabled"] is True, "ROLLBACK_ENTITLEMENT_MOUNTS")
    core("deny", False, published=True, version=saved["publication"])
    public("standard", published=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        operation = sys.argv[1]
        if operation == "probe":
            print(json.dumps(probe(json.load(sys.stdin))))
        else:
            require(os.getenv("GITHUB_ACTIONS") == "true", "DISPOSABLE_CI_ONLY")
            {"exercise": lambda: exercise(backup=False), "backup": lambda: exercise(backup=True),
             "restore": verify_restored, "rollback": verify_rollback}[operation]()
    except Exception:
        raise SystemExit("STOREFRONT_TEMPLATE_CHECK_FAILED") from None
