"""Exercise the local 1sell installation on an empty, disposable shop."""

import argparse
import base64
import hashlib
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
from urllib.parse import urlencode, urlsplit

TESTS = Path(__file__).resolve().parent
CERT = Path(".local/tls/server.crt")


def require(ok, label):
    if not ok:
        raise SystemExit(label)


def seller(action, state, owner):
    # Core has no public port. Do not pass passwords as Docker CLI arguments.
    proc = subprocess.run(
        ["./install.sh", "compose", "exec", "-T", "core", "python", "-c",
         (TESTS / "seller.py").read_text()],
        input=json.dumps([owner, action, state]), text=True, capture_output=True, timeout=90,
    )
    require(proc.returncode == 0, "Core API probe failed inside Compose")
    report = json.loads(proc.stdout)
    if "failed" in report:
        raise SystemExit(report["failed"])
    return report["result"]


def fetch(port, path, body=None, html=False, *, headers=None, session=False):
    context = ssl.create_default_context(cafile=str(CERT))
    conn = HTTPSConnection("localhost", port, context=context, timeout=25)
    try:
        if body is None:
            conn.request("GET", path, headers=headers or {})
        else:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
        response = conn.getresponse()
        if session:
            cookie = response.getheader("Set-Cookie", "")
            require(response.status == 204 and "HttpOnly" in cookie and "Secure" in cookie, "guest order session")
            return cookie.split(";", 1)[0]
        expected = (200,) if body is None else (200, 201)
        require(response.status in expected, f"{path.split('?')[0]} HTTP {response.status}")
        return response.read().decode() if html else json.load(response)
    finally:
        conn.close()


def catalog(port, state):
    product, = fetch(port, "/api/catalog/products")
    require(product["id"] == state["product"] and product["title"] == "Sample mug " + state["sample"]
            and product["min_price"]["amount"] == 125
            and product["min_price"]["currency"] == "RUB", "public catalog entry")
    offer, = fetch(port, "/api/catalog/offers?" + urlencode({"product_id": product["id"]}))
    require(offer["sku"] == state["sample"] and offer["in_stock"]
            and offer["price"]["currency"] == "RUB" and offer["price"]["amount"] == 125
            and offer["available_quantity"] >= 2, "public stock and price")
    return offer["id"]


def check_receipt(order):
    payment = order["manual_payment"]
    require(payment["method"] == "on_receipt" and payment["settings_version"] == 1
            and payment["reserve_hours"] == 24 and payment["reservation_state"] == "active"
            and payment["amount"] == "250.00" and payment["currency"] == "RUB"
            and payment["status"] == "pending" and payment["confirmed_at"] is None
            and payment["instructions"] is None, "guest order manual payment")


def place_order(port, state, *, manual):
    line = {"offer_id": state["offer"], "qty": 2}
    cart = fetch(port, "/api/cart/items", line)
    item, = cart["items"]
    require(item["offer_id"] == line["offer_id"] and item["qty"] == 2, "guest cart")
    order_id = ("web-" if manual else "order-") + state["sample"]
    body = {"id": order_id, "channel": "web", "items": [line]}
    headers = {}
    if manual:
        headers["X-Requested-With"] = "storefront"
        headers["Cookie"] = fetch(port, f"/api/orders/{order_id}/checkout/session", {},
                                  headers=headers, session=True)
        body.update(payment_method="on_receipt", payment_settings_version=1,
                    shipping={"address": {"display": "1 Example Street"}})
    order = fetch(port, "/api/orders", body, headers=headers)
    if manual:
        check_receipt(order)
    require(order["id"] == order_id and order["status"] == "new"
            and order["total"] == 250, "guest order")
    return order_id


