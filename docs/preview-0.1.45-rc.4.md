# 1sell 0.1.45-rc.4

Use this self-hosted preview only for isolated tests with synthetic data. The [pinned components](../versions.json) use Core API 0.1.45. This build migrates PostgreSQL to `0086_on_prem_manual_payments`. Use the installer supplied with this build. Keep previous installers with their corresponding backups.

## Try manual payment

- On a [fresh installation](install.md#check-manual-payment), new storefront orders in the default shop reserve stock for 24 hours with payment on receipt. The seller can enable bank transfer with fictitious instructions. Its initial reservation is 72 hours and packing requires manual confirmation by default. The seller controls both time limits and the confirmation rule for new orders.
- Confirming receipt of the full amount stops automatic expiry. Packing deducts stock once. Changing the shop settings preserves the terms recorded with each accepted order. A manual confirmation records a seller action only. There is no banking connection, automatic refund or partial settlement.
- A [normal update](operations.md#enable-reservations-in-an-existing-shop) from rc.3 or rc.2 preserves legacy checkout **without reservations**. Reconcile outstanding orders and stock first. Use `./install.sh update --enable-checkout --confirm` to opt in. Older orders keep their original behavior. From rc.1 upgrade through [rc.3](preview-0.1.45-rc.3.md).
- Before changing settings or testing checkout, review [rollback limits](operations.md#roll-back). Even a settings change alone can prevent returning to the earlier checkout or replacing the installation from a backup. Rehearse recovery in a separate empty project.

## Limits

Only use the storefront flow for these tests. A direct `POST /orders` or a legacy client bypasses this reservation flow. Legacy checkout can oversell. See the [previous release notes](preview-0.1.45-rc.3.md) for retry risks. If a response is lost, retry in the **same open form** with the same order ID, request key, session and payload. Check the original order with the seller before starting again. A new form can create another order.

Do not use real accounts, bank details, payments or buyer data. Publishing seller details and terms via the owner API requires SaaS mode. External providers, sign-in services, email and AI remain disabled. No GitSell account is needed.

## Русский

Предварительная версия для изолированных испытаний на синтетических данных. [Компоненты](../versions.json) используют Core API 0.1.45. Установщик переводит PostgreSQL на схему `0086_on_prem_manual_payments`. Используйте установщик из этого выпуска. Сохраните прежние установщики вместе с соответствующими резервными копиями.

### Проверка ручной оплаты

- На [новой установке](install.ru.md#проверьте-ручную-оплату) новые заказы с витрины основного магазина резервируют товар на 24 часа при оплате при получении. Продавец может включить перевод по реквизитам с вымышленной инструкцией. Исходный срок резерва для перевода составляет 72 часа. По умолчанию до упаковки требуется ручное подтверждение. Продавец может изменить оба срока и правило подтверждения для новых заказов.
- Подтверждение полной суммы снимает срок автоотмены. Товар списывается один раз при упаковке. При изменении настроек сохраняются условия каждого принятого заказа. Ручная отметка фиксирует только действие продавца. Банковского обмена, автоматических возвратов и частичных расчётов нет.
- При [обычном обновлении](operations.ru.md#включите-резервирование-в-существующем-магазине) с rc.3 или rc.2 сохраняется прежнее оформление **без резервирования**. Сначала сверьте незавершённые заказы и остатки. Для перехода выполните `./install.sh update --enable-checkout --confirm`. Прежние заказы сохраняют исходное поведение. С rc.1 обновляйтесь через [rc.3](preview-0.1.45-rc.3.md).
- До изменения настроек или оформления заказа изучите [ограничения отката](operations.ru.md#вернитесь-к-предыдущему-выпуску). Даже одно изменение настроек может заблокировать возврат к прежнему оформлению или замену действующей установки копией. Проверяйте восстановление в отдельном пустом проекте.

### Ограничения

Проверяйте оформление через витрину. Прямой вызов `POST /orders` и прежние клиенты обходят новое резервирование. В прежнем режиме можно продать больше, чем есть в наличии. Риски повторной отправки описаны в [примечаниях к rc.3](preview-0.1.45-rc.3.md). При потере ответа повторяйте отправку только **в той же открытой форме** с прежними номером, ключом, сессией и данными заказа. Прежде чем начать заново, сверьте заказ с продавцом. В новой форме возможен второй заказ.

Не используйте настоящие учётные записи, реквизиты, платежи или сведения покупателей. Публикация реквизитов и условий продавца через API владельца требует режима SaaS. Внешние поставщики, сторонний вход, почта и ИИ выключены. Аккаунт GitSell не нужен.
