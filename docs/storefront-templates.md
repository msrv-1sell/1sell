English · [Русский](storefront-templates.ru.md) · [Operations](operations.md)

# Offline storefront templates

The 0.1.46 release candidate can use the declarative Studio Pro preview in a self-hosted installation. The standard storefront remains available when the installation has no entitlement or the confirmation has expired. The preview uses the existing storefront renderer. It contains presentation settings such as theme, accent and layout.

Run these commands from the installation directory as the account that owns it. This preview uses Linux Docker Engine with ordinary host UID and GID bind mounts. Core runs as UID 10001 and receives read-only access to the operator's inputs and ledger. Initialization and import use the same local Core image in a temporary container with networking disabled. No private signing key is needed on the shop server.

## Before changing a template

Open the preview and check the name, version and publisher. The “Verified by 1sell” label applies only to the information for the displayed version. A publisher name alone does not imply verification. Read the storage, retention and export instructions. If anything is unknown, check with the publisher. Review the draft and publication separately. Cancelling publication keeps the current storefront live. Review the terms again when reopening the confirmation.

The Core image build checks the pinned policy and schema digests. The [client declaration](https://github.com/msrv-1sell/1sell-storefront/blob/8c45fcf87518489bb124fc046b9ec15156800048/1sell.storefront.json) describes the application’s data, limitations and copy instructions. It does not register a template or grant access.

In the offline preview shipped with `0.1.46-rc.3`, a template change leaves products, orders, appearance settings and publication history in the shop. Customers can see the standard layout instead of the paid layout after a version change, suspension, revocation or expiry. **A replacement card (`import --card`) is shared by the installation.** Check every shop that uses the old version before replacing it. Each shop needs its own valid entitlement and publication for the new version.

Before a planned change, take and verify a store backup during a quiet period. Writers pause briefly. Keep the copy protected.

```sh
backup_path=$(./install.sh backup) && ./install.sh verify-backup "$backup_path"
```

Separately preserve `.local/installation-identity.json` and the current operator directory described under [Recovery](#recovery). The store backup cannot restore access. A restore replaces shop data with the saved snapshot, so changes made after that snapshot will be missing. If another provider holds assets, settings or customer data, use its own export tools and check that you can read the export before switching. The preview does not migrate those records or guarantee that another layout will display them.

Read the warning in advance with `./install.sh storefront-template --help`. Before `init`, `import`, `suspend`, `resume` and `restore`, the installer writes a notice to stderr. It uses the first nonempty value of `LC_ALL`, `LC_MESSAGES` and `LANG` (Russian for a Russian locale, English otherwise). No extra prompt reads the signed document or changes the result on stdout. **Apply revocations immediately**, even when a planned backup is pending.

## Set up trust

Obtain the publisher ID and RSA public key through a trusted channel. Confirm the key fingerprint independently before importing anything. The issuer uses a separate RSA signing key of at least 2048 bits.

```sh
./install.sh identity
./install.sh storefront-template init --publisher-id verified-publisher --public-key /secure/publisher.pem
./install.sh storefront-template identity
```

Both identity commands report the same installation UUID. The general command works before template setup and can also be used for connectors. Give the verified issuer that UUID, the shop ID and the selected Studio Pro version. Requests for the same shop ID on another server have a different installation UUID. Keep the existing identity and its operator ledger together. Initialization refuses to replace them.

## Import, renew or revoke

Have the verified issuer supply a signed entitlement for the exact shop, installation and declaration. The preview does not require the issuer to be online during import or storefront use. The installer reports `imported` or `unchanged`. A rejected document returns a nonzero exit code.

```sh
./install.sh storefront-template import /secure/current.signed
./install.sh storefront-template import - < /secure/current.signed
./install.sh storefront-template import /secure/renewal.signed --card /secure/studio-pro.json
./install.sh storefront-template import /secure/revocation.signed
```

Use `--card` for a new declaration version together with its matching active document. Core verifies the publisher signature, installation, purchase, version, card hash and sequence. Routine renewal extends the confirmation only up to the original paid expiry. A confirmation lasts at most 24 hours. An accepted revocation is terminal for that entitlement, including when a previously valid document is replayed.

If a card update is interrupted, repeat the import with the same signed document and card. Core uses the standard layout while the card and entitlement differ.

After import, reload the seller dashboard's Appearance page. Select and publish the template there while it is available. If an updated declaration changes the version, select and publish that version. A revoked or expired published layout falls back to the standard layout at the next check. Seller settings and publication history remain available.

## Recovery

The operator state lives in `.local/storefront-entitlements/`, outside the application volumes and the installer backup file set. Keep the current operator state in separate protected custody. Preserve its permissions and keep a current copy synchronized with the authoritative issuer records. An ordinary shop backup carries the selected layout and its history, while the entitlement ledger and trusted key stay on the operator's host.

Restoring data on an existing installation suspends paid templates. A new restore starts without an identity unless the operator has separately retained the current state from that exact installation. Before re-enabling, reconcile that state against the issuer's current records and import any newer revocations or confirmations. Then confirm explicitly.

```sh
./install.sh storefront-template suspend
./install.sh storefront-template identity
./install.sh storefront-template resume --confirm-current-ledger
```

Rollback keeps the current operator state. This installer does not enable the online Studio editor or its license service. Avoid restoring an earlier operator directory or a whole-host snapshot containing it. The offline installer cannot distinguish a manually rolled-back ledger from the current ledger. A missing ledger blocks initialization and resume for an already provisioned identity. If recovery is impossible, keep the old entitlement suspended and arrange a new verified binding for a separate installation. The preview provides no local reset or license transfer command.
