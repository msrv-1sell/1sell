English · [Русский](studio-pro-package.ru.md) · [Install 1sell](install.md)

# Install a purchased Studio Pro package on your server

Use installer 0.1.47-rc.1 or 0.1.46-rc.5 for this registration. Rebuild the
profile for the installed release after changing versions. Update an
existing installation in place, keep `.local` and review the
[backup and recovery instructions](operations.md). The base store works
without a purchase. Studio Pro requires its own purchase.

## Check the downloaded `.tgz`

In GitSell.ru, open **Мои подписки**, select your Studio Pro invoice, and
obtain the retained release attachment and the terms recorded with that invoice.
The hosting platform's automatic source snapshot is a different file.
Request the private registration kit for that invoice at `support@gitsell.ru`.
It contains the `1sell-studio-release-v1` `pin.json`
for the approved GitSell release and a separate `release.json` recording the
supplier's verification of the private GitHub release and asset. On the Studio Pro
listing on GitSell.ru, independently check the SHA-256 for the attachment,
`pin.json` and `release.json` against your three files. The checksum file in
the kit verifies the transfer. Read the expected values from the listing itself.
If a value is missing or differs, stop before import and ask support to verify it.
The two records have the same publisher, repository and release fields, with
`verified_at` and `available_at` present only in `pin.json`.
Use the two JSON records for import and keep them private.

Set `ARCHIVE`, `ARCHIVE_SHA256`, `PIN`, `PIN_SHA256`, `RELEASE` and
`RELEASE_SHA256` to the approved inputs. Use absolute paths and keep the downloaded file's original
name. Run the following in the 1sell installation directory on Linux x86-64.

```sh
printf '%s  %s\n' "$ARCHIVE_SHA256" "$ARCHIVE" | sha256sum --check --
./install.sh studio import --archive "$ARCHIVE" --pin "$PIN" \
  --pin-sha256 "$PIN_SHA256" --release "$RELEASE" --release-sha256 "$RELEASE_SHA256"
```

The importer verifies the release evidence and the whole archive before
unpacking. It preserves the exact original and creates an editable copy under
`.local/studio-pro/packages/<archive_sha256>/edit`. Re-importing the same
release preserves edits. You need neither a checkout of the private repository
nor GitHub access. Inside the package see `docs/licensing.md` and the five MIT
notices. The package README also covers developer checkout tasks. For this
installation skip `npm test`, `npm publish`, the demo commands and `npm install`
inside the `.tgz`. The closed archive ships without the developer test suite,
its lockfile and pilot photos.

## Build with the trusted storefront lock

Use Node 24 (24.15 or newer in the 24.x series), npm 12.2.3, Git and bubblewrap.
The build requires permission to create
an isolated user and network namespace. The sandbox mounts a verified copy of
public dependencies read-only, with no network, operator home, Docker socket or
licence secrets. Resolve npm dependencies before opening the private package
in a build workspace.

`./install.sh verify-sources` fills the installer's cache with pinned public
source archives. In the same installation directory, run this once for a clean
public dependency directory. `STOREFRONT_SHA` and `STOREFRONT_SHA256` come from
`components.1sell-storefront` in `versions.json`.

```sh
./install.sh verify-sources
umask 077
DEPS=$(mktemp -d)
SOURCE="$PWD/.local/cache/1sell-storefront-$STOREFRONT_SHA.tar.gz"
PREFIX="1sell-storefront-$STOREFRONT_SHA"
printf '%s  %s\n' "$STOREFRONT_SHA256" "$SOURCE" | sha256sum --check --
tar -xOf "$SOURCE" "$PREFIX/package.json" > "$DEPS/package.json"
tar -xOf "$SOURCE" "$PREFIX/package-lock.json" > "$DEPS/package-lock.json"
(cd "$DEPS" && npm ci --include=dev --include=peer --include=optional \
  --legacy-peer-deps=false --ignore-scripts --no-audit --no-fund)
./install.sh studio build --archive-sha256 "$ARCHIVE_SHA256" \
  --dependencies "$DEPS/node_modules"
```