def checkout(page, title, *, retry, manual):
    """Use the guest form, optionally losing one response before it reaches the app."""
    orders = []
    clears = []
    failures = []

    def observe(response):
        path = urlsplit(response.url).path
        if path == "/api/orders" and response.request.method == "POST":
            orders.append(response.status)
        if path == "/api/cart" and response.request.method == "DELETE":
            clears.append(response.status)
        if response.status >= 400 and path.startswith(("/api/cart", "/api/orders")):
            failures.append(response.status)

    page.on("response", observe)
    card = page.locator(".catalog-product").filter(has_text=title)
    with page.expect_response(lambda r: r.request.method == "POST"
                              and urlsplit(r.url).path == "/api/cart/items") as added:
        card.get_by_role("button").click()
    require(added.value.ok, "guest cart add")
    cart_link = page.locator('a[href="/cart"]').first
    cart_link.click()
    row = page.locator(".cart-item-row").filter(has_text=title)
    with page.expect_response(lambda r: r.request.method == "PATCH"
                              and urlsplit(r.url).path.startswith("/api/cart/items/")) as updated:
        row.get_by_role("spinbutton").fill("2")
    require(updated.value.ok, "guest cart quantity")
    row.locator(".cart-item-total").filter(has_text="250").wait_for()
    page.get_by_role("link", name="Перейти к оформлению").click()
    page.locator(".checkout-item-row").filter(has_text=title).filter(has_text="x 2").wait_for()
    if retry:
        # cross-fetch captures the native fetch when the storefront modules load.
        # Drop one successful response before the app can process it. Only the guest
        # form can trigger another request.
        page.add_init_script("""(() => {
          if (location.pathname !== '/checkout') return;
          let lost = false;
          const original = window.fetch;
          window.fetch = async (...args) => {
            const response = await original.apply(window, args);
            if (!lost && response.status === 201 && new URL(response.url).pathname === '/api/orders') {
              lost = true;
              await response.arrayBuffer();
              throw new TypeError('Failed to fetch');
            }
            return response;
          };
        })();""")
    # A query parameter from a redirect cannot establish payment.
    require(page.goto(page.url.split("?", 1)[0] + "?paid=1").ok, "guest checkout after redirect")
    page.locator(".checkout-item-row").filter(has_text=title).filter(has_text="x 2").wait_for()
    checkout_text = page.locator(".checkout").inner_text()
    require(not any(label in checkout_text for label in (
        "Создать платёж", "Подтвердить оплату", "Оплата через провайдера", "Оплата подтверждена",
    )), "guest checkout dev payment")
    print("ORDER_UNPAID", file=sys.stderr, flush=True)
    if manual:
        require(page.get_by_role("radio", name=re.compile("При получении")).is_checked()
                and "Срок резерва — 24 ч" in checkout_text and "Перевод по реквизитам" not in checkout_text,
                "guest order defaults")
    page.locator("#checkout-name").fill("Test Buyer")
    page.locator("#checkout-email").fill("buyer@example.com")
    page.get_by_text("Загрузка конфигурации адреса...", exact=True).wait_for(state="hidden")
    address = page.get_by_role("button", name="Ввести адрес вручную", exact=True)
    if address.is_visible():
        address.click()
    for field, value in (("Строка адреса", "1 Example Street"), ("Город", "Example City"),
                         ("Индекс", "000000"), ("Страна", "RU")):
        page.get_by_placeholder(field, exact=True).fill(value)

    def submit_order(label):
        with page.expect_response(lambda r: r.request.method == "POST"
                                  and urlsplit(r.url).path == "/api/orders") as placed:
            page.get_by_role("button", name=label, exact=True).press("Enter")
        require(placed.value.status == 201, "guest order submission")
        return placed.value

    print("ORDER_SUBMIT", file=sys.stderr, flush=True)
    first = submit_order("Создать заказ")
    if retry:
        page.locator('.checkout [role="alert"]').filter(has_text="Ответ о создании заказа не получен").wait_for()
        require(orders == [201] and not clears
                and page.get_by_role("button", name="Создать заказ", exact=True).count() == 0,
                "guest order before retry")
        print("ORDER_RESPONSE_LOST", file=sys.stderr, flush=True)
        second = submit_order("Проверить отправку заказа")
        order = second.json()
        require(first.request.post_data == second.request.post_data
                and first.request.post_data_json["id"] == order["id"], "guest order retry identity")
        page.get_by_role("heading", name="Заказ уже создан", exact=True).wait_for()
        page.get_by_text("Корзина сохранена.", exact=False).wait_for()
        page.get_by_role("link", name="Открыть заказ", exact=True).press("Enter")
        print("ORDER_REPLAY_MATCHED", file=sys.stderr, flush=True)
    else:
        order = first.json()
    require(order["status"] == "new" and order["total"] == 250
            and re.fullmatch(r"web-[a-zA-Z0-9-]+", order["id"]), "guest order response")
    if manual:
        check_receipt(order)
    receipt = page.get_by_role("heading", name=f'Заказ №{order["id"]} принят', exact=True)
    receipt.or_(page.get_by_text("Заказ недоступен.", exact=True)).first.wait_for()
    if manual:
        page.get_by_text("Оплата не подтверждена", exact=True).wait_for()
        page.get_by_text("Срок резерва — 24 ч", exact=True).wait_for()
    total = r"^Сумма 250\.00 RUB$" if manual else r"^Сумма 250,00\s*₽$"
    require(not failures and clears == ([] if retry else [204]) and receipt.is_visible()
            and page.get_by_text(re.compile(total)).is_visible()
            and "Ошибка при очистке корзины" not in page.locator("body").inner_text(),
            "guest order receipt or cart cleanup")
    cart_link.click()
    page.wait_for_url("**/cart")
    # The first render can be empty before hydration. Check the fresh server state.
    with page.expect_response(lambda r: r.request.method == "GET"
                              and urlsplit(r.url).path == "/api/cart") as cart:
        page.reload()
    require(cart.value.ok, "guest cart after order")
    items = cart.value.json()["items"]
    if retry:
        item, = items
        line, = first.request.post_data_json["items"]
        require(item["qty"] == 2 and item["offer_id"] == line["offer_id"], "guest cart after retry")
        row.get_by_role("spinbutton").wait_for()
        require(row.get_by_role("spinbutton").input_value() == "2", "guest cart quantity after retry")
    else:
        require(items == [], "guest cart cleanup")
        page.get_by_text("Корзина пуста", exact=True).wait_for()
    require(orders == ([201, 201] if retry else [201]) and not failures, "guest order duplicate or API error")
    return order["id"]


