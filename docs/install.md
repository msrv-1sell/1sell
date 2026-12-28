English · [Русский](install.ru.md) · [1sell](../README.md)

# First installation

Use this preview only for isolated tests with synthetic data. You can run your first store without buying an extension, joining a community, signing up for GitSell or connecting an external service. The owner sign-in, setup guide, product editor and checkout use Russian labels. The integrations and appearance pages also support English.

## Prepare a Linux host

- Install Bash, Python 3.11 or newer, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) and the [Docker Compose plugin](https://docs.docker.com/compose/install/linux/) 2.24 or newer. Run `docker compose version` to check the plugin. Use a trusted account with access to Docker. [Docker's post-installation guide](https://docs.docker.com/engine/install/linux-postinstall/)
- Give the installation persistent storage for PostgreSQL, uploaded media and configuration. Choose a separate location for a protected backup.
- If you received an installation archive, compare its SHA-256 with the checksum listed for that exact file before unpacking it. If you build from source, use the public component revisions pinned for the same 1sell build.

## Start a private store

Run these commands from the directory containing `install.sh`. No environment variables are required for the local setup. Run `./install.sh` again to start an installed instance of the same version.

```sh
./install.sh verify-sources &&
./install.sh check-config &&
./install.sh
```

Source verification checks the public archives against [`versions.json`](../versions.json) and can run without Docker. Building on a fresh machine needs access to GitHub, Docker Hub, npm, PyPI and system package repositories. Wait for the installer to finish successfully. Core, the worker and scheduler, the storefront, the dashboard and the ingress run alongside PostgreSQL and Redis. The installer runs database migrations before starting the store. `./install.sh compose ps` shows service state.

For a first test, keep the default owner email. If you change `OWNER_EMAIL`, use a valid address such as `owner@example.com`. Core rejects the `.invalid` domain. The `check-config` command checks settings and the certificate without starting services. Make sure both ports are free before installing.

| Local URL | Purpose |
| --- | --- |
| `https://localhost:8443` | Buyer storefront |
| `https://localhost:9443` | Seller dashboard |

The default listener uses `127.0.0.1`. For a remote Linux host, forward both ports over SSH from your workstation and open the same local URLs. Replace `user@your-server` with your own SSH login.

```sh
ssh -N -L 8443:127.0.0.1:8443 -L 9443:127.0.0.1:9443 user@your-server
```

Use the installer-generated `.local/tls/server.crt` as the trust certificate for local checks. If using SSH forwarding, copy only this public certificate to your workstation over SSH and check that it came from your server. Configure trust in the browser or test profile you use for this installation. Keep the private key on the server. Use these command-line checks from the installation directory.

```sh
curl --fail --silent --show-error --cacert .local/tls/server.crt -o /dev/null https://localhost:8443/
curl --fail --silent --show-error --cacert .local/tls/server.crt -o /dev/null https://localhost:9443/
```

## Set up your domain and HTTPS

Choose the settings before the first run. For external access, use two distinct lowercase DNS names, one for each interface. Point both names at the entry address and use a certificate with a trusted chain covering both. Set `BIND_ADDRESS` to an IPv4 address on the server. A first installation with direct HTTPS could use these settings. Replace the example address, hostnames and file paths with your own.

```sh
STORE_HOST=shop.example.com \
SELLER_HOST=seller.example.com \
BIND_ADDRESS=192.0.2.10 \
TLS_CERT_FILE=/secure/tls/fullchain.pem \
TLS_KEY_FILE=/secure/tls/privkey.pem \
./install.sh
```

To validate the settings without starting services, use `./install.sh check-config` with the same environment. `TLS_CERT_FILE` and `TLS_KEY_FILE` must be supplied together for an external bind. The default HTTPS ports remain `8443` for the storefront and `9443` for the dashboard. Include them in the browser URLs unless you choose different ports. Allow access only to the intended HTTPS ports. Core, PostgreSQL, Redis and the background services stay behind the ingress. Verify both URLs and certificates from your browser before entering credentials.

On a first installation, you can also set `COMPOSE_PROJECT_NAME` to isolate the Compose resources, `STORE_PORT` and `SELLER_PORT` to choose free HTTPS ports, and `OWNER_EMAIL` to choose the first owner's email. Run a second test installation in its own directory with its own project name and free ports.

## Sign in as the first owner

Open the seller dashboard and sign in with the email and password in `.local/owner.json` (owner-only, mode `0600`). The default email is `owner@example.com`. The account owns the initial store, `default`. Keep the installer-owned `.local/owner.json` in place for password rotation. `.local/state.json` and `.local/tls/server.key` also contain private material. Keep `.local` protected and outside version control. See [Password and TLS maintenance](operations.md#password-and-tls-maintenance).

Choose **Войти по паролю** (Sign in with password). No email code is needed. Confirm you see `default` and **Владелец** (Owner). If you are in another shop or have a staff role, stop and check your access. Keep passwords and local installation files out of support requests.

In rc.3, open **My profile** in the dashboard and check the email address and verification status. Switching languages keeps you on the same page. Signing out hides the profile. In the catalog, select **Открыть товар** (Open product). For a product with a Markdown description, check the preview and expand **Markdown source**.

## Check the shop before the first order

1. In **Обзор магазина** (Shop overview), check the shop name and choose **Начать настройку** (Start setup). The guide opens at **Товары** (Products) for an empty local shop. Review **Реквизиты** (Seller details) manually. Leave the terms unpublished. Do not enter real business details or choose **Опубликовать условия продажи** (Publish sales terms).
2. Select **Товары** (Products) and **Добавить товар** (Add product). In an empty shop use `mug-01` for **Внешний ID**, `Mug` for **Название** (Name), `MUG-01` for **SKU**, `125` for **Цена в рублях** (Price in roubles) and `10` for **Остаток, шт.** (Stock). Fill in all three offer fields and choose **Сохранить товар** (Save product). The test storefront immediately lists the offer. Reusing an external ID can update an existing item.
3. Choose **Вернуться к шагу мастера** (Return to setup), then **Закрыть мастер** (Close guide). In the overview, **Интеграции** (Integrations) opens the original connector list. Follow **Центр расширений** (Extension center) to see storefront designs too. Choose English under **Язык интерфейса** and press **Показать** (Show results). Set Country to Russia, Category to Shipping, search for `cdek`, select **Compatible versions only** and choose **Show results**. Open **Configured for this shop**. Check that YooKassa and CDEK both show **Disabled**. Do not enter provider keys. A listing describes the profile version and compatibility. It does not install software or confirm a license, a configured profile or a successful exchange.
4. Open **Storefront catalog**, also accessible from **Оформление витрины** (Storefront appearance) on the dashboard. Preview Starter Basic and close the preview with Escape. Keep the default appearance. Previewing a layout does not publish changes. Studio Pro requires a [separate entitlement](storefront-templates.md). The installer does not include one.
5. Use **Back to shop**. You can revisit these sections after signing in again. External extensions, GitSell links and third-party accounts are optional.

## Reconcile one test order

1. In a separate browser session, open `https://localhost:8443/`, find Mug and add it to the cart. Set the quantity to two and confirm the total is 250 RUB. If the item is missing, check its SKU, price and positive stock in the dashboard before adding another product.
2. Select **Перейти к оформлению** (Checkout). Enter a synthetic name, email and address. Use **Ввести адрес вручную** (Enter address manually) if needed. On a fresh installation, check that **При получении** (Pay on receipt) is selected with a 24-hour reservation. Click **Создать заказ** (Create order) once. Record the order number and check that the cart is empty. Leave payment buttons alone. External shipping and payment processing are disabled.
3. Under **Заказы** (Orders) in the dashboard, expand the matching row and select **Открыть заказ** (Open order). Check the status **Новый** (New), SKU, two units at 125 RUB each and a total of 250 RUB. If the response was lost, keep the same tab open. Choose **Проверить отправку заказа** (Check submission) to send the same order ID and original details again. The server may accept it if the first request never arrived. On **Заказ уже создан** (Order created), use **Открыть заказ** (Open order). The cart stays intact after a retry. Do not order the contents again. If the tab was closed or the result is still uncertain, reconcile the order list before taking further action.
4. Sign in again and check the same order after an isolated [backup and recovery test](operations.md). A successful test does not establish readiness to accept real orders.

For a purchased Studio Pro `.tgz`, use the separate [self-hosted package guide](studio-pro-package.md) with a compatible installer. This optional profile retains the existing shop and uses a separate ownership confirmation for each registered shop.

## Check manual payment

A fresh installation reserves stock for storefront orders. Before upgrading an existing store, read the [transition instructions](operations.md). Existing orders retain their original terms.

1. In the owner dashboard open **Оплата и доставка** (Payment and delivery) → **Способы оплаты** (Payment methods). Verify the reservation period. Pay on receipt allows packing before payment.
2. For a separate test, enable **Перевод по реквизитам** (Bank transfer). Enter fictitious instructions only. Keep the 72-hour reservation and **Требовать подтверждение оплаты перед упаковкой** (Require payment confirmation before packing) selected. Save the settings. Each method accepts 1–720 whole hours. Keep at least one method enabled.
3. Place a new transfer order. The buyer sees the instructions in their order. Verify that packing is unavailable before confirmation. In the order details check the amount and currency. Use **Подтвердить поступление оплаты** (Confirm receipt of payment) to simulate receipt of the full amount. Check that the automatic cancellation deadline disappears. Packing deducts the stock once.
4. If the seller disables confirmation before packing, they can record receipt later. An expired unpaid reservation prevents both packing and confirmation. Simulate all payments and refunds. There is no banking connection.

A new installation uses schema 0100. To upgrade to rc.3, start from 0.1.47-rc.2 on 0100. From rc.1, [upgrade to rc.2](operations.md#update) first. Application rollback keeps the database on 0100. Read the [recovery procedure](operations.md#roll-back). For another clean trial, use a separate installation and retain the original data. Keep Core private. The [order entry points](operations.md#order-entry-points) have different authentication and reservation rules.

## Paid connectors

Installing 1sell and placing a first order require no purchase. In the dashboard open **Интеграции** (Integrations) → **Центр расширений** (Extension center) → **Каталог** (Catalog). Choose a country and find the marketplace. Check compatibility and permissions. For Ozon, Wildberries and Yandex Market, **Paid connector** means a separate package for a self-hosted shop. **Terms and purchase on GitSell.ru** opens the regional listing. Check availability, price, term, download access and the supplier’s conditions there. The dashboard does not display a live sales status. Core checks access for each shop. Buying a package does not activate it in SaaS. Leave purchases and real connections out of this preview test.

- Ozon, Wildberries and Yandex Market each use a separate connector. If the purchase terms cover all your own shops, verify ownership of each with the supplier. Each installation and shop pair needs its own permission to run within the purchase term.
- Run `./install.sh identity` from the installation directory. The first call creates a persistent identifier. Send the verified supplier the `installation_id` and shop ID (initially `default`) through a trusted channel. The same shop name on another server does not identify this installation. Keep your local files private.
- Downloading the package alone does not grant permission to run it. Compare its version and SHA-256 with the delivery receipt. Use a separate worker following the supplier’s instructions. A valid entitlement and a current license revocation list are required. Stop if verification is unavailable. Keep external integrations disabled in this preview.

## Storefront themes

Choose **Storefront catalog** in the extension center or open **Оформление витрины** (Storefront appearance) from the dashboard. Previewing a design leaves the live site unchanged. The standard design is sufficient for a first order. Studio Pro requires a separate signed entitlement to the chosen version. A connector license does not cover it. The [template guide](storefront-templates.md) explains verification, import, publication and recovery.
