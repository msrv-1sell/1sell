English · [Русский](preview-0.1.46-rc.2.ru.md)

# 1sell 0.1.46-rc.2

This release candidate uses [pinned components](../versions.json), Core API 0.1.46 and PostgreSQL schema 0092. Use synthetic data on an isolated Linux test host. Leave external services and payments disabled.

## Try a new installation

Use an empty directory and a separate Compose project. Check the release field in `versions.json`. Follow [First installation](install.md) to create a product, place a guest order and inspect it as the seller. Payment on receipt reserves stock for 24 hours by default. Bank transfer requires seller configuration. No GitSell account or paid extension is required.

The dashboard explains what remains, what might disappear and what to save before a template change. [Offline template commands](storefront-templates.md) and restore warn on stderr. A card replacement can affect other shops. The installation does not activate the Studio editor, online license service or marketplace workers. Review [cookie isolation](operations.md#protect-the-installation) before sharing a hostname.

## Existing installations

The dashboard enables preview once its handler has loaded. Quickly switching between previews keeps the selected template visible. The Core and buyer storefront versions are unchanged from 0.1.46-rc.1.

Close customer access, pause writes and verify a backup before changing versions. Follow the [update procedure](operations.md#update).

- From 0.1.46-rc.1 run `./install.sh update`. Schema 0092 stays in place. [Application rollback to rc.1](operations.md#roll-back) uses current data.
- From 0.1.45-rc.6 with reserved checkout (`manual-v2`) use `./install.sh update --confirm-schema-upgrade`. There is no downgrade to 0086. To recover, stop the new installation, restore the pre-upgrade backup separately with rc.6 and reconcile subsequent changes. Reopen only one instance.
