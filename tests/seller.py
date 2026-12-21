"""Run inside Core via compose exec. Credentials arrive only over stdin."""

from decimal import Decimal
from http.client import HTTPConnection
import json
import os
import sys
from urllib.parse import urlencode


def require(condition, label):
    if not condition:
        raise SystemExit(label)


def request(path, token=None, product=None):
    connection = HTTPConnection("127.0.0.1", 8000, timeout=15)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if product:
        method, body = "PUT", json.dumps(product)
    elif path.endswith("/auth/login"):
        method, body = "POST", json.dumps(owner)
    else:
        method, body = "GET", None
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        require(response.status == 200, f"{method} {path.split('?')[0]} HTTP {response.status}")
        return json.load(response)
    finally:
        connection.close()


def check_order(token, sample, offer_id):
    order_id = state["order"]
    orders = request(shop + "/orders", token)
    require([row["id"] for row in orders] == [order_id], "seller order list")
    detail = request(shop + "/orders/detail?" + urlencode({"order_id": order_id}), token)
    method = "delivery" if os.environ.get("ON_PREM_CHECKOUT_ENABLED") == "1" else None
    shipping = ({"method": method, "address": "1 Example Street", "fee": None}
                if order_id.startswith("web-") else None)
    require(detail["id"] == order_id and detail["channel"] == "web"
            and detail["status"] == "new" and Decimal(detail["total"]) == 250
            and detail["payment_status"] is None and detail["shipping"] == shipping,
            "seller order status, total or side effects")
    line, = detail["items"]
    require(line["offer_id"] == offer_id and line["sku"] == sample
            and line["title"] == title and Decimal(line["qty"]) == 2
            and Decimal(line["price"]) == 125, "seller order line")
    return detail["created_at"]


def run():
    require(request("/healthz")["status"] == "ok" and request("/readyz")["ready"], "Core readiness")
    token = request("/api/v1/auth/login")["access_token"]
    shops = request("/api/v1/seller/shops", token)
    require([(s["tenant_id"], s["role"]) for s in shops] == [("default", "owner")], "default owner")
    catalog = shop + "/catalog"
    if action in ("create", "empty"):
        require(request(catalog, token) == [] and request(shop + "/orders", token) == [],
                "refusing to write to a non-empty shop")
        if action == "empty":
            return True
        request(catalog, token, {"external_id": sample, "title": title,
                                 "offer": {"sku": sample, "stock": 10, "price": 125}})
    item, = request(catalog, token)
    require(item["title"] == title and item["external_id"] == sample
            and Decimal(item["min_price"]) == 125, "seller product")
    if action in ("create", "inspect"):
        return item["id"]
    require(item["id"] == state["product"], "seller product identity")
    created = check_order(token, sample, state["offer"])
    require(created and created == state.get("created", created), "order identity")
    if action == "mark":
        updated = {"external_id": sample, "title": title + " after backup"}
        request(catalog, token, updated)
        changed, = request(catalog, token)
        require(changed["id"] == item["id"] and changed["title"] == updated["title"], "post-backup marker")
    return created


if __name__ == "__main__":
    owner, action, state = json.load(sys.stdin)
    shop = "/api/v1/seller/shops/default"
    sample = state["sample"]
    title = "Sample mug " + sample
    try:
        print(json.dumps({"result": run()}))
    except SystemExit as error:
        # Only constant labels, fixed endpoint paths and HTTP status codes.
        print(json.dumps({"failed": str(error)}))
