# 1sell 0.1.45-rc.3

Use this self-hosted preview only for isolated tests with synthetic data. The [components](../versions.json) use Core API 0.1.45 and database revision 0085, as in [rc.2](preview-0.1.45-rc.2.md).

## Try a shop

The seller dashboard opens on a shop overview. The owner can follow six setup steps, leave the guide, add a product and return to it. Browsing the guide does not publish terms, place an order or enable external services. The installer checks the first owner's email before creating permanent credentials and storage.

The extension center lists connectors and storefront designs. Switch between Russian and English, check compatibility and inspect the shop's settings separately. The existing integrations and appearance pages remain available. No GitSell account, community membership, purchase or provider key is needed for the [first order](install.md#check-the-shop-before-the-first-order). The main dashboard, setup guide and checkout use Russian labels.

## Limits of the self-hosted preview

- Orders do not reserve stock. In a test with one unit left, the shop accepted orders from two different buyers. Do not rely on the displayed stock to prevent overselling.
- Publishing the seller’s business details and terms through the owner API requires SaaS mode. The self-hosted setup guide cannot publish them.
- If the checkout response is lost, retry only in the same open form. In the tested form, retries reused both the original order ID and the request key. Reloading, closing the tab or opening a new form can create a second order. Check the original order in the seller dashboard before starting again. Do not assume the storefront links the order to a signed-in buyer’s account.
- **API clients.** With Core `3848652`, an `Idempotency-Key` alone is insufficient for a direct `POST /orders` retry. Without a stable `id`, a guest retry can create another order and a signed-in buyer can receive HTTP 500. Keep both identifiers and the entire request unchanged. Check the order with the seller before retrying.

External providers, payments, email and AI remain disabled. A preview or a compatible version does not prove that a provider is connected.

## Upgrade and return

Keep a verified independent backup, both builds and their images. Rehearse on an isolated copy using the [operations guide](operations.md). Run `./install.sh update`, then check owner sign-in, the original order, product media and any template revocation. Returning to rc.2 with `./install.sh rollback --confirm` uses a copy of the current data, including both hosting journals.

Returning to rc.1 requires a guarded schema change from 0085 to 0084. Any hosting agreement verification or bank reconciliation entry in any shop blocks that downgrade and also blocks in-place backup replacement. Keep the original instance and use a separate empty project for recovery. Never erase entries to proceed.

## Русский

Эта версия предназначена только для изолированных испытаний на синтетических данных. У [компонентов](../versions.json) тот же контракт Core API 0.1.45 и та же схема базы 0085, что и у [rc.2](preview-0.1.45-rc.2.md).

### Проверьте магазин

В кабинете открывается обзор магазина. Владелец может пройти шесть шагов мастера, выйти из него, добавить товар и вернуться к настройке. Просмотр шагов не публикует условия, не создаёт заказ и не включает внешние службы. Установщик проверяет адрес владельца до сохранения данных входа и создания томов.

Центр расширений объединяет коннекторы и оформление витрин. Выберите русский или английский язык, сверьте совместимость и отдельно проверьте настройки магазина. Сохранены прежние страницы интеграций и оформления. Для [первого заказа](install.ru.md#проверьте-магазин-до-первого-заказа) не нужны аккаунт GitSell, участие в сообществе, покупка или ключ провайдера.

### Ограничения самостоятельной установки

- Заказ не резервирует товар. В проверке при остатке в одну штуку магазин принял заказы от двух разных покупателей. Показанный остаток не защищает от продажи товара сверх запаса.
- Публикация реквизитов и условий продавца через API владельца требует режима SaaS. В самостоятельной установке мастер не публикует эти сведения.
- Если ответ при оформлении потерялся, повторите отправку только в той же открытой форме. В проверенной форме при повторе сохранились и номер заказа, и ключ запроса. После перезагрузки, закрытия вкладки или открытия новой формы может появиться второй заказ. Перед новым оформлением сверьте исходный заказ в кабинете продавца. Не рассчитывайте, что витрина привяжет заказ к учётной записи вошедшего покупателя.
- **Разработчикам.** В Core `3848652` для повтора прямого `POST /orders` недостаточно одного `Idempotency-Key`. Без постоянного `id` повтор гостя может создать второй заказ, а вошедший покупатель может получить HTTP 500. Сохраните оба идентификатора и все данные запроса. Перед повтором уточните у продавца, поступил ли заказ.

Внешние провайдеры, оплата, почта и ИИ выключены. Предпросмотр и совместимость версий не подтверждают подключение сервиса.

### Обновление и возврат

Сохраните проверенную независимую копию, обе сборки и их образы. Сначала повторите обновление в изоляции по [инструкции](operations.ru.md). Выполните `./install.sh update`, проверьте вход владельца, прежний заказ, медиа товара и сохранность отзывов прав на шаблоны. При возврате на rc.2 команда `./install.sh rollback --confirm` использует копию текущих данных вместе с обоими журналами хостинга.

Для возврата на rc.1 нужна смена схемы с 0085 на 0084. Запись проверки договора хостинга или сверки банковской операции в любом магазине блокирует и такое понижение версии, и замену действующей базы резервной копией. Сохраните исходную установку и восстановите данные в отдельном пустом проекте. Не удаляйте записи ради обхода проверки.
