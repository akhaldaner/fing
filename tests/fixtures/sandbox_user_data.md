=== BEGIN USER DATA ===

## 1. JOURNAL

| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|
| ---|---|---|---|---|---|---|---|---|---|---|---|---|
| A-20261101-01|2026-11-01|+|INCOME|synincome|-|60000.00| | |60000.00| | |зарплата|
| A-20261105-01|2026-11-05|-|REG|synfood|Еда|3000.00| | |57000.00| | |продукты|
| A-20261110-01|2026-11-10|-|STOCK|synhouse|Хозяйство|3100.00|31d|2026-11-10|53900.00| | |закупка впрок|
| A-20261115-01|2026-11-15|-|RARE|synhealth|Здоровье|2790.00|3m|2026-11|51110.00| | |расходник|
| A-20261116-01|2026-11-16|-|DEBT|Кредиты|-|7000.00| | |44110.00| | |регулярный платеж|
| A-20261120-01|2026-11-20|-|ESSENT|synzhkh|-|5000.00| | |39110.00| | |жкх|
| A-20261125-01|2026-11-25|-|RARE|syndoctor|Здоровье|2000.00|1m|2026-11|37110.00| | |прием врача|
| A-20261128-01|2026-11-28|-|ONEOFF|synrepair|-|2110.00| | |35000.00| | |разовая трата|
| A-20261130-CONF|2026-11-30|+|INFO|balance_confirmation|-|0.00| | |35000.00| | |NO_TRANSACTIONS_FROM=2026-11-29 TO=2026-11-30; BALANCE_UNCHANGED=2026-11-30|
| A-20261201-01|2026-12-01|+|INCOME|synincome|-|60000.00| | |95000.00| | |зарплата|
| A-20261202-01|2026-12-02|-|REG|synfood|Еда|1000.00| | |94000.00| | |продукты|
| A-20261202-02|2026-12-02|-|REG|synhouse|Хозяйство|900.00| | |93100.00| | |ошибочная сумма|
| A-20261202-03|2026-12-02|+|REG|synhouse|Хозяйство|900.00| | | | |A-20261202-02|отмена ошибочной записи|
| A-20261202-04|2026-12-02|-|REG|synhouse|Хозяйство|600.00| | | | |A-20261202-02|корректная запись|
| A-20261203-01|2026-12-03|-|REG|synfood|Еда|1000.00| | |92400.00| | |продукты|
| A-20261203-02|2026-12-03|-|REG|syncare|Уход|500.00| | |91900.00| | |уход|
| A-20261203-03|2026-12-03|+|INFO|кэшбэк|-|0.00| | |91900.00|500.00| |снимок бонусного счета|
| A-20261203-04|2026-12-03| |RECLASS|synfood→Хозяйство|Хозяйство|0.00| | | | |A-20261203-01|переклассификация|
| A-20261203-05|2026-12-03|-|STOCK|synfood|Еда|2100.00| |2026-12-03|89800.00| | |закупка [provisional-period]|

## 2. CREDITS

| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|
| ---|---|---|---|---|---|---|---|---|
| 1 приоритет в очереди на досрочное погашение|80000.00|5000.00|24%|2026-12-16|2028-12-16|TERM_REDUCTION|ACTIVE|дорогой|
| 2 приоритет в очереди на досрочное погашение|30000.00|2000.00|19%|2026-12-16|2027-12-16|TERM_REDUCTION|ACTIVE|дешевле|
| 3 закрытый|0.00|0.00|0%|2026-12-16|2026-12-16|TERM_REDUCTION|CLOSED|погашен|

## 3. CALENDAR

| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|
| ---|---|---|---|---|---|---|---|
| 2026-11-20|synzhkh|-5000.00|ESSENT|CONSUMED| |A-20261120-01|исполнено|
| 2026-12-10|synzhkh|-5000.00|ESSENT|CONFIRMED| | |жкх декабрь|
| 2026-12-14|synincome|60000.00|INCOME|CONFIRMED| | |зарплата|
| 2026-12-16|Кредиты|-7000.00|DEBT|PLANNED|pay_after_income=true| |сводный платеж|
| 2026-12-20|synrepair|-3000.00|ONEOFF|PLANNED| | |разовая|
| 2026-12-25|synbonus|10000.00|INCOME|TENTATIVE| | |ориентировочно премия|
| 2026-12-28|syntravel|-8000.00|ONEOFF|CANCELLED| | |отменено|
| 2027-01-14|synincome|60000.00|INCOME|PLANNED| | |зарплата январь|
| 2027-01-16|Кредиты|-7000.00|DEBT|PLANNED| | |платеж январь|
| 2027-01-28|synzhkh|-5000.00|ESSENT|PLANNED| | |жкх январь|

## 4. MODEL

### 4.1. Параметры

| Parameter|Value|
| ---|---|
| Currency|RUB|
| balance_scope|ALL|
| DataAsOfDate|2026-12-03|
| DebtFreshness|FRESH|
| DebtAsOfDate|2026-12-01|
| DebtAggregateNextPaymentDate|2026-12-16|
| DebtAggregateMonthlyPayment|7000.00|
| PIL_CRITICAL|10000|
| PIL_SAFE|15000|
| SURVIVAL_FLOOR|400|
| ARITHMETIC_RESIDUAL_TOLERANCE|1.00|
| MIN_MEANINGFUL_PREPAY|5000|
| prepay_day|16|
| L_norm|6200|
| L_norm_food|3100|
| L_norm_household|1550|
| L_norm_health|930|
| L_norm_care|620|
| LnormCompletedFullMonths|2026-10|
| FoodAliases|synfood|
| HouseholdAliases|synhouse|
| HealthAliases|synhealth|
| CareAliases|syncare|
| RAREServiceCategories|syndoctor|

### 4.2. Слой D - открытые проблемы

| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|
| ---|---|---|---|---|---|---|---|---|

### 4.3. Решения модели

| ID|Area|Decision|Effect|
| ---|---|---|---|

### 4.4. DebtRollForward

| Field|Value|
| ---|---|
| DebtPreviousBalance|117000.00|
| DebtPreviousBalanceBasis|BEFORE_PAYMENT|
| DebtPreviousBalanceDate|2026-11-16|
| DebtLastPaymentAmount|7000.00|
| DebtLastPaymentDate|2026-11-16|
| DebtEstimatedInterest|0.00|
| DebtFeesCapitalized|0.00|
| DebtNewDraws|0.00|
| DebtBankTotalBalance|110000.00|
| DebtBankTotalBalanceDate|2026-12-01|
| DebtRollForwardResult|FRESH|

### 4.5. Per-loan payoff confirmations

| LoanNo|PayoffAmount|EffectiveDate|ConfirmedAt|Source|Status|
| ---|---|---|---|---|---|
| 1 приоритет в очереди на досрочное погашение|80000.00|2026-12-01|2026-12-01|сверка с банком|CONFIRMED|
| 2 приоритет в очереди на досрочное погашение|30000.00|2026-12-01|2026-12-01|сверка с банком|CONFIRMED|

=== END USER DATA ===