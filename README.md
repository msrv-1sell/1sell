English · [Русский](README.ru.md)

# 1sell

Run your own online store on Linux. 1sell includes a storefront for buyers, a dashboard for the store owner, and the Core API, PostgreSQL, Redis and background processes they use. The base store works without a GitSell account or a purchase.

**Testing preview.** Use 1sell v0.1.45-rc.2 only with synthetic data on an isolated Linux host. External integrations, provider sign-in, email, external payments and AI services are disabled. Read the [preview notes](docs/preview-0.1.45-rc.2.md) before upgrading from rc.1.

Use the commands below once `v0.1.45-rc.2` appears in [Releases](https://github.com/msrv-1sell/1sell/releases). Until then, [v0.1.45-rc.1](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.45-rc.1) is available with its own instructions.

## Install locally

On Linux, install Bash, Python 3.11 or newer, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) and the [Docker Compose plugin](https://docs.docker.com/compose/install/linux/) 2.24 or newer. Source verification works without Docker. Building the applications requires access to GitHub, Docker Hub, npm, PyPI and system package repositories.

Read the [domain and HTTPS setup](docs/install.md#set-up-your-domain-and-https) before installing on a public interface.

### From the installer archive

Download **1sell-installer-0.1.45-rc.2.tar.gz** and **SHA256SUMS** from the same release into an empty directory. These checksums cover the installer asset. Run the following commands there and stop if verification fails.

```sh
sha256sum --check SHA256SUMS &&
tar -xzf 1sell-installer-0.1.45-rc.2.tar.gz &&
cd 1sell-0.1.45-rc.2
```

If you have already extracted the verified installer, open that directory. Check the `release` field in [`versions.json`](versions.json) before continuing.

### From Git

```sh
git clone --branch v0.1.45-rc.2 --single-branch https://github.com/msrv-1sell/1sell.git &&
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

Use the 1sell platform filter in the [international GitSell.tech catalogue](https://gitsell.tech/catalog/?platform=1sell) or the [Russian GitSell.ru catalogue](https://gitsell.ru/?platform=1sell). The [1sell registry](https://github.com/msrv-1sell/1sell-registry) describes compatibility and capabilities. Check the extension's supported 1sell version, countries, permissions and installation instructions. Availability, price and download rights come from the listing in your region. Install a compatible version using the publisher's instructions once the required services are configured.

## Source code

This repository assembles the release. [`versions.json`](versions.json) pins compatible revisions and archive SHA-256 checksums for [1sell Core](https://github.com/msrv-1sell/1sell-core), [1sell Admin](https://github.com/msrv-1sell/1sell-admin) and [1sell Storefront](https://github.com/msrv-1sell/1sell-storefront).

The project is licensed under the [MIT License](LICENSE).