The lock includes esbuild as a peer dependency and its Linux binary as an
optional dependency. Keep both enabled. The installer checks the public
dependency lock and extracts the verified
public storefront archive. It verifies and applies the integration patch to
six expected files in a temporary copy. It compares compiled Studio files to
the published package for an unedited build. The built storefront runtime and
MIT notices remain on disk under `.local/studio-pro`. The standard Docker
images only contain public application code. The running storefront mounts
the compiled private files read-only, with a writable temporary cache.
The browser loads the Studio renderer and its styles after Core allows the
published design for that shop. The standard storefront remains usable if the
deferred download fails. When a later check removes access, the live page
switches back and removes the Studio styles. Previously loaded chunks can still
exist in the browser cache.

## Activate after registration

Run `./install.sh studio register`. It creates or reuses the installation UUID,
generates a 3072-bit RSA key and a separate owner-reference key locally,
and prints a path to the CSR (`client.csr`). Send the purchase reference,
UUID, CSR and list of shop IDs to `support@gitsell.ru`. Keep `client.key` and
`owner-ref.key` on your server. Repeating registration keeps the same keys.
The operator returns the service ID, HTTPS mTLS origin, registered shop IDs,
the signed client certificate and the trust files. Enrollment still requires confirming ownership in each
shop's dashboard using the same account that owns that shop. Registration
alone, a copied UUID, or access to a different shop grants no right.

Use a private `0400` or `0600` config file owned by the account running the
installer. Its entire JSON object has `installation_id`, `service_id`,
`origin` and `stores`. Use the operator-issued configuration. The file may be
up to 64 KiB, and `stores` is a nonempty array of unique, valid shop IDs.
The origin is an HTTPS origin without a path, user info or query. Use only the
origin approved by the operator. Restrict outbound access for the Studio
profile to that service in your site firewall. The installer publishes no
licence port. Core and its worker make the outbound mTLS calls. The network
deadline is four seconds per call. Beat schedules refresh every 30 seconds and
the worker processes larger lists in batches. The optional local witness stays
on Core loopback.

Place only the four files returned by the operator into the private directory
`REPLY`: `publisher.pem`, `pins.json`, `ca.pem` and `client.pem`. Run
`./install.sh studio provision --reply "$REPLY"` using its absolute path. It
verifies that the certificate matches the local CSR and installs the four
files next to the locally generated keys with single links, mode `0400` and
UID:GID `10001:10001`. It prints the credentials directory. Core and its
worker receive read-only file mounts. `pins.json` contains the pinned
publisher, selected version and release records for Core. It must match the
approved import. Use file paths only, and keep the contents out of shell output,
container images, source control and any AI session.

Suspend the offline template if one is active. Set `RUNTIME` to the ID from the
build, `CONFIG` to the private config and `CREDENTIALS` to the absolute
credentials directory. The explicit activation recreates services on the
same store volumes. It also invalidates cached decisions for the registered
shops so the peer must confirm them afresh.

```sh
./install.sh studio activate --archive-sha256 "$ARCHIVE_SHA256" \
  --runtime "$RUNTIME" --config "$CONFIG" --credentials "$CREDENTIALS" --confirm
./install.sh studio status
```

For each shop, start linking as its owner in the 1sell dashboard. In **Мои
подписки** on GitSell.ru, open the same paid purchase, select **Привязать установку
для лицензии** (Link an installation for the licence) and confirm using that
shop's code. Return to the same 1sell session to finish linking. Start a new
request if the code expired. Validate and publish the shop's design, then check
a storefront page and cart in a separate browser. One purchase can cover the
shops you own on the same registered installation. The standard installer
publishes one storefront address. Each additional public hostname needs its own
TLS and trusted routing to the intended shop. The registration list controls
licence checks.

## Extend an existing registration

