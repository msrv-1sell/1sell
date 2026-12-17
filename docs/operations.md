English · [Русский](operations.ru.md) · [1sell](../README.md)

# Back up, restore and update

Run maintenance commands from the installation directory. `./install.sh compose ps` shows service state using that installation's Compose project.

## Protect the installation

- Limit access to the host, Docker and the seller dashboard. Restrict access to `.local/state.json`, `.local/owner.json` and `.local/tls/server.key`. Keep the `.local` directory outside version control and public web paths.
- Keep PostgreSQL, Redis and Core off public interfaces. The Compose deployment uses internal networks for the applications. Only Nginx joins the edge network and publishes the storefront and dashboard over HTTPS. Review the published ports after changes to Docker or the firewall.
- External integrations, provider sign-in, email, payments and AI services are outside the preview setup. Keep them disabled for local and recovery tests.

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

Use the installer revision that matches the saved `versions.json`. For a rehearsal use an isolated host, with a copy of the complete backup readable only by the restoring user. The backup carries its original Compose project name, site names and ports. Make sure that they are available on the target and that the recovered site cannot reach live providers. On an existing installation, restoration requires the same Compose project and replaces the running data with the selected backup.

```sh
./install.sh verify-backup /secure/backups/onesell-copy
./install.sh restore /secure/backups/onesell-copy --confirm
```

Sign in as the owner and check a known product with an image, its stock, and an existing order. Verify the storefront and dashboard before directing any user traffic to the restored instance.

## Update

1. Keep the current installer revision and a verified external backup. Rehearse the update against an isolated restore first.
2. In the same installation directory, check out the target 1sell revision. Keep `.local` in place and verify the pinned sources with `./install.sh verify-sources`.
3. Run `./install.sh update` in a maintenance window. The installer prepares the new build, saves a pre-update backup and migrates a copy into new volumes. If activation fails, it restarts the previous instance when its volumes are available. Confirm that the storefront, owner sign-in, product media and a test order work before resuming normal traffic.

## Roll back

Run `./install.sh rollback --confirm` in a maintenance window to return to the previous installed build. The installer checks that its schema matches the running database before using the current data. Keep the local previous build and its images available.

If the schema changed, use the matching older installer to restore the pre-update backup separately. Reconcile orders and other changes made since the backup before switching traffic. Keep the active installation available until the recovery has been verified.
