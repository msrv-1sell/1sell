English · [Русский](preview-0.1.47-rc.3.ru.md)

# 1sell 0.1.47-rc.3 candidate

Use an isolated Linux test host and synthetic data. Keep external integrations, payments and provider credentials disabled. The [pinned public components](../versions.json) use Core API 0.1.47 and PostgreSQL schema 0100. A standard shop and its first manual order require no GitSell account, purchase or private package. Studio and marketplace connectors are optional and supplied separately.

## Check the changes

After [installation](install.md), sign in and open **My profile**. Check the email address and verification status. Sign out and confirm that the page prompts you to sign in again. Open a product with a Markdown description to compare the preview supplied by Core with the original text. The buyer storefront is unchanged.

## Upgrade and recover

[Update from rc.2](operations.md#update) on 0100 with `./install.sh update`. From rc.1 on 0093, first use the [published rc.2 installer](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.47-rc.2) to complete the migration. Keep the matching installers, backups, images, volumes and separate entitlement records.

[Application rollback](operations.md#roll-back) uses the latest data on new volumes, still on 0100. Stock guards and unfinished adapter operations or receipts prevent returning to rc.2. Restore each backup in an empty project using the release recorded in its `versions.json`. A backup taken after returning to rc.2 requires rc.2.