def paid_listings(page, locale):
    """Check the supplier links without leaving the local site or granting any rights."""
    ru = locale == "ru"
    label = "Условия и покупка на GitSell.ru" if ru else "Terms and purchase on GitSell.ru"
    payment = "Платный коннектор" if ru else "Paid connector"
    mode = ("Подключение доступно только для 1sell на своём сервере" if ru
            else "Connectors can be set up only on self-hosted 1sell")
    require(page.get_by_role("link", name=label, exact=True).count() == 3, "paid listing count")
    for slug, title in (("ozon", "Ozon"), ("wildberries", "Wildberries"),
                        ("yandex-market", "Яндекс Маркет" if ru else "Yandex Market")):
        card = page.get_by_role("article", name=title, exact=True)
        link = card.get_by_role("link", name=label, exact=True)
        text = card.inner_text()
        require(all(part in text for part in (payment, mode, "0.2.3"))
                and "Продажи закрыты" not in text and "Sales closed" not in text
                and card.locator("a").count() == 1 and link.is_visible()
                and link.get_attribute("href") == "https://gitsell.ru/msrv-1sell/1sell-connector-" + slug
                and "noreferrer" in (link.get_attribute("rel") or "").split(),
                "paid marketplace terms and access")


def publisher_details(container, locale, title, publisher, verified):
    ru = locale == "ru"
    source = container.get_by_role("region", name=title + " · 1.0.0", exact=True)
    prefix = "Сведения поставщика" if ru else "Information from the publisher"
    source.get_by_text(prefix + " · " + publisher, exact=True).wait_for()
    badge = source.locator(".storefront-policy-verified")
    require(badge.count() == int(verified), "extension check publisher verification")
    if verified:
        require(badge.is_visible() and badge.inner_text() ==
                ("Сведения проверены 1sell" if ru else "Verified by 1sell"), "extension check verified badge")
    return source


