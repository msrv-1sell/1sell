"""Private Compose overlay for an already provisioned Studio installation."""

import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit

from studio_package import need


SECRET_MOUNT = "/run/secrets/1sell-studio/"
CORE_UID = 10001
CONFIG_BYTES = 64 * 1024
FILES = {
    "STUDIO_RELEASE_PUBLIC_KEY_FILE": "publisher.pem",
    "STUDIO_RELEASE_PINS_FILE": "pins.json",
    "STUDIO_RELEASE_MTLS_CA_FILE": "ca.pem",
    "STUDIO_RELEASE_MTLS_CERT_FILE": "client.pem",
    "STUDIO_RELEASE_MTLS_KEY_FILE": "client.key",
    "STUDIO_RELEASE_MTLS_OWNER_REF_KEY_FILE": "owner-ref.key",
}
WITNESS = {"STUDIO_RELEASE_MTLS_LOCAL_WITNESS_TOKEN_FILE": "local-witness.key"}
IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"


def settings(value, identity):
    need(value.keys() == {"installation_id", "service_id", "origin", "stores"}
         and value["installation_id"] == identity and isinstance(value["service_id"], str)
         and re.fullmatch(IDENTIFIER, value["service_id"]), "Invalid or different Studio installation.")
    stores = value["stores"]
    need(type(stores) is list and stores
         and all(isinstance(s, str) and re.fullmatch(IDENTIFIER, s) for s in stores)
         and len(set(stores)) == len(stores), "Register a nonempty list of distinct Studio store IDs.")
    origin = value["origin"]
    need(isinstance(origin, str) and re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]{1,5})?/?", origin), "Invalid Studio mTLS origin.")
    parsed = urlsplit(origin)
    need(parsed.hostname and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                                 for part in parsed.hostname.split("."))
         and (parsed.port is None or parsed.port > 0), "Invalid Studio mTLS host or port.")
    return value


def credential_paths(root):
    need(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir(),
         "Use a dedicated absolute Studio credential directory.")
    info = root.stat()
    need(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
         "Use a private owner-only Studio credential directory (0700).")
    entries = {p.name for p in root.iterdir()}
    files = FILES | (WITNESS if "local-witness.key" in entries else {})
    need(entries == set(files.values()), "Unexpected or missing Studio credentials.")
    for key, name in files.items():
        path = root / name
        info = path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and (info.st_uid, info.st_gid) == (CORE_UID, CORE_UID)
             and stat.S_IMODE(info.st_mode) in {0o400, 0o600} and 0 < info.st_size <= 128*1024,
             "Studio credential files must be regular files owned by UID:GID 10001:10001 with mode 0400 or 0600.")
        yield key, path


def mount(source, target):
    return {"type": "bind", "source": str(source).replace("$", "$$"), "target": target,
            "read_only": True, "bind": {"create_host_path": False}}


def override(config, creds, version, runtime):
    key_values = list(credential_paths(creds))
    files = {key: SECRET_MOUNT + path.name for key, path in key_values}
    transport = {
        "STUDIO_DESIGN_ENABLED": "1",
        "STUDIO_RELEASE_ENABLED": "1",
        "STUDIO_RELEASE_MTLS_ENABLED": "1",
        "STUDIO_RELEASE_MTLS_REGISTERED_STORES_ENABLED": "1",
        "STUDIO_RELEASE_MTLS_REGISTERED_STORES": json.dumps(config["stores"], separators=(",", ":")),
        "STUDIO_RELEASE_MTLS_VERSION": version,
        "STUDIO_RELEASE_MTLS_ORIGIN": config["origin"],
        "STUDIO_RELEASE_SERVICE_ID": config["service_id"],
        "STUDIO_RELEASE_INSTALLATION_ID": config["installation_id"],
    } | files
    volumes = [mount(path, files[key]) for key, path in key_values]
    worker_volumes = [mount(path, files[key]) for key, path in key_values if key not in WITNESS]
    need(all(p.is_dir() and not p.is_symlink() for p in (runtime, runtime / ".next", runtime / "studio-pro")),
         "Missing verified Studio runtime.")
    return {"services": {
        "core": {"environment": transport, "volumes": volumes, "networks": ["studio_outbound"]},
        "worker": {"environment": {key: value for key, value in transport.items() if key not in WITNESS},
                   "volumes": worker_volumes, "networks": ["studio_outbound"]},
        "beat": {"environment": {"STUDIO_RELEASE_MTLS_ENABLED": "1"}},
        "seller": {"environment": {"STUDIO_PRO_UI_ENABLED": "1", "STUDIO_PRO_LINKING_ENABLED": "1"}},
        "storefront": {"volumes": [mount(runtime / ".next", "/app/.next"),
                                   mount(runtime / "studio-pro", "/app/node_modules/@1sell/studio-pro")],
                       "tmpfs": ["/app/.next/cache:uid=1000,gid=1000,mode=0700"]},
    }, "networks": {"studio_outbound": {}}}


# Run inside the standard image with the optional mounted profile. This checks
# the exact package pin without exporting credentials. An old cached display
# decision must be refreshed by the peer after activating or restoring a profile.
CHECK = '''
import json, sys
# Isolated Python deliberately omits the working directory. This is the
# fixed source root of the pinned Core image, independent of host env or CWD.
sys.path.insert(0, "/app")
from sqlalchemy import text
from src.core.db import session_scope
from src.core.services import studio_release as licenses, studio_release_onprem as delivery
from src.core.services.seller_memberships import lock_active_shop
expected, publisher, registered = json.load(sys.stdin)
trust = licenses.trust_configuration()
if (trust is None or trust.pins.publisher_id != publisher or trust.pin() is None
        or trust.pin().model_dump(mode="json") != expected or not delivery.registered_mode()):
    print("STUDIO_PROFILE_UNCONFIGURED", file=sys.stderr)
    raise SystemExit(4)
stores = delivery.registered_stores()
if not stores or stores != tuple(registered) or not all(delivery.configured(trust, shop) is not None for shop in stores):
    raise SystemExit(1)
shops = sorted(stores)

def scope(session, shop):
    session.execute(text("SELECT set_config('app.tenant_id', :shop, true)"), {"shop": shop})

with session_scope(tenant_id=shops[0]) as session:
    if not licenses.schema_ready(session):
        raise RuntimeError("Studio schema unavailable")
    for shop in shops:
        scope(session, shop)
        lock_active_shop(session, shop)
        if licenses.current_owner(session, shop, lock=True) is None:
            raise RuntimeError("Studio shop owner unavailable")
    for shop in shops:
        scope(session, shop)
        session.execute(text("""UPDATE storefront_studio_decisions
          SET peer_denied_at=GREATEST(peer_denied_at, clock_timestamp())
          WHERE tenant_id=:shop"""), {"shop": shop})
'''
