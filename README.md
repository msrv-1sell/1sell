English · [Русский](README.ru.md)

# 1sell

Run your own online store on Linux. 1sell includes a storefront for buyers, a dashboard for the store owner, and the Core API, PostgreSQL, Redis and background processes they use. The base store works without a GitSell account or a purchase.

**Testing preview.** [1sell v0.1.45-rc.1](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.45-rc.1) is for local testing with synthetic data. See the [preview notes](docs/preview-0.1.45-rc.1.md). This installation keeps external integrations, provider sign-in, email, external payments and AI services disabled.

Choose a published build from [Releases](https://github.com/msrv-1sell/1sell/releases). The [0.1.45-rc.2 candidate notes](docs/preview-0.1.45-rc.2.md) cover the database change and rollback checks.

## Install locally

On Linux, install Bash, Python 3.11 or newer, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) and the [Docker Compose plugin](https://docs.docker.com/compose/install/linux/) 2.24 or newer. Source verification works without Docker. Building the applications requires access to GitHub, Docker Hub, npm, PyPI and system package repositories.

Read the [domain and HTTPS setup](docs/install.md#set-up-your-domain-and-https) before installing on a public interface.

### From the installer archive

Download the installer archive and its `SHA256SUMS` from the release linked above. Run `sha256sum --check SHA256SUMS` in the download directory and confirm the installer archive reports `OK` before extracting it. Open the extracted directory. If you already extracted a verified installer archive, use that directory. The `release` field in its [`versions.json`](versions.json) identifies the copy.

### From Git

```sh
git clone --branch v0.1.45-rc.1 --single-branch https://github.com/msrv-1sell/1sell.git
cd 1sell
```

### Run the installer

Run these commands from the extracted archive or the Git checkout.

```sh
./install.sh verify-sources
./install.sh
```

Open `https://localhost:8443` for the storefront or `https://localhost:9443` for the seller dashboard. [First installation](docs/install.md) explains how to trust the local certificate, sign in as the first owner, publish a product and place a test order. See [Back up, restore and update](docs/operations.md) for maintenance commands.

## Find extensions

Use the 1sell platform filter in the [international GitSell.tech catalogue](https://gitsell.tech/catalog/?platform=1sell) or the [Russian GitSell.ru catalogue](https://gitsell.ru/?platform=1sell). The [1sell registry](https://github.com/msrv-1sell/1sell-registry) describes compatibility and capabilities. Check the extension's supported 1sell version, countries, permissions and installation instructions. Availability, price and download rights come from the listing in your region. Install a compatible version using the publisher's instructions once the required services are configured.

## Source code

This repository assembles the release. [`versions.json`](versions.json) pins compatible revisions and archive SHA-256 checksums for [1sell Core](https://github.com/msrv-1sell/1sell-core), [1sell Admin](https://github.com/msrv-1sell/1sell-admin) and [1sell Storefront](https://github.com/msrv-1sell/1sell-storefront).

The project is licensed under the [MIT License](LICENSE).
