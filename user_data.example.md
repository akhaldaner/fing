# FING user data - шаблон стартового файла

# КАК ЗАПУСТИТЬ СЕРВИС:
# 1. Создайте каталог data рядом с src (в свежей копии репозитория его нет):
#    mkdir data
# 2. Скопируйте этот файл в data/user_data.md
# 3. Подставьте свои данные:
#    - строку журнала: свою последнюю операцию с остатком по банку;
#    - ключи MODEL в ### 4.1 ниже.
# 4. Запустите: python3 src/fing.py справка
#
# ПРАВИЛА, КОТОРЫЕ НЕЛЬЗЯ НАРУШАТЬ:
# - шапки таблиц и имена ключей MODEL (L_norm, DebtAsOfDate и т.д.)
#   менять нельзя - их читает парсер; меняются только значения;
# - L_norm* - это дневные ориентиры трат по корзинам; после трех закрытых
#   месяцев их пересчитает команда закрытия, до этого подставьте свои;
# - discrepancy_* - пороги сверки кассы (§9.6 спецификации);
# - подблоки ### 4.2 - ### 4.5 не нужны: программа создаст их сама при
#   первой необходимости и объявит об этом в выводе;
# - свой файл держите в data/, в git он не коммитится (лицензия на личные
#   данные - только у вас).

=== BEGIN USER DATA ===

## 1. JOURNAL

| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|
| ---|---|---|---|---|---|---|---|---|---|---|---|
| A-20261209-01|2026-12-09|-|REG|food|Еда|100.00| | |1000.00| | | |

## 2. CREDITS

| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|
| ---|---|---|---|---|---|---|---|---|

## 3. CALENDAR

| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|
| ---|---|---|---|---|---|---|---|

## 4. MODEL

### 4.1. Параметры

| Parameter|Value|
| ---|---|
| Currency|RUB|
| DebtAsOfDate|2026-12-09|
| L_norm|300.00|
| L_norm_food|150.00|
| L_norm_household|80.00|
| L_norm_health|40.00|
| L_norm_care|30.00|
| discrepancy_rounding|1.00|
| discrepancy_soft_max|15.00|
| discrepancy_medium_max|50.00|
| discrepancy_soft_month|2026-12|
| discrepancy_soft_accumulated|0.00|

=== END USER DATA ===