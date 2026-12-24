English · [Русский](preview-0.1.46-rc.5.ru.md)

# 1sell 0.1.46-rc.5

This testing preview uses [pinned components](../versions.json), Core API 0.1.46 and PostgreSQL schema 0092. Use synthetic data on an isolated Linux test host. Keep external integrations and real payments disabled during testing.

## What changed

The optional Studio Pro profile accepts the operator-approved list of shops for one installation without the four-shop quota from rc.4. The list must be nonempty and contain unique, valid shop IDs. One purchase can cover the shops you own. Confirm ownership and publish the design separately for each shop. The standard installer publishes one storefront address. Each extra public hostname needs its own TLS and trusted routing to the intended shop. [Studio Pro package guide](studio-pro-package.md)

To extend an existing registration, ask the operator for a replacement bundle for the full list. Keep the installation UUID, CSR and local keys. The base storefront serves customers during the transition. After switching to the new verifier, link each shop again and republish its design. [Extend a registration](studio-pro-package.md#extend-an-existing-registration)

## Install or update

For a fresh test installation, verify the installer archive and use a separate Compose project. The base store requires no purchase or GitSell account. The separate Studio Pro package is optional and the profile starts disabled. [Installation guide](install.md)

From 0.1.46-rc.1 through rc.4, back up with the current installer, keep `.local` and use `./install.sh update`. Schema 0092 stays in place. The update suspends Studio and keeps the shop data and its saved designs. Rebuild and activate the verified optional profile after checking the new registration. A return to rc.4 uses its original four-shop validation. [Update and recovery](operations.md#update)

The supported upgrade from 0.1.45-rc.6 with reserved checkout (`manual-v2`) requires `./install.sh update --confirm-schema-upgrade`. Recovery to rc.6 uses the pre-upgrade backup and a separate installation. [Recovery procedure](operations.md#roll-back)