1. If you are on rc.4, back up and update to rc.5 using the [update procedure](operations.md#update).
   Keep `.local` and rebuild the Studio runtime on the active installer.
2. Ask `support@gitsell.ru` for a replacement bundle using the same purchase,
   installation UUID and CSR. Supply the complete desired list of shops.
   The operator issues `config.json` and `provision/` for the replacement verifier.
   Keep your existing private keys and use the approved list from the new bundle.
3. Coordinate the switch with the operator and run `./install.sh studio suspend`.
   The base storefront serves customers during the switch. Stage the new bundle
   with `./install.sh studio provision --reply "$NEXT_REPLY" --stage`, where
   `NEXT_REPLY` is the absolute path to the replacement `provision/`.
   Stop if staging fails. Use its returned credentials directory and the
   replacement `config.json` in the `studio activate` command above.
4. Link each shop to the same purchase again as its current owner. Once its
   new entitlement is verified, explicitly publish the saved design again.

## Rotate the client certificate or CA

Ask the verified operator to rotate the registration for the same installation
UUID, CSR, purchased release and shops. Confirm the new certificate, HTTPS CA
and publisher-key fingerprints through the operator's independently verified
channel. Use a separate `NEXT_REPLY` directory with the four files listed above.
The operator may renew the client certificate or change its issuer while
keeping the local RSA key. Update `ca.pem` when trust in the HTTPS verifier
changes. An approved update to `publisher.pem` can keep the same publisher ID.
A different publisher ID requires a separately approved release pin and a fresh
binding. This installer does not transfer a purchase to a different publisher
or owner.

```sh
(
  set -eu
  STAGED=$(./install.sh studio provision --reply "$NEXT_REPLY" --stage)
  NEXT_CREDENTIALS=$(python3 -c '
import json, sys
from pathlib import Path
result = json.load(sys.stdin)
path = Path(result["credentials"])
if result["status"] != "staged" or not path.is_absolute() or not path.is_dir():
    sys.exit("Studio credential staging did not return a usable directory.")
print(path)
' <<EOF
$STAGED
EOF
  )
  ./install.sh studio suspend
  ./install.sh studio activate --archive-sha256 "$ARCHIVE_SHA256" \
    --runtime "$RUNTIME" --config "$CONFIG" --credentials "$NEXT_CREDENTIALS" --confirm
  ./install.sh studio status
)
```

Staging checks that the new certificate matches the saved CSR and local key,
then writes a separate private directory. The working credentials, locally
generated owner-reference key and exact purchased archive are preserved. Use
the updated operator-approved config if the verifier origin has changed.
Coordinate the cutover with the operator so the verifier rejects the previous
credentials and requires a fresh decision for each shop. After activation,
confirm that the design is available only for the expected shops. If the
operator revoked the previous registration when changing trust, confirm
ownership, link the purchase again and republish the design after the new
entitlement check in each shop. A successful `studio status` alone only confirms
the local profile. If verification fails, leave the standard storefront active
and confirm the current trust with the operator.

## AI edits, suspension and recovery

Give your agent the approved design draft and its revision first. Validate,
compare and preview before publishing as the shop owner. For an authorized
self-hosted code change, work in the release's `edit/src` or `edit/studio.css`.
Keep credentials and buyer data outside the agent workspace. Only these files
are read by `studio build --local-edits`. The installer retains the original,
ignores build-script, lockfile and integration edits, and produces a separate
runtime, which you can review before selecting it with `studio activate`.
Local code executes on the shop server, so review it before activation.

`./install.sh studio suspend` returns to the ordinary storefront on the same
volumes. A revocation or expiry also returns visitors to the ordinary layout
under the Core entitlement rules. Products, orders and saved design versions
remain in Core. The installer checks the selected runtime's inventory on
activation, restart and rollback. A build with changed files cannot be used.
A backup captures shop data and its designs. Keep the exact
archive, authorized edits and current installation identity separately and
protected. Never restore old peer credentials or decisions as current rights.
Update, rollback and data restore suspend the optional profile. Rebuild on the
newly active installer, confirm the current identity and trust with the operator,
and activate only after that review. The stored design can be selected again
when the new peer check confirms the required right.
