English · [Русский](preview-0.1.46-rc.4.ru.md)

# 1sell 0.1.46-rc.4

This testing preview uses [pinned components](../versions.json), Core API 0.1.46 and PostgreSQL schema 0092. Use synthetic data on an isolated Linux test host. Keep external integrations and real payments disabled.

## Base store

Start with an empty directory and a separate Compose project. After checking the installer archive against its SHA-256, follow the [installation guide](install.md) to create a product, place a guest order and inspect it in the dashboard. Payment on receipt reserves stock for 24 hours by default. Bank transfer is off until configured by the seller. The base store requires no purchase or GitSell account. The [offline declarative template](storefront-templates.md) remains available.

## Optional Studio Pro

The public installer can import and build a separately obtained Studio Pro package on your server. It takes an approved archive, release records from the supplier and a registered installation. The standard installation starts with Studio disabled. Commercial sources and media are outside the installer archive. Bring your own store catalog and images.

The optional profile supports one to four registered shops per installation, with ownership confirmed for each shop. Studio uses outbound mTLS to verify rights. The storefront returns to the base layout when it cannot obtain a valid right. Shop records and saved designs remain in Core. The standard installer exposes one public storefront host. Additional storefront hosts require separate routing. The [Studio Pro package guide](studio-pro-package.md) covers the compatible build, registration, staged certificate rotation and suspension. This preview does not open sales or enable Studio in existing shops.

## Update and recover

Close customer access, pause writes and verify a backup using the existing installer. Preserve its files and the local installation identity. Follow the [update procedure](operations.md#update).

- From 0.1.46-rc.1, rc.2 or rc.3, use `./install.sh update`. Schema 0092 stays in place. [Application rollback](operations.md#roll-back) uses current data.
- From 0.1.45-rc.6 with reserved checkout (`manual-v2`), use `./install.sh update --confirm-schema-upgrade`. Recovery to rc.6 requires the pre-upgrade backup and a separate installation. Reconcile later changes before reopening one instance.
- Updates, rollbacks and restores suspend the optional Studio profile. Rebuild on the active installer and confirm the current trust with the operator before activating it again.
