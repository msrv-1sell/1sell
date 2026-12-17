# 1sell 0.1.45-rc.1

Test candidate for self-hosted installations. API 0.1.45 documents storefront template availability per shop. Existing 0.1.44 installations and the earlier candidate archives continue to use their existing contract.

The installer adds offline management for a signed Studio Pro declaration and a shared local UUID for binding connectors and templates. Orders, the catalog and standard layouts work without an entitlement. The candidate introduces no commercial service or sale. See the [English operations guide](storefront-templates.md) or the [Russian operations guide](storefront-templates.ru.md).

CI checks the installation with a guest order, then publishes and revokes a short-lived synthetic entitlement. It restores a store backup taken before revocation and verifies the unchanged revoked operator ledger and the preserved order. The upgrade workflow starts at the tagged 0.1.44-rc.2 commit and checks the existing order across upgrade and rollback.

## Русский

Тестовый кандидат для автономной установки. API 0.1.45 описывает доступность шаблона для конкретного магазина. Установки и архивы предыдущего кандидата продолжают использовать контракт 0.1.44.

Установщик добавляет автономные операции для подписанной декларации Studio Pro и общий локальный UUID для привязки коннекторов и шаблонов. Каталог, заказы и стандартная компоновка работают без права на шаблон. Продажи не открываются. [Инструкция оператора](storefront-templates.ru.md).

CI проверяет установку с гостевым заказом, публикацию с временным тестовым правом и отзыв. При восстановлении копии до отзыва проверяются сохранность заказа и действующий журнал с отзывом. Проверка обновления стартует с тега 0.1.44-rc.2 и сохраняет исходный заказ при обновлении и откате.
