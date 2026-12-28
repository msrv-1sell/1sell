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

The installer uses the backup’s Compose project name, DNS names and ports. The project and ports must be free on the target host. In a new installation directory you can choose a distinct project with `COMPOSE_PROJECT_NAME` on the restore command. **Restore cannot overwrite active volumes**. Never connect two copies of the shop to customers or external systems. If the backup used an external bind address, explicitly pass that same `BIND_ADDRESS` on the restore command. The new project name does not change the stored hostnames or ports.

```sh
./install.sh verify-backup /secure/backups/onesell-copy
./install.sh restore /secure/backups/onesell-copy --confirm
```

If the backup’s certificate expired, add `--renew-tls` to the restore command. With a local certificate this generates a new certificate. For external HTTPS, supply a valid replacement chain and key via `TLS_CERT_FILE` and `TLS_KEY_FILE`. Recheck both HTTPS sites.

Sign in as the owner and check a known product with an image, its stock, and an existing order. Verify the storefront and dashboard before directing any user traffic to the restored instance.

## Update

**From [0.1.47-rc.2](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.47-rc.2) to rc.3 on schema 0100.** If rc.1 is running, first use the rc.2 installer to finish the transition to rc.2 applications on 0100. This includes rc.1 applications running temporarily on 0100 after a rollback.

