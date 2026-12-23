"""One-shot local Studio credential setup, run with no network in the Core image."""

import argparse
import os
from pathlib import Path
import secrets
import stat
import tempfile
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


CORE_UID = 10001
REPLY_FILES = ("publisher.pem", "pins.json", "ca.pem", "client.pem")


def same_key(private, certificate):
    encoding = serialization.Encoding.DER
    fmt = serialization.PublicFormat.SubjectPublicKeyInfo
    return private.public_key().public_bytes(encoding, fmt) == certificate.public_key().public_bytes(encoding, fmt)


def install_file(path, data, mode=0o400, uid=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            if uid is not None:
                os.fchown(stream.fileno(), uid, uid)
            os.fsync(stream.fileno())
            os.link(temporary, path, follow_symlinks=False)
        finally:
            temporary.unlink()


def register(stage, identity):
    identifier = uuid.UUID(identity)
    if identifier.version != 4 or identity != str(identifier):
        raise ValueError("Invalid installation identity.")
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, identity)]))
           .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
           .sign(key, hashes.SHA256()))
    folder = stage / "credentials"
    install_file(folder / "client.key", key.private_bytes(serialization.Encoding.PEM,
                 serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), uid=CORE_UID)
    install_file(folder / "owner-ref.key", secrets.token_hex(32).encode("ascii"), uid=CORE_UID)
    install_file(stage / "client.csr", csr.public_bytes(serialization.Encoding.PEM), 0o644)


def local_key(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or (info.st_uid, info.st_gid) != (CORE_UID, CORE_UID)
                or stat.S_IMODE(info.st_mode) not in {0o400, 0o600} or not 0 < info.st_size <= 128 * 1024):
            raise ValueError("Invalid local Studio credential.")
        data = stream.read(info.st_size + 1)
    if len(data) != info.st_size:
        raise ValueError("Local Studio credential changed.")
    return data


def provision(stage, reply, destination=None):
    keys = stage / "credentials"
    key = local_key(keys / "client.key")
    private = serialization.load_pem_private_key(key, password=None)
    cert = x509.load_pem_x509_certificate((reply / "client.pem").read_bytes())
    csr = x509.load_pem_x509_csr((stage / "client.csr").read_bytes())
    if not csr.is_signature_valid or not same_key(private, cert) or not same_key(private, csr):
        raise ValueError("The issued certificate does not match the installation CSR.")
    # The installer only mounts the four bounded, validated files in reply.
    data = {name: (reply / name).read_bytes() for name in REPLY_FILES}
    if destination is not None:
        if any(destination.iterdir()):
            raise ValueError("Use a new empty Studio credential directory.")
        data.update({"client.key": key, "owner-ref.key": local_key(keys / "owner-ref.key")})
        witness = keys / "local-witness.key"
        if os.path.lexists(witness):
            data[witness.name] = local_key(witness)
        for name, value in data.items():
            install_file(destination / name, value, uid=CORE_UID)
        return
    for name in REPLY_FILES:
        current = keys / name
        if current.exists() and current.read_bytes() != data[name]:
            raise ValueError("Existing Studio credentials differ from the operator reply.")
    # Resume a partial application only if the existing records match exactly.
    for name in REPLY_FILES:
        current = keys / name
        if not current.exists():
            install_file(current, data[name], uid=CORE_UID)


def main():
    options = argparse.ArgumentParser()
    commands = options.add_subparsers(dest="action", required=True)
    commands.add_parser("register").add_argument("installation_id")
    commands.add_parser("provision").add_argument("--stage", action="store_true")
    args = options.parse_args()
    if args.action == "register":
        register(Path("/work"), args.installation_id)
    else:
        provision(Path("/work"), Path("/reply"), Path("/stage") if args.stage else None)


if __name__ == "__main__":
    main()
