English · [Русский](operations.ru.md) · [1sell](../README.md)

# Back up, restore and update

Run maintenance commands from the installation directory. `./install.sh compose ps` shows service state using that installation's Compose project.

## Installation identity

Run `./install.sh identity` to get the installation's UUIDv4 as a JSON object with `installation_id`. Use that value when a supported connector or storefront publisher asks which self-hosted installation to bind. The command can run before setup and needs neither Docker nor a storefront template.

The UUID lives in the owner-only file `.local/installation-identity.json`. Keep it with the current operator state of this installation. Updates and data recovery on the same host preserve it. A backup of the store leaves the identity behind, so a separate installation restored on another server gets its own UUID. Report only the printed UUID to an issuer.

## Protect the installation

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

## Roll back

Run `./install.sh rollback --confirm` with the current installer in a maintenance window. Keep both local builds, their images and a verified independent backup. A same-schema rollback uses a fresh copy of the current data.

The only supported schema change on rollback is `0085_paid_legal_evidence` to `0084_seller_legal_receipts`. Both hosting journals must be empty across all shops. The installer checks before stopping writers, after stopping them and on the restored copy. Only the newer Core runs the guarded downgrade on that copy. The previous Core must then report schema 0084. If migration fails, the installer tries to restart the original volumes.

An entry in either `hosting_legal_verifications` or `hosting_invoice_settlements` blocks that downgrade and in-place backup replacement. An unavailable check also blocks the operation. Do not remove entries, delete volumes or switch to an older installer to bypass the checks. Stop external writers for the entire maintenance window. The installer cannot check a database whose volumes have already been lost.

For emergency recovery, restore the latest verified backup with the matching installer in a **separate empty project**. Before switching traffic, reconcile orders, both journals, source documents and any changes since the backup. Retain the original installation and operator records until recovery is verified.
