English · [Русский](install.ru.md) · [1sell](../README.md)

# First installation

## Prepare a Linux host

- Install Bash, Python 3.11 or newer, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) and the [Docker Compose plugin](https://docs.docker.com/compose/install/linux/) 2.24 or newer. Run `docker compose version` to check the plugin. Use a trusted account with access to Docker. [Docker's post-installation guide](https://docs.docker.com/engine/install/linux-postinstall/)
- Give the installation persistent storage for PostgreSQL, uploaded media and configuration. Choose a separate location for a protected backup.
- If you received an installation archive, compare its SHA-256 with the checksum listed for that exact file before unpacking it. If you build from source, use the public component revisions pinned for the same 1sell build.

## Start a private store

Run these commands from the directory containing `install.sh`. No environment variables are required for the local setup. Run `./install.sh` again to start an installed instance of the same version.

```sh
./install.sh verify-sources
./install.sh
```

Source verification checks the public archives against [`versions.json`](../versions.json) and can run without Docker. Building on a fresh machine needs access to GitHub, Docker Hub, npm, PyPI and system package repositories. Wait for the installer to finish successfully. Core, the worker and scheduler, the storefront, the dashboard and the ingress run alongside PostgreSQL and Redis. The installer runs database migrations before starting the store. `./install.sh compose ps` shows service state.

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

## Publish a product and place a test order

1. In the dashboard, open **Каталог** (Catalogue), then **Добавить товар или обновить по внешнему ID** (Add or update a product). Enter a unique external ID and title. Fill in **SKU**, **Цена в рублях** (price in roubles) and **Остаток, шт.** (stock). Choose **Сохранить товар** (Save product) to make the offer available on the storefront.
2. In a separate browser session, add the product to the cart and open checkout. Complete the name, email and address fields with test data and choose **Создать заказ** (Create order). Leave payment buttons alone. The local checkout can record the order without a payment or a carrier request.
3. Open Orders in the dashboard. Find the order and compare the product, quantity, total and status with the checkout result. This confirms that the storefront and dashboard are using the same store.

Before opening the store to buyers, verify [backup and recovery](operations.md).
