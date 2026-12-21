"""Run inside Core on the disposable upgrade runner, with synthetic input via stdin."""

from http.client import HTTPConnection
import json
import os
import secrets
import sys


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
    owner, state, action = json.load(sys.stdin)
    shop = "/api/v1/seller/shops/default"
    user = request("/api/v1/auth/login", "POST", owner)
    auth = {"Authorization": "Bearer " + user["access_token"]}
    settings = shop + "/checkout/manual-payment-settings"
    new = action != "legacy"
    if not new:
        request(settings, headers=auth, status=404)
        return
    request(shop + "/orders/" + state["order"] + "/manual-payment", headers=auth, status=404)
    method = request(settings, headers=auth)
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
