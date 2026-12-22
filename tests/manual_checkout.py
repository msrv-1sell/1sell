"""Run inside Core on the disposable upgrade runner, with synthetic input via stdin."""

from http.client import HTTPConnection
import json
import os
import secrets
import sys
from urllib.parse import urlencode


def request(path, method="GET", body=None, headers=None, status=200):
    connection = HTTPConnection("127.0.0.1", 8000, timeout=15)
    try:
        connection.request(method, path, json.dumps(body) if body else None,
                           {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        if response.status != status:
            raise SystemExit("Unexpected checkout status")
        return json.load(response) if status < 400 else None
    finally:
        connection.close()


def exercise():
    owner, state, action, buyer = json.load(sys.stdin)
    if action in ("seed_buyer", "verify_buyer"):
        assert buyer["email"] == "buyer@example.com"
        if action == "seed_buyer":
            # Fixture only. No registration request, mail or provider contact.
            sys.path.insert(0, "/app")
            from src.core.api.auth import _hash_password
            from src.core.db import session_scope
            from src.core.repositories.users import UsersRepository

            with session_scope(tenant_id="default") as session:
                users = UsersRepository(session)
                users.confirm(users.create(buyer["email"], _hash_password(buyer["password"])))
        token = request("/api/v1/auth/login", "POST", buyer)["access_token"]
        result = request("/api/v1/auth/me", headers={"Authorization": "Bearer " + token})
        assert result["email"] == buyer["email"]
        return
    if action == "filter":
        # A channel name is not an integration credential.
        for channel in ("web", "test-import"):
            body = {"id": "test-" + secrets.token_hex(10), "channel": channel,
                    "items": [{"offer_id": state["offer"], "qty": 1, "price": 125}]}
            request("/api/v1/orders", "POST", body, status=409)
        return
    shop = "/api/v1/seller/shops/default"
    user = request("/api/v1/auth/login", "POST", owner)
    auth = {"Authorization": "Bearer " + user["access_token"]}
    settings = shop + "/checkout/manual-payment-settings"
    new = action != "legacy"
    if not new:
        request(settings, headers=auth, status=404)
        return
    original = shop + "/orders/" + state["order"] + "/manual-payment"
    if state["order"].startswith("web-"):
        detail = request(shop + "/orders/detail?" + urlencode({"order_id": state["order"]}), headers=auth)
        line, = detail["items"]
        assert detail["id"] == state["order"] and detail["created_at"] == state["created"]
        assert line["sku"] == state["sample"] and line["offer_id"] == state["offer"]
        product, = request(shop + "/catalog", headers=auth)
        assert product["id"] == state["product"] and product["external_id"] == state["sample"]
        receipt = request(original, headers=auth)["manual_payment"]
        assert receipt["reservation_state"] == "active" and receipt["status"] == "pending"
        assert receipt["settings_version"] == 1 and receipt["reserve_hours"] == 24
    else:
        request(original, headers=auth, status=404)
    method = request(settings, headers=auth)
    if action == "recovered":
        assert method["version"] == 2 and method["on_receipt"]["reserve_hours"] == 24
        assert method["bank_transfer"]["enabled"] and method["bank_transfer"]["reserve_hours"] == 72
        return
    if action == "edit":
        assert method["version"] == 2
        method["expected_version"] = method.pop("version")
        method["on_receipt"]["reserve_hours"] = 48
        method["bank_transfer"].update(require_confirmation_before_packing=False, reserve_hours=96)
        assert request(settings, "PUT", method, auth)["version"] == 3
        return
    if action == "check":
        assert method["version"] == 3 and method["on_receipt"]["reserve_hours"] == 48
        transfer = method["bank_transfer"]
        assert transfer["enabled"] and not transfer["require_confirmation_before_packing"]
        assert transfer["reserve_hours"] == 96
        return
    if action == "configure":
        assert method == {"version": 1, "on_receipt": {"enabled": True, "reserve_hours": 24},
                          "bank_transfer": {"enabled": False, "reserve_hours": 72, "instructions": None,
                                            "require_confirmation_before_packing": True}}
        method["expected_version"] = method.pop("version")
        method["bank_transfer"].update(enabled=True, instructions="Synthetic payment instruction")
        assert request(settings, "PUT", method, auth)["version"] == 2
        return
    assert action == "transfer" and method["version"] == 2
    private = {"X-1sell-Checkout-Secret": os.environ["ON_PREM_CHECKOUT_SECRET"]}
    options = request("/internal/on-prem/checkout-options", headers=private)
    assert options["version"] == 2 and {"method": "bank_transfer", "reserve_hours": 72} in options["methods"]
    assert "instructions" not in json.dumps(options)
    order_id = "web-" + secrets.token_hex(12)
    body = {"id": order_id, "payment_method": "bank_transfer", "payment_settings_version": 2,
            "fulfillment_method": "pickup", "items": [{"offer_id": state["offer"], "qty": 1}]}
    guest = {**private, "Idempotency-Key": order_id, "X-Guest-Order-Session": secrets.token_urlsafe(32)}
    order = request("/internal/on-prem/checkout", "POST", body, guest, 201)
    detail = order["manual_payment"]
    assert detail["amount"] == "125.00" and detail["currency"] == "RUB" and detail["status"] == "pending"
    assert detail["reserve_hours"] == 72 and detail["require_confirmation_before_packing"]
    assert detail["instructions"] == method["bank_transfer"]["instructions"]
    url = shop + "/orders/" + order_id
    request(url + "/fulfillment", "PATCH", {"status": "packed"}, auth, 409)
    confirmation = {**auth, "Idempotency-Key": secrets.token_hex(16)}
    amount = {"amount": "125.00", "currency": "RUB"}
    paid = request(url + "/manual-payment/confirm", "POST", amount, confirmation)
    assert paid["manual_payment"]["status"] == "confirmed" and not paid["can_confirm"]
    assert request(url + "/manual-payment/confirm", "POST", amount, confirmation) == paid
    request(url + "/fulfillment", "PATCH", {"status": "packed"}, auth)
    posted = request(url + "/manual-payment", headers=auth)["manual_payment"]
    assert posted["reservation_state"] == "consumed" and posted["status"] == "confirmed"
    assert "instructions" not in posted


if __name__ == "__main__":
    try:
        exercise()
    except Exception:
        raise SystemExit("Manual checkout check failed") from None
