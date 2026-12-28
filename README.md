English · [Русский](README.ru.md)

# 1sell

Run your own online store on Linux. 1sell includes a storefront for buyers, a dashboard for the store owner, and the Core API, PostgreSQL, Redis and background processes they use. The base store works without a GitSell account or a purchase.

**Testing preview.** Use [1sell 0.1.47-rc.2](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.47-rc.2) on an isolated Linux host with synthetic data. Keep external integrations and real payments disabled. Read the [release notes and limitations](docs/preview-0.1.47-rc.2.md).

**This source revision** is the [0.1.47-rc.3 candidate](docs/preview-0.1.47-rc.3.md) for isolated testing. The downloads below are for the published rc.2. If you already have the reviewed candidate files, follow the [included installation guide](docs/install.md). Upgrade to rc.3 from rc.2 on schema 0100.

**Fresh installations** use schema 0100 and reserve stock for 24 hours with payment on receipt. Bank transfer is disabled. Upgrades to rc.2 require 0.1.47-rc.1 on schema 0093. After upgrading you can roll back the applications while keeping schema 0100. Read the [update and recovery procedure](docs/operations.md#update) first.

## Install locally

On Linux, install Bash, Python 3.11 or newer, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) and the [Docker Compose plugin](https://docs.docker.com/compose/install/linux/) 2.24 or newer. Source verification works without Docker. Building the applications requires access to GitHub, Docker Hub, npm, PyPI and system package repositories.

Read the [domain and HTTPS setup](docs/install.md#set-up-your-domain-and-https) before installing on a public interface.

### From the installer archive

Download [1sell-installer-0.1.47-rc.2.tar.gz](https://github.com/msrv-1sell/1sell/releases/download/v0.1.47-rc.2/1sell-installer-0.1.47-rc.2.tar.gz) and [SHA256SUMS](https://github.com/msrv-1sell/1sell/releases/download/v0.1.47-rc.2/SHA256SUMS) into an empty directory. Stop if checksum verification fails.

```sh
sha256sum --check SHA256SUMS &&
tar -xzf 1sell-installer-0.1.47-rc.2.tar.gz &&
cd 1sell-0.1.47-rc.2
```

The README inside the archive predates publication and links to the previous release. If `versions.json` shows `0.1.47-rc.2`, follow the [installation guide in that archive](docs/install.md).

### From Git

```sh
git clone --branch v0.1.47-rc.2 --single-branch https://github.com/msrv-1sell/1sell.git &&
cd 1sell
```

### Run the installer

Run these commands from the extracted archive or the Git checkout.

```sh
./install.sh verify-sources &&
./install.sh check-config &&
./install.sh
```

Open `https://localhost:8443` for the storefront or `https://localhost:9443` for the seller dashboard. [First installation](docs/install.md) explains how to trust the local certificate, sign in as the first owner, publish a product and place a test order. See [Back up, restore and update](docs/operations.md) for maintenance commands.

## Find extensions

Open **Мастер запуска** (Setup guide) in the owner dashboard. Try **Центр расширений** (Extension center) or **Оформление витрины** (Storefront appearance). Both sections have an English interface. The [first-order walkthrough](docs/install.md#check-the-shop-before-the-first-order) works without a community membership, a purchase or a GitSell account.

Studio Pro is a separate, optional package. The installer includes an opt-in workflow for operators who already have the approved package and registration records. See the [Studio Pro package guide](docs/studio-pro-package.md).

For optional extensions, use the 1sell platform filter in the [international GitSell.tech catalogue](https://gitsell.tech/catalog/?platform=1sell) or the [Russian GitSell.ru catalogue](https://gitsell.ru/?platform=1sell). The [1sell registry](https://github.com/msrv-1sell/1sell-registry) describes compatibility and capabilities. Check the extension's supported 1sell version, countries, permissions and installation instructions. Availability, price and download rights come from the listing in your region. The [paid connector guide](docs/install.md#paid-connectors) explains how to check prices and access for Ozon, Wildberries and Yandex Market. Keep real providers disabled in this preview.

## Source code

This repository assembles the release. [`versions.json`](versions.json) pins compatible revisions and archive SHA-256 checksums for [1sell Core](https://github.com/msrv-1sell/1sell-core), [1sell Admin](https://github.com/msrv-1sell/1sell-admin) and [1sell Storefront](https://github.com/msrv-1sell/1sell-storefront).

The project is licensed under the [MIT License](LICENSE).
