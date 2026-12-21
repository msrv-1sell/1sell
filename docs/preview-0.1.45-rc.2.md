# 1sell 0.1.45-rc.2

This self-hosted preview is for local tests with synthetic data. The [component pins](../versions.json) share the same Core API 0.1.45 contract as [rc.1](preview-0.1.45-rc.1.md).

In strict hosted deployments the updated components can look up an earlier checkout after a lost response and show the status of a signed hosting offer. The self-hosted installer keeps hosted billing, external payments, email and AI services disabled. A guest order in this installation does not require a GitSell account.

## Upgrade from rc.1

1. Keep both builds and images. Verify a separate backup and test the upgrade on an isolated copy using the [operations guide](operations.md).
2. Run `./install.sh update`. Check the original order, product image and owner login. A revoked storefront template must remain unavailable.
3. Core upgrades the copied database from schema 0084 to 0085. The new tables record hosting agreement verification and bank reconciliation. They do not start a subscription. Returning to 0084 with `./install.sh rollback --confirm` requires both tables to be empty across all shops. Existing entries also block replacing the active database from a backup. Preserve the installation and recover in a separate empty project if either check fails.

## Русский

Эта версия предназначена для локальных испытаний на синтетических данных. У [трёх компонентов](../versions.json) тот же контракт Core API 0.1.45, что и у [rc.1](preview-0.1.45-rc.1.md).

В строгом режиме SaaS компоненты поддерживают поиск ранее оформленного заказа при потере ответа и показывают статус проверки подписанной оферты хостинга. В автономной установке расчёты за хостинг, внешние платежи, почта и ИИ выключены. Для гостевого заказа здесь не нужен аккаунт GitSell.

## Обновление с rc.1

1. Сохраните обе сборки и образы. Проверьте независимую резервную копию и повторите обновление в изоляции по [инструкции](operations.ru.md).
2. Выполните `./install.sh update`. Проверьте прежний заказ, изображение товара и вход владельца. Отозванное право на шаблон витрины должно остаться недействительным.
3. Core обновляет схему копии базы с 0084 до 0085. Две новые таблицы хранят результаты проверки договора хостинга и сверки банковских операций. Эти записи сами по себе не запускают подписку. Команда `./install.sh rollback --confirm` допускает возврат на 0084, только если обе таблицы пусты во всех магазинах. При наличии записей блокируется также замена действующей базы резервной копией. Если проверка не пройдена, сохраните исходную установку и восстанавливайте данные в отдельном пустом проекте.
