# 1sell 0.1.45-rc.5

Use this self-hosted preview only for isolated tests with synthetic data. The [pinned components](../versions.json) keep Core API 0.1.45, schema 0086 and the same seller and buyer interfaces as [rc.4](preview-0.1.45-rc.4.md).

## Direct order creation

The regular storefront already reserved stock in rc.4 when that mode was enabled. The installer exposes the two HTTPS sites and keeps Core private. This release adds a check **inside Core**. With reserved checkout enabled, a new order submitted directly to `POST /api/v1/orders` requires a trusted integration with write access. A channel name alone does not grant access. A previously accepted request can be replayed only when Core can verify its origin. Reconcile older guest orders without a bound session in the seller dashboard.

Keep direct clients disconnected until their access has been reviewed. The installer does not configure import credentials. Never give the storefront server key to an importer. See [order entry points](operations.md#order-entry-points).

## Installation and maintenance

- [Fresh installations](install.md#check-manual-payment) reserve stock for 24 hours with payment on receipt. Bank transfer is off until configured. It starts with a 72-hour reservation and confirmation before packing. Sellers can change these rules. Packing deducts stock once.
- From rc.4, use `./install.sh update`. Existing settings, orders, reservations and manual confirmations are preserved. The selected checkout mode stays in effect. From rc.3 or rc.2, a normal update keeps legacy checkout without reservations. Use the [explicit transition](operations.md#enable-reservations-in-an-existing-shop) after reconciling orders and stock. Upgrade rc.1 through rc.3 first.
- [Rollback to rc.4](operations.md#roll-back) can remove the direct order filter. Stop direct clients and isolate Core first. The installer requires a separate acknowledgement in that case, uses a copy of the current data and rejects incompatible changes. Use an empty, isolated project and the matching installer for emergency recovery.

Keep external integrations, payments, provider sign-in, email and AI disabled. Manual confirmation only records the seller’s action. It cannot verify a bank transfer or perform a refund. Retry a lost response only within the original open form. Check the original order before starting another. A GitSell account is optional.

## Русский

Предварительная версия для изолированных испытаний на синтетических данных. У [компонентов](../versions.json) сохранены Core API 0.1.45, схема 0086 и интерфейсы продавца и покупателя из [rc.4](preview-0.1.45-rc.4.md).

### Прямая запись заказов

При включённом резервировании обычный покупатель уже в rc.4 оформлял заказ через витрину с резервом. Установщик публикует только два HTTPS-входа и оставляет Core в закрытой сети. Новая проверка работает **в самом Core**. При включённом резервировании новый заказ через прямой `POST /api/v1/orders` требует доверенной интеграции с правом записи. Одного названия канала недостаточно. Повтор принятого запроса доступен только при проверяемой связи с исходным отправителем. Старые гостевые заказы без привязанной сессии сверяйте в кабинете продавца.

До проверки прав остановите прямых клиентов. Установщик не настраивает ключи импортёров. Не передавайте им серверный ключ витрины. Подробнее в разделе [Маршруты оформления заказа](operations.ru.md#маршруты-оформления-заказа).

### Установка и обслуживание

- На [новой установке](install.ru.md#проверьте-ручную-оплату) оплата при получении резервирует товар на 24 часа. До настройки перевод по реквизитам выключен. Для него исходный срок составляет 72 часа, требуется подтверждение перед упаковкой. Продавец может изменить эти правила. Упаковка списывает товар один раз.
- С rc.4 выполните `./install.sh update`. Сохраняются выбранный режим оформления, настройки, заказы, резервы и подтверждения оплаты. С rc.3 или rc.2 обычное обновление сохраняет прежнее оформление без резерва. После сверки заказов и остатков используйте [явный переход](operations.ru.md#включите-резервирование-в-существующем-магазине). С rc.1 сначала обновитесь до rc.3.
- [Возврат к rc.4](operations.ru.md#вернитесь-к-предыдущему-выпуску) может снять фильтр прямой записи. До этого остановите прямых клиентов и изолируйте Core. Для снятия фильтра требуется отдельное подтверждение. Установщик выполняет откат на копии текущих данных и отклоняет несовместимые изменения. Для аварийного восстановления используйте пустой изолированный проект и установщик соответствующей версии.

Сохраняйте внешние интеграции, платежи, сторонний вход, почту и ИИ выключенными. Ручная отметка фиксирует действие продавца. Она не проверяет банковский перевод и не выполняет возврат. При потере ответа повторяйте отправку только в той же открытой форме. Перед новым оформлением сверьте исходный заказ. Аккаунт GitSell не нужен.
