# SYNTHETIC FIXTURE - Фаза А0. Не реальные данные! Все ID и названия вымышлены.

## 1. Журнал (синтетика)

| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |
|----|------|------|------|----------|-------------|--------|--------|-------|---------|----------|-----|---------|
| SYN-001 | 2027-01-10 | + | CONF | - | - | - | | | 100000.00 | | | стартовый остаток |
| SYN-002 | 2027-01-10 | - | REG | synfood | Еда | 1500.00 | | | 98500.00 | | | |
| SYN-003 | 2027-01-12 | - | STOCK | synhouse | Хозяйство | 6200.00 | 31d | 2027-01-12 | 92300.00 | | | |
| SYN-004 | 2027-01-15 | - | REG | syncare | Уход | 900.00 | | | 91400.00 | | | |
| SYN-005 | 2027-01-20 | - | RARE | synhealth | Здоровье | 3000.00 | 3m | | 88400.00 | | | |
| SYN-006 | 2027-01-25 | - | STOCK | synfood | Еда | 4000.00 | 10d | 2027-01-25 | 84400.00 | | | [provisional-period] |

## 3. Календарь (синтетика)

| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |
|------|-------|--------|------|-----------|------|------------|---------|
| 2027-02-01 | Доход SYN | 50000.00 | INCOME | CONFIRMED | income_timing=EARLY_CONFIRMED | - | |
| 2027-02-03 | Кредит SYN | -12000.00 | DEBT | PLANNED | | - | |
| 2027-02-05 | ЖКХ SYN | -3500.00 | ESSENT | PLANNED | pay_after_income=true | - | |

## 4. Модель (синтетика)

### 4.1 Параметры

| Parameter | Value |
|-----------|-------|
| Currency | RUB |
| balance_scope | ALL |
| DebtFreshness | FRESH |
| PIL_CRITICAL | 10000 |
| PIL_SAFE | 15000 |
| SURVIVAL_FLOOR | 400 |
| ARITHMETIC_RESIDUAL_TOLERANCE | 1.00 |
| L_norm | 30000 |
| L_norm_food | 15000 |
| L_norm_household | 6000 |
| L_norm_health | 5000 |
| L_norm_care | 4000 |
| FoodAliases | synfood |
| HouseholdAliases | synhouse |
| HealthAliases | synhealth |
| CareAliases | syncare |
| RAREServiceCategories | syndoctor |
| LnormCompletedFullMonths | |