def extension_check(page, origin, width):
    """Browse the local registry and preview a layout without publishing or connecting."""
    from playwright.sync_api import expect

    writes = []

    def observe(request):
        if request.method not in {"GET", "HEAD"}:
            writes.append(request.method)

    def fits():
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                "extension check layout")

    page.set_viewport_size({"width": width, "height": 900})
    page.on("request", observe)
    print(f"EXTENSIONS_{width}_WIZARD", file=sys.stderr, flush=True)
    overview = page.locator("#overview")
    page.locator(".shop-menu[data-shop-ready]").wait_for(state="attached")
    overview.get_by_role("link", name="Начать настройку", exact=True).press("Enter")
    steps = page.locator("#first-steps")
    steps.get_by_role("heading", name="Товары", exact=True).wait_for()
    for title in ("Реквизиты", "Товары", "Витрина", "Оплата и доставка", "Проверка заказа", "Проверка перед запуском"):
        steps.get_by_role("link", name=title, exact=True).press("Enter")
        steps.get_by_role("heading", name=title, exact=True).wait_for()
        page.locator(".shop-menu[data-shop-ready]").wait_for(state="attached")
        fits()
    steps.get_by_role("link", name="Закрыть мастер", exact=True).press("Enter")
    overview.wait_for()
    print(f"EXTENSIONS_{width}_PROFILES", file=sys.stderr, flush=True)
    # First follow the existing connector-only page, then open the combined catalog.
    overview.get_by_role("link", name="Интеграции", exact=True).press("Enter")
    page.get_by_role("heading", name="Интеграции", exact=True).wait_for()
    paid_listings(page, "ru")
    require(page.locator(".integration-profiles dd").all_inner_texts() == ["Выключен"] * 2,
            "extension check RU profiles")
    fits()
    page.get_by_role("link", name="Центр расширений", exact=True).press("Enter")
    page.get_by_role("heading", name="Центр расширений", exact=True).wait_for()
    paid_listings(page, "ru")
    fits()
    nav = page.locator(".extension-center-navigation")
    nav.get_by_role("link", name="Настроено в магазине", exact=True).press("Enter")
    page.get_by_text("Подтверждённых подключений пока нет.", exact=True).wait_for()
    fits()
    nav.get_by_role("link", name="Каталог", exact=True).press("Enter")
    print(f"EXTENSIONS_{width}_FILTERS", file=sys.stderr, flush=True)
    form = page.locator("form.integration-filters")
    form.locator('select[name="lang"]').select_option("en")
    form.get_by_role("button", name="Показать", exact=True).press("Enter")
    page.get_by_role("heading", name="Extension center", exact=True).wait_for()
    paid_listings(page, "en")
    fits()
    print(f"EXTENSIONS_{width}_PAID_LISTINGS", file=sys.stderr, flush=True)
    form.locator('input[name="q"]').fill("cdek")
    form.locator('select[name="country"]').select_option("RU")
    form.locator('select[name="category"]').select_option("shipping")
    form.locator('input[name="compatible"]').check()
    form.get_by_role("button", name="Show results", exact=True).press("Enter")
    card = page.get_by_role("article", name="CDEK", exact=True)
    page.locator(".integration-card:only-child").wait_for()
    require(page.locator(".integration-card").count() == 1
            and all(label in card.inner_text() for label in ("Versions are compatible", "Test mode only", "0.2.1")),
            "extension check EN filters or compatibility")
    fits()
    nav.get_by_role("link", name="Configured for this shop", exact=True).press("Enter")
    page.get_by_text("No confirmed connections yet.", exact=True).wait_for()
    profiles = page.locator(".integration-profiles dd").all_inner_texts()
    require(len(profiles) == 2 and all(value.startswith("Disabled") for value in profiles),
            "extension check EN profiles")
    print(f"EXTENSIONS_{width}_GALLERY", file=sys.stderr, flush=True)
    page.get_by_role("link", name="Storefront catalog", exact=True).press("Enter")
    page.get_by_role("heading", name="Storefront appearance", exact=True).wait_for()
    for locale, template, paid in (("en", "Preview · Starter Basic", "Preview · Studio Pro"),
                                    ("ru", "Предпросмотр · Базовая витрина", "Предпросмотр · Студия Про")):
        page.locator(f'main[lang="{locale}"]').wait_for()
        fits()
        for label, selectable in ((template, True), (paid, False)):
            # The server renders a disabled control until the client can handle Enter.
            button = page.get_by_role("button", name=label, exact=True)
            expect(button).to_be_enabled()
            button.press("Enter")
            dialog = page.get_by_role("dialog")
            dialog.wait_for()
            print(f"EXTENSIONS_{width}_{'BUILTIN' if selectable else 'STUDIO'}_DISCLOSURE", file=sys.stderr, flush=True)
            publisher_details(dialog, locale, label.split(" · ")[1],
                              "1sell" if selectable else "ООО «Манжела»", selectable)
            review = dialog.locator(".storefront-review-summary")
            review.wait_for()
            expected = (["What stays in your shop", "What goes out of view or may be lost", "What to save first"]
                        if locale == "en" else ["Что останется в магазине",
                        "Что перестанет отображаться или может быть потеряно", "Что сохранить заранее"])
            require(review.locator("dt").all_inner_texts() == expected
                    and all(review.locator("dd").nth(i).inner_text().strip() for i in range(3)),
                    "template data review")
            if label == paid:
                details = review.locator("dd").nth(1).inner_text()
                terms = (("365 days", "14 more days", "standard storefront takes over",
                          "design and draft are kept", "perpetual version stays live")
                         if locale == "en" else ("365 дней", "14 дней", "включится базовая витрина",
                         "дизайн и черновик сохранятся", "Бессрочная версия работает"))
                require(all(term in details for term in terms), "Studio Pro display period and fallback")
            require(dialog.locator("button.appearance-primary").count() == int(selectable),
                    "extension check template access")
            page.keyboard.press("Escape")
            dialog.wait_for(state="hidden")
        name = "Independent Demo" if locale == "en" else "Независимая витрина"
        opener = page.get_by_role("button", name=template.split(" · ")[0] + " · " + name, exact=True)
        expect(opener).to_be_enabled()
        opener.press("Enter")
        source = publisher_details(dialog, locale, name, "Independent Demo", False)
        for value in (("External storage", "retention and deletion schedule is unknown",
                       "copy the directory Forma generated") if locale == "en" else
                      ("Внешнее хранилище", "Срок хранения и удаления у внешнего хостинга неизвестен",
                       "скопируйте каталог, который создала Forma")):
            source.get_by_text(value).wait_for()
        require(dialog.locator("button.appearance-primary").count() == 0,
                "extension check independent storefront selection")
        disclosure = source.locator("summary")
        disclosure.press("Enter")
        require(source.locator("details[open]").count() == 1, "extension check disclosure")
        fits()
        page.keyboard.press("Escape")
        dialog.wait_for(state="hidden")
        if locale == "en":
            page.locator('a[lang="ru"]').press("Enter")
    page.get_by_role("link", name="К магазину", exact=True).press("Enter")
    page.wait_for_url(origin + "/shops/default")
    page.locator("#overview").wait_for()
    page.remove_listener("request", observe)
    require(not writes, "extension check attempted to write")
    print(f"EXTENSIONS_{width}_VERIFIED", file=sys.stderr, flush=True)


