"""В.0.1: контракт стыка convert_user -> ридеры csv/json.

Основание: D-067 (буфер доверия при открытых HIGH) п.4, D-064 (дельта
месяца в решениях модели) - страховка перед расширением конвертера.
Синтетика: parse_user_data -> write_outputs(tmp) -> строгие проверки
чтения. Живые data/ не трогаются.
"""

import csv
import json
import sys
import tempfile
import unittest
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import convert_user  # noqa: E402
import schema  # noqa: E402
import validate  # noqa: E402


USER_DATA = """\
# USER DATA (синтетика контрактного теста)

## 1. Журнал

| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| J1 | 2026-11-20 | - | ESSENT | Продукты | food | 500 |  |  | 5100 |  | - |  |
| J2 | 2026-11-21 | + | INCOME | Зарплата |  | 3000 |  |  | 8100 |  | - |  |
| J3 | 2026-11-22 | - | ONEOFF | Аптека | health | −350 |  |  | 7750 |  | - |  |

## 2. Кредиты

| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |
|---|---|---|---|---|---|---|---|---|
| K1 | 100000 | 5000 | 12.9 | 2026-12-05 | 2028-01-05 |  | ACTIVE |  |

## 3. Календарь

| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |
|---|---|---|---|---|---|---|---|
| 2026-12-01 | Кредит | 5000 | DEBT | PLANNED |  | - |  |
| 2026-12-05 | Зарплата | 30000 | INCOME | CONFIRMED |  | - |  |

## 4. MODEL

### 4.1 Параметры

| Parameter | Value |
|---|---|
| Currency | RUB |
| balance_scope | ALL |
| DebtFreshness | STALE |
| DataAsOfDate | 2026-11-22 |
| L_norm | 1500 |
| L_norm_food | 500 |
| L_norm_household | 200 |
| L_norm_health | 200 |
| L_norm_care | 100 |
| LnormCompletedFullMonths | 6 |
| RAREServiceCategories |  |
| FoodAliases |  |
| HouseholdAliases |  |
| HealthAliases |  |
| CareAliases |  |

### 4.2 Журнал проблем (открытый слой D)

| ID | Severity | Event | Action | Status |
|---|---|---|---|---|
"""

AMOUNT_COLUMNS = {
    schema.JOURNAL_FILE_NAME: ("amount",),
    schema.CALENDAR_FILE_NAME: ("amount",),
    schema.CREDITS_FILE_NAME: ("balance", "payment"),
}


class ContractTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.parsed = convert_user.parse_user_data(USER_DATA)
        self.model = convert_user.write_outputs(*self.parsed[:5], self.dir)

    def test_files_written_with_schema_names(self):
        for name in (
            schema.JOURNAL_FILE_NAME,
            schema.CALENDAR_FILE_NAME,
            schema.CREDITS_FILE_NAME,
            schema.MODEL_FILE_NAME,
        ):
            self.assertTrue((self.dir / name).is_file(), name)

    def test_headers_exactly_schema_columns(self):
        for name, columns in (
            (schema.JOURNAL_FILE_NAME, schema.JOURNAL_COLUMNS),
            (schema.CALENDAR_FILE_NAME, schema.CALENDAR_COLUMNS),
            (schema.CREDITS_FILE_NAME, schema.CREDITS_COLUMNS),
        ):
            with (self.dir / name).open(newline="", encoding="utf-8") as f:
                header = next(csv.reader(f))
            self.assertEqual(header, columns)

    def test_rows_roundtrip_with_cleaning(self):
        journal_rows, calendar_rows, credits_rows = self.parsed[:3]
        for name, columns, expected in (
            (schema.JOURNAL_FILE_NAME, schema.JOURNAL_COLUMNS, journal_rows),
            (schema.CALENDAR_FILE_NAME, schema.CALENDAR_COLUMNS, calendar_rows),
            (schema.CREDITS_FILE_NAME, schema.CREDITS_COLUMNS, credits_rows),
        ):
            got = validate.read_csv(self.dir / name, columns, name)
            for row in got:
                row.pop("__line", None)
            self.assertEqual(got, expected)

    def test_no_unicode_minus_and_amounts_decimal(self):
        for name in (
            schema.JOURNAL_FILE_NAME,
            schema.CALENDAR_FILE_NAME,
            schema.CREDITS_FILE_NAME,
        ):
            text = (self.dir / name).read_text(encoding="utf-8")
            self.assertNotIn(schema.UNICODE_MINUS, text)

            with (self.dir / name).open(newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    for field in AMOUNT_COLUMNS[name]:
                        raw = (row.get(field) or "").strip()
                        if raw:
                            try:
                                Decimal(raw)
                            except InvalidOperation:
                                self.fail(f"{name}: не Decimal в {field}: {raw!r}")

    def test_model_json_covers_required_keys(self):
        data = json.loads(
            (self.dir / schema.MODEL_FILE_NAME).read_text(encoding="utf-8")
        )
        missing = [key for key in validate.MODEL_REQUIRED_KEYS if key not in data]
        self.assertEqual(missing, [])

    def test_columns_single_source(self):
        self.assertIs(convert_user.JOURNAL_COLUMNS, schema.JOURNAL_COLUMNS)
        self.assertIs(convert_user.CALENDAR_COLUMNS, schema.CALENDAR_COLUMNS)
        self.assertIs(convert_user.CREDITS_COLUMNS, schema.CREDITS_COLUMNS)
        self.assertIs(validate.JOURNAL_COLUMNS, schema.JOURNAL_COLUMNS)
        self.assertIs(validate.CALENDAR_COLUMNS, schema.CALENDAR_COLUMNS)
        self.assertIs(validate.CREDITS_COLUMNS, schema.CREDITS_COLUMNS)


if __name__ == "__main__":
    unittest.main()