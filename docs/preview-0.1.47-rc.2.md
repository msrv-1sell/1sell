English · [Русский](preview-0.1.47-rc.2.ru.md)

# 1sell 0.1.47-rc.2 candidate

This source candidate uses [pinned public components](../versions.json), Core API 0.1.47 and PostgreSQL schema 0100. Use an isolated Linux test host and synthetic data. The standard shop and manual checkout require no purchase or GitSell account. The schema includes inventory reconciliation and checkout history tables. Installing it does not activate inventory exchange, merchant delivery, payment or shipping providers. Leave external services disabled. Private Studio software is supplied separately and remains optional.

## Install or update

[Fresh installation](install.md) starts on 0100. For an [upgrade](operations.md#update) start with the exact 0.1.47-rc.1 applications on 0093. Stop customer traffic and writes, make and verify a backup with rc.1 and retain all original files, images and volumes. Keep `.local` in place. With the rc.2 installer run `./install.sh verify-sources`, then `./install.sh update --confirm-schema-upgrade`. The one-way migration operates on a restored copy.

## Recovery

[Application rollback](operations.md#roll-back) uses the rc.1 applications with a copy of the latest data on schema 0100. Keep the rc.2 installer and migration image. Unfinished adapter work or retained stock guards prevent rollback. Restore a backup of 0100 with rc.2. To return to 0093 use rc.1 and the backup taken before migration. Use a separate empty project for recovery and allow only one instance to serve traffic.