def review_publication(page, origin, store, locale, width):
    """Only on the disposable shop. Cancel the change before approving a fresh review."""
    from playwright.sync_api import expect

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def stage(step):
        print(f"EXTENSIONS_{width}_{step}", file=sys.stderr, flush=True)

    ru = locale == "ru"
    title = "Базовая витрина" if ru else "Starter Basic"
    page.set_viewport_size({"width": width, "height": 900})
    before = fetch(store, "/api/appearance")
    require(before["version"] is None, "extension check expected a new store")
    require(page.goto(origin + "/shops/default/appearance?lang=" + locale).ok, "extension check editor")
    preview = button(("Предпросмотр" if ru else "Preview") + " · " + title)
    expect(preview).to_be_enabled()
    preview.press("Enter")
    publisher_details(page.get_by_role("dialog"), locale, title, "1sell", True)
    button("Выбрать для черновика" if ru else "Choose for draft").click()
    stage("POLICIES")
    review = page.get_by_label("Я проверил последствия для выбранной витрины" if ru else
                               "I reviewed the consequences for the selected storefront", exact=True)
    expect(review).not_to_be_checked()
    review.check()
    button("Сохранить черновик" if ru else "Save draft").click()
    page.get_by_text("Черновик сохранён." if ru else "Draft saved.", exact=True).wait_for()
    stage("DRAFT")
    publish = "Опубликовать черновик" if ru else "Publish draft"
    opener = button(("Проверить последствия" if ru else "Review consequences") + " · " + publish)
    confirm = page.get_by_label("Я проверил эту версию в предпросмотре" if ru else
                                "I reviewed this version in the preview", exact=True)
    for cancel in (True, False):
        expect(opener).to_be_enabled()
        opener.press("Enter")
        publisher_details(page.locator(".storefront-review-control"), locale, title, "1sell", True)
        expect(confirm).not_to_be_checked()
        confirm.check()
        if cancel:
            button("Отменить" if ru else "Cancel").click()
            opener.wait_for()
            require(fetch(store, "/api/appearance") == before, "extension check cancelled publication")
            stage("CANCELLED")
        else:
            button(publish).click()
            page.get_by_text("Оформление опубликовано." if ru else "Appearance published.", exact=True).wait_for()
    public = fetch(store, "/api/appearance")
    require(public["version"] and public["settings"]["storefront_id"] == "starter-basic"
            and public["settings"]["storefront_version"] == "1.0.0", "extension check publication")
    stage("PUBLISHED")


