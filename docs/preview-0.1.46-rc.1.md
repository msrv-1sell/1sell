English · [Русский](preview-0.1.46-rc.1.ru.md)

# 1sell 0.1.46-rc.1

This release candidate uses [pinned components](../versions.json), Core API 0.1.46 and PostgreSQL schema 0092. Use synthetic data on an isolated Linux test host. Leave external services and payments disabled.

## Try a new installation

Use an empty directory and a separate Compose project. Check the release field in `versions.json`. Follow [First installation](install.md) to create a product, place a guest order and inspect it as the seller. Payment on receipt reserves stock for 24 hours by default. Bank transfer requires seller configuration. No GitSell account or paid extension is required.

The dashboard explains what remains, what might disappear and what to save before a template change. [Offline template commands](storefront-templates.md) and restore warn on stderr. A card replacement can affect other shops. The installation does not activate the Studio editor, online license service or marketplace workers. Review [cookie isolation](operations.md#protect-the-installation) before sharing a hostname.

## Existing installations

**The transition to 0092 is one way.** The only supported previous installer is [0.1.45-rc.6](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.45-rc.6) with reserved checkout (`manual-v2`). Keep that installer and a verified pre-upgrade backup. [Read the rehearsal and recovery steps](operations.md#update) before using `./install.sh update --confirm-schema-upgrade`. An ordinary update stops before switching from 0086.

Never use rc.6 with migrated data. To recover the old version, stop the new instance and restore the pre-upgrade backup separately with rc.6. Reconcile all later changes before choosing the single instance that may serve orders. [Rollback](operations.md#roll-back) is restricted to compatible local builds of this release on 0092.