1. Block customer access, pause writes and keep integrations disabled. With rc.2 [create and verify a backup](#back-up). Keep both installers, images, volumes, separate keys, installation identity and entitlement ledgers. Check disk space for new images, copies and volumes.
2. Leave `.local` in place and replace the installer files with the reviewed rc.3 files. Run `./install.sh verify-sources`, then `./install.sh update`. The installer rejects `--confirm-schema-upgrade` on this path. It starts the applications on new volumes with a copy of the data on the same schema.
3. Check sign-in, profile, products, stock, orders, reservations, payment settings, media and appearance. Studio stays suspended. After a failure check the active version and original volumes. Allow only one instance to serve traffic.

**To 0.1.47-rc.2 from 0093.** Fresh installations start on 0100. To update an existing shop use the exact [0.1.47-rc.1 installer](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.47-rc.1) and applications on 0093 as your starting point. If an earlier application rollback left rc.5 running, return to rc.1 with the rc.1 installer first. Follow the earlier instructions below only with the named releases.

1. Pause writes, block customer access and keep integrations disabled. With rc.1 [create and verify a backup](#back-up). Retain the installer, images, volumes, installation ID and separate keys. A restore from this copy loses later writes.
2. Keep `.local` in place. Replace the installer files with the reviewed rc.2 files and run `./install.sh verify-sources`. Check free space for both sets of volumes, images and backups. Then run `./install.sh update --confirm-schema-upgrade` once. The installer takes another snapshot with writers stopped and migrates a restored copy on new volumes. It never downgrades the database. Repeat updates within 0100 use `./install.sh update`.
3. Check both accounts, stock, reservations, orders, manual payment settings, media and appearance. Keep optional Studio suspended. Resume access to one instance only. If activation fails, check the active release and volumes before retrying. Keep both sets of volumes.

**0.1.47-rc.1 uses schema 0093.** A fresh installation starts on 0093. For an existing installation, first reach the exact 0.1.46-rc.5 release on 0092 using its own installer. The earlier instructions below apply only to their named releases.

1. Pause writes, block customer access and keep external integrations disabled. Use rc.5 to [make and verify a backup](#back-up). Keep the original installer, images and volumes. Separately protect the installation identity, local registration, keys and appearance files.
2. Keep `.local` in place. Replace the installer files with the verified 0.1.47-rc.1 files. Run `./install.sh verify-sources`. This is a one-way database change. Run `./install.sh update --confirm-schema-upgrade` once. The installer checks the source, creates a backup and migrates a restored copy on new volumes. Later updates on 0093 use `./install.sh update`.
3. Check identity, owner login, orders, stock, payment settings, media and appearance before reopening a single instance. An optional Studio profile stays suspended until a matching build and explicit activation. The original registration remains local.

**From 0.1.46-rc.1 through rc.4 to rc.5**, schema 0092 stays in place. Close customer access and pause writes. Use the existing installer to [make and verify a backup](#back-up), retain it and keep `.local`. Replace the installer files with the verified rc.5 files, run `./install.sh verify-sources` and then `./install.sh update`. Check sign-in, orders, stock, payment settings and media before reopening one instance. The optional profile stays suspended until you rebuild and explicitly activate it with an approved registration. [Studio Pro package guide](studio-pro-package.md)

**From 0.1.46-rc.1, rc.2 or rc.3 to rc.4**, schema 0092 stays in place. Block customer access and pause all writes. [Make and verify a backup](#back-up) with the current installer and keep that installer. Separately protect the [installation identity and entitlement ledger](storefront-templates.md#recovery). Replace the installer files with the verified rc.4 files and preserve `.local`. Run `./install.sh verify-sources` and `./install.sh update`. Check sign-in, orders, stock, payment settings and media before reopening one instance. The optional Studio profile stays suspended until you rebuild and explicitly activate it with the current registration. [Studio Pro package guide](studio-pro-package.md)

**From 0.1.46-rc.1 or 0.1.46-rc.2 to rc.3**, schema 0092 stays in place. All three applications change. Block customer access and pause all writes. With the current installer, [make and verify a backup](#back-up). Keep that installer. Separately protect the [installation identity and entitlement ledger](storefront-templates.md#recovery). Replace the installer files with the verified rc.3 files and preserve `.local`. Run `./install.sh verify-sources`, then `./install.sh update` without the migration flag. Check sign-in, orders, reservations, payment settings and media. Reopen just one instance.

**The move from 0086 to 0092 is one way.** The first owner receives a revision that 0086 cannot preserve. Only the exact `0.1.45-rc.6` installer with reserved checkout and the direct order filter (`manual-v2`) is supported. Check `release` in its `versions.json` and `CHECKOUT_FORMAT` in its private `.local/state.json`. Do not print the whole file or edit these markers.

1. Rehearse in isolation with synthetic data. Close customer access and pause imports and all other writes. Keep both instances closed to new orders until verification is complete.
2. **While still on rc.6**, [make and verify a backup](#back-up). Keep it separately with the matching installer. Rehearse restoring rc.6 in an isolated empty project and stop the rehearsal copy. Separately protect the [installation identity and entitlement ledger](storefront-templates.md#recovery).
3. In the original installation directory replace only the installer files with the verified new release. Preserve `.local`. Run `./install.sh verify-sources`. A plain `./install.sh update` warns and stops before downtime. After reviewing the warning run the following command once.

```sh
./install.sh update --confirm-schema-upgrade
```

The installer builds the applications, saves an additional pre-upgrade backup and migrates a copy into new volumes. If activation fails it attempts to restart the previous installation on its original volumes. Retain the volumes and backups. Verify which instance is running. Check owner sign-in, staff, products, stock, orders, reservations, payment terms and confirmations, media and appearance. Ensure that only one instance is serving before restoring access. For a repeat update of this same build on 0092 use `./install.sh update` without the transition flag.

## Order entry points

The storefront already reserved stock in rc.4 when reservations were enabled. The installer publishes only two HTTPS sites. The storefront accepts orders at `/api/orders` or `/api/checkout` and uses a server key to contact the internal service. The seller dashboard manages existing orders. Neither site exposes Core’s direct `POST /api/v1/orders` endpoint.

Since rc.5, Core itself has restricted direct writes when reservations are enabled. A new import requires a separately configured trusted integration with `write` or `readwrite` access. Naming a channel in the request does not authenticate the importer. Direct imports follow their own rules and do not create storefront reservations. A previous request can be replayed only when Core can verify its original buyer, guest session or integration. Reconcile older guest orders without a bound session in the seller dashboard.

Before upgrading, pause external writes and identify any clients calling Core directly. Keep its port private and untrusted containers off the shop networks. The standard installation issues no importer keys. Never use the storefront server key for imports. A global `API_KEYS` setting also changes access to other resources, including images. An integration needs a separate access review. Keep external services disabled in this preview.

## Enable reservations in an existing shop

Fresh installations already reserve stock. If rc.6 still uses legacy checkout without reservations, first reconcile outstanding orders and stock and follow the [rc.6 transition instructions using rc.6](https://github.com/msrv-1sell/1sell/blob/v0.1.45-rc.6/docs/operations.md#enable-reservations-in-an-existing-shop). Verify the orders, payment settings and a new backup. Earlier orders receive no retroactive reservation.

## Roll back

**From rc.3 to rc.2.** Pause writes, block access and verify a fresh backup. Retain the previous images. Use the rc.3 installer to run `./install.sh rollback --confirm`. Stock guards or unfinished payments, shipments, refunds or receipts block this action. Reconcile the operations and never delete records to allow rollback.

The rc.2 applications start on new volumes with the latest data on 0100. Check orders, stock and media. Use the active rc.2 installer for a normal restart. To return to rc.3 before another update, verify a fresh copy and repeat the rollback command with rc.3, or use its `./install.sh update`. [Restore](#restore) each backup in a separate empty project using the release in its `versions.json`. A copy taken after rolling back to rc.2 requires rc.2.

**From rc.2 to rc.1 applications.** Keep the rc.2 installer and migration image. Pause writes, close access and verify a fresh backup. With the previous rc.1 images still present, `./install.sh rollback --confirm` runs the rc.1 applications on a fresh copy of the current data. Schema 0100, later records and the rc.2 backup format stay in place. Verify data and sign-in. To switch back to rc.2 before another update, repeat the backup and rollback procedure using that same rc.2 installer.

Rollback to rc.1 stops if stock guards exist, including retained guards after disconnecting an inventory source. It also stops for unfinished adapter payments, shipments, refunds or pending receipt events. Keep rc.2 running and reconcile those operations. Never delete records to permit rollback. Ordinary manual payment orders, reservations and completed receipts do not block rollback.

[Restore](#restore) an rc.2 backup with rc.2 even when the backup was taken while the rc.1 applications were running. To recover 0093 use the pre-upgrade backup and the rc.1 installer. Stop the serving project with its matching installer using `./install.sh compose down` without `--volumes`. Restore in a separate empty project. Never let both copies accept traffic.

**On 0093**, pause writes, close access and verify a new backup. Keep the 0.1.47-rc.1 installer and its migration image. With the previous rc.5 images still available, `./install.sh rollback --confirm` returns the applications to rc.5 on a fresh copy of the current data. Schema 0093 and its refund history remain in place. Backups made here require the 0.1.47-rc.1 installer. Check the running versions, identity, login, orders, refunds, stock and appearance. To return to the newer applications, repeat the backup and rollback procedure before any other update. Restore the original 0092 backup only in a separate empty project with rc.5. That backup predates all later writes.

To roll back from rc.5 to the previous local build on schema 0092, close access, pause writes and make and verify a backup. Run `./install.sh rollback --confirm` with the rc.5 installer. Check the running release and current data before reopening access. The Studio profile remains suspended. For a separate restore, use the installer that created the backup.

To roll back from rc.4 to the previous local build on schema 0092, close access, pause writes and make and verify a backup. Run `./install.sh rollback --confirm` with the rc.4 installer. Verify the running release and current data before reopening access. The Studio profile remains suspended. For a separate restore, use the installer that created the backup.

To roll rc.3 back to the previous local build (0.1.46-rc.1 or 0.1.46-rc.2) on schema 0092, close access, pause writes, make and verify a backup and run `./install.sh rollback --confirm` with the rc.3 installer. It runs the previous images on new volumes with current data, including edits made after the upgrade. Keep using the rc.3 installer to manage the installation. Verify the running release and data before reopening access. To restore a backup in a separate empty project use the installer that created that backup.

**There is no downgrade to rc.6 after migration.**

For emergency recovery keep both copies closed to traffic. Stop the new instance with `./install.sh compose down` without removing volumes. In a **separate empty project**, use the original rc.6 installer to [restore the pre-upgrade backup](#restore). It lacks changes made after the snapshot. Reconcile all subsequent orders, payments, stock, owner and staff accounts and revocations before selecting the single active instance. Keep integrations off until discrepancies are resolved. If recovery is unverified, retain the original volumes and keep access closed.
