[English](README.md) · Русский

# 1sell

Разверните свой интернет-магазин на Linux. В 1sell входят витрина для покупателей, кабинет владельца, API Core, PostgreSQL, Redis и фоновые процессы. Базовый магазин работает без аккаунта GitSell и без покупки.

**Предварительная версия.** [1sell v0.1.44-rc.2](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.44-rc.2) предназначена для локальной проверки на синтетических данных. В этой установке внешние интеграции, авторизация у поставщиков, почта, внешние платежи и ИИ выключены. Архив установщика и файл `SHA256SUMS` доступны на странице выпуска.

## Установите локально

Установите на Linux Bash, Python 3.11 или новее, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) и [плагин Docker Compose](https://docs.docker.com/compose/install/linux/) версии 2.24 или новее. Проверка исходников работает без Docker. Для сборки приложений нужен доступ к GitHub, Docker Hub, npm, PyPI и репозиториям системных пакетов.

Для внешней установки прочитайте [Настройка домена и HTTPS](docs/install.ru.md#настройте-свой-домен-и-https) до первого запуска. Для локальной проверки выполните команды ниже.

```sh
git clone --branch v0.1.44-rc.2 --single-branch https://github.com/msrv-1sell/1sell.git
cd 1sell
./install.sh verify-sources
./install.sh
```

Витрина доступна на `https://localhost:8443`, кабинет продавца — на `https://localhost:9443`. Инструкция [Первый запуск](docs/install.ru.md) объясняет, как доверять локальному сертификату, войти первым владельцем, опубликовать товар и оформить тестовый заказ. Команды обслуживания описаны в [Резервное копирование, восстановление и обновление](docs/operations.ru.md).

## Найдите расширения

Выберите фильтр по платформе 1sell в [российском каталоге GitSell.ru](https://gitsell.ru/?platform=1sell) или в [международном каталоге GitSell.tech](https://gitsell.tech/catalog/?platform=1sell). [Реестр 1sell](https://github.com/msrv-1sell/1sell-registry) описывает совместимость и возможности. Сверьте версию 1sell, страны, права и инструкцию по установке расширения. Доступность, цену и право на скачивание проверяйте в карточке своего региона. Установите совместимую версию по инструкции поставщика после настройки необходимых служб.

## Исходный код

Этот репозиторий собирает выпуск. В [`versions.json`](versions.json) закреплены совместимые ревизии и SHA-256 архивов [1sell Core](https://github.com/msrv-1sell/1sell-core), [1sell Admin](https://github.com/msrv-1sell/1sell-admin) и [1sell Storefront](https://github.com/msrv-1sell/1sell-storefront).

Проект распространяется по [лицензии MIT](LICENSE).