def seller_review(page, origin, state, owner, *, preview):
    """Use the current session only. End it after the last authenticated check."""
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        for lang in ("ru", "en"):
            ru = lang == "ru"
            query = urlencode({"external_id": state["sample"], "lang": lang})
            require(page.goto(origin + "/shops/default/product?" + query).ok, "product detail")
            page.get_by_role("heading", name="Sample mug " + state["sample"], exact=True).wait_for()
            if preview:
                section = page.get_by_role("region", name="Описание товара" if ru else "Product description")
                section.locator(".product-description-preview strong").filter(has_text="Ceramic").wait_for()
                require(section.locator(".product-description-preview button, .product-description-preview img").count() == 0,
                        "unexpected product markup")
                section.locator("summary").press("Enter")
                require("**Ceramic**" in section.locator(".product-description").inner_text(), "Markdown source")
            require(page.goto(origin + "/me?lang=" + lang).ok, "seller profile")
            page.get_by_role("heading", name="Мой профиль" if ru else "My profile", exact=True).wait_for()
            require(page.locator(".profile-email").inner_text() == owner["email"]
                    and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "seller profile layout")
    page.get_by_role("button", name="Sign out", exact=True).click()
    page.locator('input[name="credential"]').wait_for()
    require(page.goto(origin + "/me?lang=en").ok, "anonymous profile")
    page.get_by_text("Sign in to view your profile.", exact=True).wait_for()
    require(owner["email"] not in page.locator("body").inner_text(), "seller profile after logout")


