English · [Русский](preview-0.1.47-rc.1.ru.md)

# 1sell 0.1.47-rc.1

This testing preview uses [pinned components](../versions.json), Core API 0.1.47 and PostgreSQL schema 0093. Schema 0093 preserves item details for test refund receipts. Use an isolated Linux host and synthetic data. Keep external integrations and real payments disabled.

## Install or update

A [fresh installation](install.md) starts on 0093 with the standard storefront. No purchase or GitSell account is required. Studio Pro is optional and supplied separately.

To [upgrade from 0.1.46-rc.5](operations.md#update) on schema 0092, pause writes, verify a backup and keep both the original installer and `.local`. With the new installer, run `./install.sh verify-sources` and then `./install.sh update --confirm-schema-upgrade`. Rebuild and explicitly activate any optional Studio profile for the installed version.

## Recovery

[Application rollback](operations.md#roll-back) restores the previous rc.5 applications while retaining schema 0093 and newer records. Keep using the 0.1.47-rc.1 installer. Recover schema 0092 only from the pre-upgrade backup in a separate empty project with rc.5.
