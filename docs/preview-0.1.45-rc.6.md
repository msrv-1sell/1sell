# 1sell 0.1.45-rc.6

Use this self-hosted preview only for isolated tests with synthetic data. Among the [pinned components](../versions.json), only the seller dashboard changes from [rc.5](preview-0.1.45-rc.5.md). Core API 0.1.45, schema 0086 and the buyer storefront are unchanged.

## Marketplace connectors

In **Integrations** and the **Extension center**, Ozon, Wildberries and Yandex Market are marked **Paid connector**. Each link opens that connector’s GitSell.ru listing. Check current availability, prices, terms and download rights there. The dashboard cannot confirm a purchase or enable access by itself.

These optional packages are for self-hosted installations. Core checks shop access. Each external worker needs valid permission to run and current revocation information. Buying a package does not activate a SaaS integration. Review [the separate installation requirements](install.md#paid-connectors). The base store and this test require no purchase or GitSell account.

## Checkout and maintenance

- [Fresh installations](install.md#check-manual-payment) reserve stock for 24 hours with payment on receipt. Bank transfer is off until configured. It starts with a 72-hour reservation and confirmation before packing. Sellers can change these rules. Packing deducts stock once.
- From rc.5 or rc.4, use `./install.sh update`. The checkout mode, settings, orders, reservations and confirmations are preserved. From rc.3 or rc.2, a normal update keeps legacy checkout without reservations. Use the [explicit transition](operations.md#enable-reservations-in-an-existing-shop) after reconciling orders and stock. Upgrade rc.1 through rc.3 first.
- If rc.5 was the previous version, use the rc.6 installer and `./install.sh rollback --confirm` to return to the previous applications on a copy of the current data. The older dashboard may show an outdated sales status. With reservations enabled, [direct orders](operations.md#order-entry-points) still require trusted write access or a verifiable replay. Keep Core private.
- A [return to rc.4](operations.md#roll-back) can remove the direct order filter. Stop direct clients and isolate Core first. The installer requires a separate acknowledgement in that case and rejects incompatible changes. For emergency recovery, use an empty, isolated project and the matching installer.

Keep external integrations, payments, provider sign-in, email and AI disabled. Manual confirmation records the seller’s action. It cannot verify a bank transfer or perform a refund. Retry a lost response only within the original open form. Check the original order before starting another.

## Русский

Предварительная версия для изолированных испытаний на синтетических данных. Из [компонентов](../versions.json) после [rc.5](preview-0.1.45-rc.5.md) обновился только кабинет продавца. Сохранены Core API 0.1.45, схема 0086 и прежняя витрина покупателя.

### Коннекторы маркетплейсов

В «Интеграциях» и «Центре расширений» у Ozon, Wildberries и Яндекс Маркета появилась пометка **Платный коннектор**. Каждая ссылка открывает карточку выбранного коннектора на GitSell.ru. Там проверяйте доступность, цены, условия и право на скачивание. Карточка в кабинете не подтверждает покупку и не даёт прав доступа.

Эти пакеты предназначены для самостоятельной установки. Права магазина проверяет Core. Для каждого внешнего обработчика нужны действующее право запуска и актуальный список отзывов лицензий. Покупка пакета не подключает интеграцию в SaaS. Ознакомьтесь с [требованиями к установке](install.ru.md#платные-коннекторы). Для базового магазина и этой проверки покупка и аккаунт GitSell не нужны.

### Оформление заказа и обслуживание

- На [новой установке](install.ru.md#проверьте-ручную-оплату) оплата при получении резервирует товар на 24 часа. До настройки перевод по реквизитам выключен. Для него исходный срок составляет 72 часа, требуется подтверждение перед упаковкой. Продавец может изменить эти правила. Упаковка списывает товар один раз.
- С rc.5 или rc.4 выполните `./install.sh update`. Сохраняются выбранный режим оформления, настройки, заказы, резервы и подтверждения оплаты. С rc.3 или rc.2 обычное обновление сохраняет прежнее оформление без резерва. После сверки заказов и остатков используйте [явный переход](operations.ru.md#включите-резервирование-в-существующем-магазине). С rc.1 сначала обновитесь до rc.3.
- Если предыдущая версия была rc.5, выполните `./install.sh rollback --confirm` установщиком rc.6. Предыдущие приложения запустятся на копии текущих данных. Прежний кабинет может показывать устаревшие сведения о продажах. При включённом резервировании для [прямой записи заказа](operations.ru.md#маршруты-оформления-заказа) по-прежнему требуется доверенное право записи или проверяемый повтор. Оставьте Core в закрытой сети.
- [Возврат к rc.4](operations.ru.md#вернитесь-к-предыдущему-выпуску) может снять фильтр прямой записи. До этого остановите прямых клиентов и изолируйте Core. Для снятия фильтра требуется отдельное подтверждение. Установщик отклоняет несовместимые изменения. Для аварийного восстановления используйте пустой изолированный проект и установщик соответствующей версии.

Сохраняйте внешние интеграции, платежи, сторонний вход, почту и ИИ выключенными. Ручная отметка фиксирует действие продавца. Она не проверяет банковский перевод и не выполняет возврат. При потере ответа повторяйте отправку только в той же открытой форме. Перед новым оформлением сверьте исходный заказ.
