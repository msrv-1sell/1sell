"""Create the first owner of a clean installation, or rotate that owner's password."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path

TENANT_ID = "default"
MAX_INPUT_BYTES = 16_384
LOCK_ATTEMPTS = 20


class BootstrapError(Exception):
    """Report a fixed message without exposing credentials or database errors."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate input key")
        result[key] = value
    return result


def read_credentials():
    from pydantic import EmailStr, TypeAdapter

    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("Input exceeds the size limit")
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict) or set(data) != {"email", "password"}:
            raise ValueError("Expected email and password")
        if not isinstance(data["email"], str) or not isinstance(data["password"], str):
            raise TypeError("Credentials must be strings")
        email = TypeAdapter(EmailStr).validate_python(data["email"])
        password = data["password"]
        if len(password) < 8:
            raise ValueError("Password is too short")
        password.encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise BootstrapError("Provide a valid email and a password of at least eight characters as JSON on stdin.") from None
    return email, password


def check_environment():
    if (os.getenv("ENV") != "production" or os.getenv("AUTH_MODE") != "password"
            or os.getenv("INTEGRATION_ACCESS_MODE", "on-prem") != "on-prem"):
        raise BootstrapError("Owner setup requires production, password authentication and on-prem mode.")
    if not all(os.getenv(name) for name in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD")):
        raise BootstrapError("Configure the Core runtime database connection first.")


def change_owner(action, email, password):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from src.core.api.auth import _hash_password, _verify_password
    from src.core.db import session_scope, verify_runtime_role

    verify_runtime_role()
    for attempt in range(LOCK_ATTEMPTS):
        try:
            with session_scope(tenant_id=TENANT_ID) as session:
                session.execute(text("SET LOCAL lock_timeout = '2s'"))
                # A password login reads users before it inserts tokens. Drain existing
                # login and refresh transactions before replacing the password and tokens.
                # NOWAIT also avoids deadlocks with endpoints that lock these tables in
                # a different order. Every failed attempt releases all of its locks.
                if action == "rotate":
                    session.execute(text("""
                        LOCK TABLE users, refresh_tokens, access_tokens, password_resets, email_otps
                        IN ACCESS EXCLUSIVE MODE NOWAIT
                    """))
                else:
                    session.execute(text("LOCK TABLE tenants, users IN SHARE ROW EXCLUSIVE MODE NOWAIT"))

                shop = session.execute(text("""
                    SELECT enabled FROM tenants WHERE id = :tenant FOR UPDATE
                """), {"tenant": TENANT_ID}).mappings().one_or_none()
                if shop is None:
                    if action == "rotate":
                        raise BootstrapError("The default shop has no active owner.")
                    if session.scalar(text("""
                        SELECT EXISTS (SELECT FROM tenants)
                            OR EXISTS (SELECT FROM users)
                            OR EXISTS (SELECT FROM products WHERE tenant_id = :tenant)
                            OR EXISTS (SELECT FROM orders WHERE tenant_id = :tenant)
                    """), {"tenant": TENANT_ID}):
                        raise BootstrapError("Owner setup requires an unused installation.")
                    session.execute(text("""
                        INSERT INTO tenants (id, name) VALUES (:tenant, 'Default shop')
                    """), {"tenant": TENANT_ID})
                    user_id = session.scalar(text("""
                        INSERT INTO users (email, password_hash, is_confirmed, email_confirmed_at)
                        VALUES (:email, :password_hash, true, now())
                        RETURNING id
                    """), {"email": email, "password_hash": _hash_password(password)})
                    session.execute(text("""
                        INSERT INTO seller_memberships (tenant_id, user_id, role)
                        VALUES (:tenant, :user_id, 'owner')
                    """), {"tenant": TENANT_ID, "user_id": user_id})
                    return "created"

                owner = session.execute(text("""
                    SELECT u.id, u.email, u.is_confirmed, u.password_hash
                    FROM seller_memberships AS m
                    JOIN users AS u ON u.id = m.user_id
                    WHERE m.tenant_id = :tenant AND m.role = 'owner' AND m.revoked_at IS NULL
                    FOR UPDATE OF m, u
                """), {"tenant": TENANT_ID}).mappings().one_or_none()
                if not shop["enabled"] or owner is None or not owner["is_confirmed"] or owner["email"] != email:
                    raise BootstrapError("The active owner of the default shop does not match these credentials.")
                if _verify_password(password, owner["password_hash"]):
                    return "unchanged"
                if action != "rotate":
                    raise BootstrapError("The active owner of the default shop does not match these credentials.")

                params = {"user_id": owner["id"], "email": email, "password_hash": _hash_password(password)}
                session.execute(text("UPDATE users SET password_hash = :password_hash WHERE id = :user_id"), params)
                session.execute(text("""
                    UPDATE access_tokens SET revoked_at = clock_timestamp()
                    WHERE user_id = :user_id AND revoked_at IS NULL
                """), params)
                session.execute(text("""
                    UPDATE refresh_tokens SET revoked_at = clock_timestamp()
                    WHERE user_id = :user_id AND revoked_at IS NULL
                """), params)
                session.execute(text("""
                    UPDATE password_resets SET consumed_at = clock_timestamp()
                    WHERE user_id = :user_id AND consumed_at IS NULL
                """), params)
                session.execute(text("DELETE FROM email_otps WHERE email = :email"), params)
                return "rotated"
        except DBAPIError as error:
            if getattr(error.orig, "pgcode", None) not in {"55P03", "40P01"}:
                raise
            if attempt + 1 == LOCK_ATTEMPTS:
                raise BootstrapError("The database is busy. Retry owner setup when authentication traffic subsides.") from None
            time.sleep(0.1)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv in (["--help"], ["-h"]):
        print("Usage: python bootstrap/owner.py [rotate] < owner.json")
        return 0
    if argv not in ([], ["rotate"]):
        print("Invalid command. Use --help for usage.", file=sys.stderr)
        return 2

    # Core's container runs from /app. Support both direct and module invocation.
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    logging.disable(logging.CRITICAL)

    try:
        check_environment()
        email, password = read_credentials()
        status = change_owner("rotate" if argv else "create", email, password)
    except BootstrapError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):  # noqa: BLE001 - Database errors may contain private parameters.
        print("Owner setup failed. Check the Core runtime database role and apply migrations.", file=sys.stderr)
        return 1

    print(json.dumps({"status": status, "tenant_id": TENANT_ID}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
