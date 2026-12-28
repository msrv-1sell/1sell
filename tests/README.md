# Local installation smoke test

The separate `python3 -IB tests/nginx_cookies.py` check uses the cached, pinned Nginx image from `compose.yaml` after setup. It requires Docker and OpenSSL. It runs with networking disabled, temporary Unix sockets, a test TLS certificate and synthetic cookie values. It reads no installation data. To use a local Nginx binary without Docker, pass `--nginx /path/to/nginx` as a regular user.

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
./install.sh compose down
# Continue from a second unpacked copy of this precise installer in the same shell.
cd "${EMPTY_INSTALLER_DIR:?Set the path to the separate installer with no .local}"
export COMPOSE_PROJECT_NAME="recovery-$(date +%s)"
./install.sh restore "$backup" --confirm
python3 -IB tests/smoke.py --verify --browser
```

- `--create --browser` checks the empty shop and signs into the dashboard. At 390 and 1440 pixels it opens all six owner setup steps, follows the original integrations link to the extension center and checks the appearance gallery, uses Russian and English controls, checks the disabled provider profiles and waits for the preview control to be enabled before pressing Enter exactly once per preview. Check the three paid connector cards in Russian and English, including their regional destinations, without opening external links. This tour must leave the store unchanged. Starter Basic must be selectable and Studio Pro must remain unavailable without an entitlement. The browser blocks external requests and flags any attempt to leave the local site.
- The test then creates one product with stock. A separate guest browser context adds the item to the cart, sets the quantity to two, fills in a synthetic address and clicks «Создать заказ». The direct flow checks one order, a visible receipt, an empty cart after reload and matching order details in the dashboard. For a separate clean installation, add `--retry` to `--create --browser`. The test drops the first real HTTP 201 before it reaches the storefront code. It uses the button to retry the same submission, compares the payload and order ID, then checks one order, the original receipt and a preserved cart. The installation workflow runs each case on a fresh isolated runner. The local dashboard must not show hosted billing or the hosted MCP address.
- `--verify` signs in again and checks the original product and offer identifiers, order ID, timestamp, item, price, quantity, total and unpaid status. Add `--browser` to check both interfaces again. Omitting `--browser` during creation uses APIs for product and order creation and skips the UI, receipt and cart cleanup checks.
- `--mark` changes the sample title after the backup. A subsequent `--verify` should fail until recovery restores the title. On a disposable GitHub runner the workflow instead removes the test volumes before recovery and also checks uploaded storage.

The Core probes run through `./install.sh compose exec -T core` so Core needs no published port. Credentials pass through stdin. The only persisted test state is `$RUNNER_TEMP/1sell-smoke.json`, with synthetic identifiers and an order timestamp. Keep the installation directory and backups private. Delete the temporary state when finished. Do not retry creation on a partially populated shop.

The historical job uses the published rc.2 installer and its tests. It starts with the exact 0.1.47-rc.1 tag on 0093. It creates two accounts, media, two orders, stock, a held reservation and a consumed one with a confirmed manual payment. It checks refusal without confirmation and migrates a copy to 0100. It compares records privately, edits payment settings, inserts synthetic history and checks that an unresolved receipt blocks application rollback before downtime.

The workflow then resolves the receipt, runs the rc.1 applications on 0100 with the rc.2 migrator, backs up that state and returns to rc.2. It restores the later 0100 backup with rc.2 and the original 0093 backup with rc.1 in separate empty projects, one at a time. Each installer refuses the opposite schema. The installation workflow tests clean setup, both checkout paths, template warnings, revocation, recovery, update and same-schema rollback.

The install jobs add `--review` to `--create --browser` on isolated shops only. The gallery checks publisher attribution, version-specific verification and external storage information in both languages and sizes. The additional step saves a Starter Basic draft, cancels publication and checks the public view, then verifies a new confirmation is required and publishes once. The direct job uses English at 1440 pixels and retry uses Russian at 390 pixels. The image checks also verify the Core policy snapshot and compare the packaged client declaration with the source file.

The second upgrade job starts with the exact rc.2 release on 0100. It rejects the migration flag, upgrades a copy to rc.3 and creates another order and confirmed transfer. A pending receipt must prevent rollback. After settlement the job returns to the rc.2 applications on new volumes and then back to rc.3. It restores the pre-update, rolled-back and current backups with their matching installers in three separate projects. Each project must retain its own orders, settings, users and media.

The browser checks open the product detail and the owner profile in both languages on 390 and 1440 pixel viewports and verify that sign-out hides the email address. Only the disposable install jobs seed a Markdown description for the sample product. The recovery step uses `--verify --browser --preview` to check the rendered description, stripped controls and original Markdown.
