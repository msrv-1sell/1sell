# Local installation smoke test

Run this only in a clean, **disposable** installation on loopback. Keep the installer defaults for the owner, hostnames and generated TLS certificate. Disable external integrations. The test writes a real product, guest cart and order in the local database. It never requests payment or shipment.

Use the same Python 3.11+ environment for each command. The API checks use the standard library. The browser checks also need OpenSSL, Playwright and its Chromium headless shell. Install those test tools in a disposable environment before isolating the test network. The workflow pins its Playwright version.

From the directory containing the installer, use a fresh, private temporary directory outside the checkout. Keep it through the recovery checks.

```sh
umask 077
export RUNNER_TEMP="$(mktemp -d)"
./install.sh
python3 -IB tests/smoke.py --create --browser
./install.sh
python3 -IB tests/smoke.py --verify
./install.sh rotate-password
python3 -IB tests/smoke.py --verify
backup="$(./install.sh backup)"
./install.sh verify-backup "$backup"
python3 -IB tests/smoke.py --mark
./install.sh restore "$backup" --confirm
python3 -IB tests/smoke.py --verify --browser
```

- `--create --browser` checks the empty shop, signs into the dashboard and creates one product with stock. It checks the public catalog, adds two units to a guest cart and submits an order through the storefront HTTPS API. Separate Chromium contexts check the storefront and the seller’s order list. The local dashboard must not show hosted billing or the hosted MCP address.
- `--verify` signs in again and checks the original product and offer identifiers, order ID, timestamp, item, price, quantity, total and unpaid status. Add `--browser` to check both interfaces again. Omitting `--browser` during creation uses the seller API to create the product.
- `--mark` changes the sample title after the backup. A subsequent `--verify` should fail until recovery restores the title. On a disposable GitHub runner the workflow instead removes the test volumes before recovery and also checks uploaded storage.

The Core probes run through `./install.sh compose exec -T core` so Core needs no published port. Credentials pass through stdin. The only persisted test state is `$RUNNER_TEMP/1sell-smoke.json`, with synthetic identifiers and an order timestamp. Keep the installation directory and backups private. Delete the temporary state when finished. Do not retry creation on a partially populated shop.