def browser(store, admin, state, owner, *, create=False, retry=False, manual=False, review=False, preview=False):
    from playwright.sync_api import sync_playwright

    # Trust only the generated certificate's public key in this browser.
    public = subprocess.check_output(["openssl", "x509", "-in", CERT, "-noout", "-pubkey"])
    der = subprocess.check_output(["openssl", "pkey", "-pubin", "-outform", "DER"], input=public)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    errors = []
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(args=[
            "--ignore-certificate-errors-spki-list=" + pin,
            "--host-resolver-rules=MAP localhost 127.0.0.1, MAP * ~NOTFOUND",
            "--no-proxy-server",
        ])
        for port in ((admin, store) if create else (store, admin)):
            origin = f"https://localhost:{port}"
            context = chrome.new_context(service_workers="block")
            external = []

            def local_only(route):
                if route.request.url.startswith(origin + "/"):
                    return route.continue_()
                external.append(True)
                route.abort()

            context.route("**/*", local_only)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("js"))
            require(page.goto(origin + "/").ok, "browser load")
            title = "Sample mug " + state["sample"]
            if port == admin:
                form = page.locator("form").filter(has=page.locator('input[name="credential"][type="password"]'))
                form.locator('input[name="email"]').fill(owner["email"])
                form.locator('input[name="credential"]').fill(owner["password"])
                form.locator('button[type="submit"]').click()
                page.wait_for_url(origin + "/shops/default")
                page.locator("#overview").wait_for()
                require(page.locator('a[href="#hosting"], #hosting').count() == 0
                        and "Тариф SaaS" not in page.locator("body").inner_text(),
                        "unexpected SaaS plan in the local dashboard")
                require("https://seller.1sell.ru/mcp" not in page.content(),
                        "unexpected hosted MCP address")
                if create:
                    for width in (390, 1440):
                        extension_check(page, origin, width)
                    form = page.locator("#catalog form").filter(has=page.locator('input[name="sku"]'))
                    print("SELLER_NEW_PRODUCT", file=sys.stderr, flush=True)
                    page.locator("#overview").get_by_role("link", name="Начать настройку", exact=True).press("Enter")
                    page.locator("#first-steps").get_by_role("heading", name="Товары", exact=True).wait_for()
                    page.locator(".shop-menu[data-shop-ready]").wait_for(state="attached")
                    page.locator("#first-steps").get_by_role("link", name="Добавить товар", exact=True).press("Enter")
                    form.wait_for()
                    print("SELLER_PRODUCT_FORM", file=sys.stderr, flush=True)
                    fields = {"external_id": state["sample"], "title": title,
                              "sku": state["sample"], "price": "125", "stock": "10"}
                    for name, value in fields.items():
                        form.locator(f'input[name="{name}"]').fill(value)
                    form.locator('button[type="submit"]').click()
                page.locator("#catalog th").filter(has_text=title).wait_for(state="attached")
                if create:
                    print("SELLER_PRODUCT_ROW", file=sys.stderr, flush=True)
                    page.get_by_role("link", name="Вернуться к шагу мастера", exact=True).press("Enter")
                    page.locator("#first-steps").get_by_text("Товары добавлены", exact=True).wait_for()
                page.locator('.shop-navigation a[href="#catalog"]').press("Enter")
                page.locator("#catalog th").filter(has_text=title).wait_for()
                if create and review:
                    review_publication(page, origin, store, "ru" if retry else "en", 390 if retry else 1440)
                if create:
                    print("SELLER_CATALOG", file=sys.stderr, flush=True)
                if not create:
                    print("SELLER_ORDER_DETAIL", file=sys.stderr, flush=True)
                    page.locator('.shop-navigation a[href="#orders"]').press("Enter")
                    summary = page.locator("#orders summary").filter(has_text=state["order"])
                    summary.click()
                    summary.locator("xpath=..").get_by_role("link", name="Открыть заказ").click()
                    page.locator(".order-number").filter(has_text=state["order"]).wait_for()
                    cells = page.locator("table[aria-labelledby=order-items] tbody tr").inner_text()
                    details = page.locator("main section dl").first.inner_text()
                    require(title in cells and state["sample"] in cells and "2" in cells.split("\t")
                            and "125,00" in cells and "Новый" in details and "250,00" in details,
                            "seller order page")
                seller_review(page, origin, state, owner, preview=preview)
            else:
                page.locator("#catalog").get_by_text(title, exact=True).first.wait_for()
                if create:
                    state["order"] = checkout(page, title, retry=retry, manual=manual)
            require(page.url.startswith(origin + "/") and not errors, "browser origin or JavaScript failure")
            require(not external, "browser contacted an external service")
            context.close()
        chrome.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("create", "verify", "mark"):
        mode.add_argument("--" + name, action="store_const", const=name, dest="action")
    parser.add_argument("--browser", action="store_true", help="use Playwright Chromium for UI checks")
    parser.add_argument("--retry", action="store_true", help="lose the checkout response and retry the same order")
    parser.add_argument("--review", action="store_true", help="cancel then publish Starter Basic on a new test shop")
    parser.add_argument("--preview", action="store_true", help="verify the CI product description after recovery")
    args = parser.parse_args()
    require(not args.preview or (args.browser and args.action == "verify"), "use --preview with --verify --browser")
    require(not args.retry or (args.browser and args.action == "create"), "use --retry with --create --browser")
    require(not args.review or (args.browser and args.action == "create"), "use --review with --create --browser")
    action = args.action
    if args.browser and action == "mark":
        parser.error("--browser is for --create and --verify")
    tmp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(not tmp.is_relative_to(Path.cwd()) and not tmp.is_relative_to(TESTS.parent),
            "Set RUNNER_TEMP to a private directory outside the installation and checkout")
    state_path = tmp / "1sell-smoke.json"
    settings = json.loads(Path(".local/state.json").read_bytes())
    require(settings["BIND_ADDRESS"] == "127.0.0.1" and settings["TLS_MODE"] == "local"
            and settings["STORE_HOST"] == settings["SELLER_HOST"] == "localhost",
            "only test a disposable loopback installation with generated TLS")
    store = int(settings["STORE_PORT"])
    admin = int(settings["SELLER_PORT"])
    require(store != admin and all(0 < port < 65536 for port in (store, admin)), "invalid ports")
    owner_path = Path(".local/owner.json")
    require(not owner_path.is_symlink() and owner_path.stat().st_mode & 0o077 == 0,
            "owner file must be private")
    owner = json.loads(owner_path.read_text())
    require(owner["email"] == "owner@example.com" and owner["password"],
            "only use the disposable installation with the default synthetic owner")
    require('name="credential"' in fetch(admin, "/", html=True), "seller sign-in screen")
    require('id="catalog"' in fetch(store, "/", html=True), "storefront home")
    if action == "create":
        require(not state_path.exists() and not state_path.is_symlink(), "use a fresh RUNNER_TEMP")
        state = {"sample": secrets.token_hex(8)}
        if args.browser:
            seller("empty", state, owner)
            browser(store, admin, state, owner, create=True, retry=args.retry, review=args.review,
                    manual=settings.get("CHECKOUT_FORMAT") in ("manual-v1", "manual-v2"))
            state["product"] = seller("inspect", state, owner)
        else:
            state["product"] = seller("create", state, owner)
        state["offer"] = catalog(store, state)
        if not args.browser:
            state["order"] = place_order(store, state, manual=settings.get("CHECKOUT_FORMAT") in ("manual-v1", "manual-v2"))
        state["created"] = seller("verify", state, owner)
        with os.fdopen(os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
            json.dump(state, file)
    else:
        require(not state_path.is_symlink() and state_path.stat().st_mode & 0o077 == 0,
                "smoke state must be private")
        state = json.loads(state_path.read_text())
        require(set(state) == {"sample", "product", "offer", "created", "order"}
                and all(isinstance(value, str) and value for value in state.values())
                and re.fullmatch("[0-9a-f]{16}", state["sample"]), "invalid smoke state")
        require(catalog(store, state) == state["offer"], "public offer identity")
        require(seller(action, state, owner) == state["created"], "original seller order")
    if args.browser:
        browser(store, admin, state, owner, preview=args.preview)
        print("PASS: browser")
    print(f"PASS: {action}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Avoid dumping request bodies, response text or Playwright locator logs.
        print(f"Smoke check failed ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)
