English · [Русский](operations.ru.md) · [1sell](../README.md)

# Back up, restore and update

Run maintenance commands from the installation directory. `./install.sh compose ps` shows service state using that installation's Compose project.

## Installation identity

Run `./install.sh identity` to get the installation's UUIDv4 as a JSON object with `installation_id`. Use that value when a supported connector or storefront publisher asks which self-hosted installation to bind. The command can run before setup and needs neither Docker nor a storefront template.

The UUID lives in the owner-only file `.local/installation-identity.json`. Keep it with the current operator state of this installation. Updates and data recovery on the same host preserve it. A backup of the store leaves the identity behind, so a separate installation restored on another server gets its own UUID. Report only the printed UUID to an issuer.

## Protect the installation

- Ports do not isolate cookies in a browser. In the local demo, the browser can send cookies for `localhost` to both 8443 and 9443 when the path matches. Nginx removes the seller session from storefront and media requests and forwards only the production seller session to the dashboard. Use distinct hostnames for browser-level cookie separation. The demo keeps the shared hostname.
- Limit access to the host, Docker and the seller dashboard. Restrict access to `.local/state.json`, `.local/owner.json` and `.local/tls/server.key`. Keep the `.local` directory outside version control and public web paths.
- Keep PostgreSQL, Redis and Core off public interfaces. The Compose deployment uses internal networks for the applications. Only Nginx joins the edge network and publishes the storefront and dashboard over HTTPS. Review the published ports after changes to Docker or the firewall.
- External integrations, provider sign-in, email, external payments and AI services are outside the preview setup. Keep them disabled for local and recovery tests.

## Password and TLS maintenance

Use the installer to rotate the first owner's password. It updates PostgreSQL and the protected `.local/owner.json`. Open a new browser session and verify the new credentials. Use the updated file as the source for later rotations.

```sh
./install.sh rotate-password
```

For an external installation, supply the replacement certificate chain and its private key together. The certificate must cover the existing storefront and dashboard names. Verify both URLs after renewal.

```sh
TLS_CERT_FILE=/secure/tls/fullchain.pem TLS_KEY_FILE=/secure/tls/privkey.pem ./install.sh renew-tls
```

For the local generated certificate, run `./install.sh renew-tls` and trust the new `.local/tls/server.crt` in your test browser.

## Back up

Plan for a brief interruption. The installer pauses services that write data, produces a PostgreSQL dump and copies media, Redis, the source manifest, the original owner file and TLS settings. It validates `SHA256SUMS` and restarts the services. The `backup` command prints the absolute path of the private directory under `.local/backups/` to standard output.

```sh
backup_path=$(./install.sh backup)
./install.sh verify-backup "$backup_path"
```

Copy the complete private backup directory, including `SHA256SUMS`, to separate encrypted storage with restricted access. Keep the matching installer revision available. A checksum check verifies the files. A restore on a separate host verifies that the store can actually use them.

## Restore

In a new directory, check out the installer revision that matches the backup’s `versions.json`. Do not run `./install.sh` before restoring. Put the complete backup in an owner-only directory and verify it. Use a disposable or isolated host for recovery tests and make sure no live providers are reachable.

The installer uses the backup’s Compose project name, DNS names and ports. The project and ports must be free on the target host. In a new installation directory you can choose a distinct project with `COMPOSE_PROJECT_NAME` on the restore command. To replace the data of an existing installation, use its existing project. If the backup used an external bind address, explicitly pass that same `BIND_ADDRESS` on the restore command. The new project name does not change the stored hostnames or ports.

```sh
./install.sh verify-backup /secure/backups/onesell-copy
./install.sh restore /secure/backups/onesell-copy --confirm
```

If the backup’s certificate expired, add `--renew-tls` to the restore command. With a local certificate this generates a new certificate. For external HTTPS, supply a valid replacement chain and key via `TLS_CERT_FILE` and `TLS_KEY_FILE`. Recheck both HTTPS sites.

Sign in as the owner and check a known product with an image, its stock, and an existing order. Verify the storefront and dashboard before directing any user traffic to the restored instance.

## Update

1. Keep the current installer revision and a verified external backup. Rehearse the update against an isolated restore first.
2. In the same installation directory, check out the target 1sell revision. Keep `.local` in place and verify the pinned sources with `./install.sh verify-sources`.
3. Run `./install.sh update` in a maintenance window. The installer prepares the new build, saves a pre-update backup and migrates a copy into new volumes. If activation fails, it restarts the previous instance when its volumes are available. Confirm that the storefront, owner sign-in, product media and a test order work before resuming normal traffic.

After an update, the old volumes, images and backups remain available. Once the new version is accepted, verify an independent backup and identify the exact unused resources before manual cleanup. Keep the current volumes, the previous build needed for rollback and the recovery copies. Avoid blanket Docker pruning.

