[English](README.md) · Русский

# 1sell

Разверните свой интернет-магазин на Linux. В 1sell входят витрина для покупателей, кабинет владельца, API Core, PostgreSQL, Redis и фоновые процессы. Базовый магазин работает без аккаунта GitSell и без покупки.

**Предварительная версия.** Используйте [1sell v0.1.45-rc.2](https://github.com/msrv-1sell/1sell/releases/tag/v0.1.45-rc.2) только на изолированном компьютере с Linux и синтетическими данными. Внешние интеграции, авторизация у поставщиков, почта, внешние платежи и ИИ выключены. Перед обновлением с rc.1 прочитайте [примечания к выпуску](docs/preview-0.1.45-rc.2.md).

## Установите локально

Установите на Linux Bash, Python 3.11 или новее, OpenSSL, Git, [Docker Engine](https://docs.docker.com/engine/install/) и [плагин Docker Compose](https://docs.docker.com/compose/install/linux/) версии 2.24 или новее. Проверка исходников работает без Docker. Для сборки приложений нужен доступ к GitHub, Docker Hub, npm, PyPI и репозиториям системных пакетов.

Перед установкой на публичном интерфейсе прочитайте [инструкцию по домену и HTTPS](docs/install.ru.md#настройте-свой-домен-и-https).

### Из архива установщика

Скачайте [1sell-installer-0.1.45-rc.2.tar.gz](https://github.com/msrv-1sell/1sell/releases/download/v0.1.45-rc.2/1sell-installer-0.1.45-rc.2.tar.gz) и [SHA256SUMS](https://github.com/msrv-1sell/1sell/releases/download/v0.1.45-rc.2/SHA256SUMS) в пустой каталог. Контрольная сумма относится к архиву установщика. Выполните в этом каталоге следующие команды. При несовпадении суммы остановитесь.

```sh
sha256sum --check SHA256SUMS &&
tar -xzf 1sell-installer-0.1.45-rc.2.tar.gz &&
cd 1sell-0.1.45-rc.2
```

Если вы уже распаковали проверенный архив установщика, откройте его каталог. Перед запуском сверьте поле `release` в [`versions.json`](versions.json).

### Из Git

```sh
git clone --branch v0.1.45-rc.2 --single-branch https://github.com/msrv-1sell/1sell.git &&
cd 1sell
```

### Запуск установщика

Выполните эти команды из каталога распакованного архива или клонированного репозитория.

```sh
./install.sh verify-sources &&
./install.sh check-config &&
./install.sh
```

Витрина доступна на `https://localhost:8443`, кабинет продавца — на `https://localhost:9443`. Инструкция [Первый запуск](docs/install.ru.md) объясняет, как доверять локальному сертификату, войти первым владельцем, опубликовать товар и оформить тестовый заказ. Команды обслуживания описаны в [Резервное копирование, восстановление и обновление](docs/operations.ru.md).

## Найдите расширения

Начните с разделов **Интеграции** и **Оформление витрины** в кабинете. В обоих разделах можно выбрать русский или английский язык. Для [первого тестового заказа](docs/install.ru.md#проверьте-магазин-до-первого-заказа) не нужны участие в сообществе, покупка или регистрация в GitSell.

Если понадобятся расширения, выберите фильтр по платформе 1sell в [российском каталоге GitSell.ru](https://gitsell.ru/?platform=1sell) или в [международном каталоге GitSell.tech](https://gitsell.tech/catalog/?platform=1sell). [Реестр 1sell](https://github.com/msrv-1sell/1sell-registry) описывает совместимость и возможности. Сверьте версию 1sell, страны, права и инструкцию по установке расширения. Доступность, цену и право на скачивание проверяйте в карточке своего региона. В этой предварительной версии оставьте реальные сервисы выключенными.

## Исходный код

Этот репозиторий собирает выпуск. В [`versions.json`](versions.json) закреплены совместимые ревизии и SHA-256 архивов [1sell Core](https://github.com/msrv-1sell/1sell-core), [1sell Admin](https://github.com/msrv-1sell/1sell-admin) и [1sell Storefront](https://github.com/msrv-1sell/1sell-storefront).

Проект распространяется по [лицензии MIT](LICENSE).