If you enabled a signed storefront template, keep its separate operator ledger current. See [Offline storefront templates](storefront-templates.md) before restoring or rolling back.

## Order entry points

The storefront already reserved stock in rc.4 when reservations were enabled. The installer publishes only two HTTPS sites. The storefront accepts orders at `/api/orders` or `/api/checkout` and uses a server key to contact the internal service. The seller dashboard manages existing orders. Neither site exposes Core’s direct `POST /api/v1/orders` endpoint.

Since rc.5, Core itself has restricted direct writes when reservations are enabled. A new import requires a separately configured trusted integration with `write` or `readwrite` access. Naming a channel in the request does not authenticate the importer. Direct imports follow their own rules and do not create storefront reservations. A previous request can be replayed only when Core can verify its original buyer, guest session or integration. Reconcile older guest orders without a bound session in the seller dashboard.

Before upgrading, pause external writes and identify any clients calling Core directly. Keep its port private and untrusted containers off the shop networks. The standard installation issues no importer keys. Never use the storefront server key for imports. A global `API_KEYS` setting also changes access to other resources, including images. An integration needs a separate access review. Keep external services disabled in this preview.

## Enable reservations in an existing shop

Skip this step for a fresh rc.6 installation. A normal update from [rc.5](preview-0.1.45-rc.5.md) or [rc.4](preview-0.1.45-rc.4.md) retains your checkout mode, settings, orders and reservations. If reservations are already enabled, use only `./install.sh update`. When upgrading from [rc.3](preview-0.1.45-rc.3.md) or rc.2 (schema 0085), a plain `./install.sh update` retains legacy checkout **without stock reservations**. From rc.1, first upgrade to rc.3 using its instructions, verify the data and make a separate backup.

Stop incoming orders and external writes before the transition. Reconcile all outstanding orders against stock on hand. Existing orders receive no retroactive reservations, payment terms or confirmations. Check that the quantity offered for sale already accounts for commitments on those orders.

To opt in, use this command **instead of** the normal update or during the next maintenance window while the shop is still in legacy mode. It updates the applications and activates reservations. Verify the [available payment methods](install.md#check-manual-payment) before reopening. Later updates retain the selected mode.

```sh
./install.sh update --enable-checkout --confirm
```

The installer generates a dedicated key for the storefront server and Core. Docker access and access to `.local` can expose secrets. Keep `compose config` and `inspect` output private. Never copy the key to a browser or edit the settings manually. If the key is lost, stop and restore a verified backup in a separate empty project. Restoration generates a new key. A failure in the new mode must never trigger resubmission through the legacy path.

## Roll back

Run `./install.sh rollback --confirm` with the current installer in a maintenance window. Keep both local builds, their images and a verified independent backup. A same-schema rollback uses a fresh copy of the current data.

**Before returning from reserved checkout to rc.4 or an earlier Core, stop direct clients and isolate Core.** The previous Core can accept a new direct order without checking import permission or reserving stock. The normal command stops before taking the shop offline. Only in an isolated rehearsal, after reviewing the risk, run `./install.sh rollback --confirm --allow-unfiltered-core`. This acknowledgement keeps data checks in force. If isolation is impossible, keep the current build.

If rc.5 was the previous build, run the normal rollback command using the rc.6 installer. Both builds use the same filtered Core. The previous dashboard may show an outdated sales status. Check the regional listing for current terms. A compatible rollback to rc.5 or rc.4 with reservations enabled preserves current orders, reservations, payment terms and confirmations on a copy of schema 0086. An application rollback within 0086 cannot switch checkout modes. Check outstanding orders and the settings version. Run `./install.sh update` to reapply rc.6.

Rollback from `0086_on_prem_manual_payments` to `0085_paid_legal_evidence` requires the original version 1 settings and no history of reservations, payments, refunds, order payment snapshots or confirmations in any shop. These checks also apply when replacing active data from a backup. Even a cancelled reserved order or changing the settings and then restoring their original values prevents that transition. In-place restore requires matching checkout modes.

The earlier pair is `0085_paid_legal_evidence` to `0084_seller_legal_receipts`. For that transition, both hosting journals must be empty across all shops. Skipping a revision is unsupported.

The installer checks before and after stopping writers and again on the rollback copy. Only the newer Core runs the guarded downgrade on that copy. The previous Core must then report the expected schema. If migration fails, the installer tries to restart the original volumes.

An entry in either `hosting_legal_verifications` or `hosting_invoice_settlements` blocks the 0085 to 0084 downgrade and in-place backup replacement. An unavailable check also blocks the operation. Do not remove entries, delete volumes or switch to an older installer to bypass the checks. Stop external writers for the entire maintenance window. The installer cannot check a database whose volumes have already been lost.

For emergency recovery, restore the latest verified backup with the matching installer in a **separate empty project**. Before switching traffic, reconcile orders, reservations, payment confirmations, both journals, source documents and any changes since the backup. Retain the original installation and operator records until recovery is verified.
