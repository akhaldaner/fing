"""Контракт единого писаря таблиц MODEL."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm
import debt
import messages
import source_tables  # noqa: E402  (импорт ниже sys.path - норма для тестов)


class MissingSectionRefusalTest(unittest.TestCase):
    """Отсутствующий подблок MODEL - громкий отказ."""

    def test_update_fields_refuses_missing_section_and_keeps_input(self):
        lines = [
            "## 4. MODEL",
            "",
            "=== END USER DATA ===",
        ]
        snapshot = lines[:]

        with self.assertRaises(source_tables.SectionNotFoundError):
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "DebtFreshness",
                {"Value": "STALE"},
            )

        self.assertEqual(lines, snapshot)


class UpdateFieldsUpsertTest(unittest.TestCase):
    """Характеризация: ключ есть - заменить значение, ключа нет - дописать строку."""

    def setUp(self):
        self.lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| Currency|RUB|",
            "| L_norm_food | 100.00 |",
            "",
            "### 4.4. Роллфорвард",
            "| Field|Value|",
            "| ---|---|---|",
            "| DebtBankTotalBalance|0.00 |",
        ]

    def test_appends_known_key_at_table_end(self):
        before = list(self.lines)
        result = source_tables.update_fields(
            self.lines,
            source_tables.SECTION_PARAMETERS,
            "LnormCompletedFullMonths",
            {"Value": "2026-09,2026-10"},
        )
        self.assertEqual(
            result,
            before[:7]
            + ["| LnormCompletedFullMonths | 2026-09,2026-10 |"]
            + before[7:],
        )
        self.assertEqual(self.lines, before)

    def test_replaces_existing_key_cells(self):
        before = list(self.lines)
        result = source_tables.update_fields(
            self.lines,
            source_tables.SECTION_PARAMETERS,
            "L_norm_food",
            {"Value": "150.00"},
        )
        self.assertEqual(result[6], "| L_norm_food | 150.00 |")
        self.assertEqual(
            [line for i, line in enumerate(result) if i != 6],
            [line for i, line in enumerate(before) if i != 6],
        )
        self.assertEqual(self.lines, before)


class DuplicateKeyRefusalTest(unittest.TestCase):
    """Дубль ключа: отказ с номерами строк, правка запрещена."""

    def test_duplicate_key_refuses_with_line_numbers(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| DebtFreshness|FRESH|",
            "| DebtFreshness|STALE|",
        ]
        with self.assertRaises(source_tables.DuplicateIdError) as ctx:
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "DebtFreshness",
                {"Value": "FRESH"},
            )
        self.assertIn("6", str(ctx.exception))
        self.assertIn("7", str(ctx.exception))
        self.assertEqual(lines[5], "| DebtFreshness|FRESH|")
        self.assertEqual(lines[6], "| DebtFreshness|STALE|")


class UntouchedLinesBytePreservationTest(unittest.TestCase):
    """Строки вне правки обязаны дойти до результата без изменений."""

    def test_untouched_lines_are_byte_identical(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "|Parameter|Value|",
            "|------|------|",
            "|  Currency  |  RUB  |",
            "| L_norm_food |100.00|",
            "",
            "### 4.4. Роллфорвард",
            "| Field|Value|",
            "| ---|---|---|",
            "| DebtBankTotalBalance|0.00 |",
        ]
        before = list(lines)
        result = source_tables.update_fields(
            lines,
            source_tables.SECTION_PARAMETERS,
            "Currency",
            {"Value": "EUR"},
        )
        self.assertEqual(result[5], "| Currency | EUR |")
        self.assertEqual(
            [line for i, line in enumerate(result) if i != 5],
            [line for i, line in enumerate(before) if i != 5],
        )
        self.assertEqual(lines, before)


class KeyRenameRefusalTest(unittest.TestCase):
    """Переименование через changes запрещено: идентичность строки не меняется."""

    def test_rename_via_changes_refuses(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| DebtFreshness|STALE|",
        ]
        with self.assertRaises(source_tables.KeyRenameError):
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "DebtFreshness",
                {"Parameter": "DebtFreshnes"},
            )
        self.assertEqual(lines[5], "| DebtFreshness|STALE|")


class UnknownKeyRefusalTest(unittest.TestCase):
    """Ключ вне белого списка: отказ вместо мусорного поля MODEL."""

    def test_unknown_key_refuses(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| Currency|RUB|",
        ]
        with self.assertRaises(source_tables.UnknownKeyError):
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "debt_freshnes",
                {"Value": "FRESH"},
            )
        self.assertEqual(lines[5], "| Currency|RUB|")


class UnknownColumnRefusalTest(unittest.TestCase):
    """Колонка вне канона: отказ с именем колонки вместо голого ValueError."""

    def test_unknown_column_refuses(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| Currency|RUB|",
        ]
        with self.assertRaises(source_tables.ColumnNotFoundError) as ctx:
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "Currency",
                {"Valu": "EUR"},
            )
        self.assertIn("Valu", str(ctx.exception))
        self.assertEqual(lines[5], "| Currency|RUB|")


class HeaderMismatchRefusalTest(unittest.TestCase):
    """Шапка не совпала с каноном: отказ до любой правки."""

    def test_wrong_header_refuses(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Param|Val|",
            "| ---|---|---|",
            "| Currency|RUB|",
        ]
        with self.assertRaises(source_tables.HeaderMismatchError):
            source_tables.update_fields(
                lines,
                source_tables.SECTION_PARAMETERS,
                "Currency",
                {"Value": "EUR"},
            )
        self.assertEqual(lines[3], "| Param|Val|")


class PayoffConfirmationsCreationTest(unittest.TestCase):
    """Создание user_data.md MODEL 4.5 через replace_records: каноническое место, круговой ридер."""

    def test_creates_section_and_reader_roundtrip(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| Currency|RUB|",
            "",
            "### 4.4. Роллфорвард",
            "| Field|Value|",
            "| ---|---|---|",
            "| DebtBankTotalBalance|0.00 |",
            "",
            "=== END USER DATA ===",
        ]
        records = [
            {
                "LoanNo": "3",
                "PayoffAmount": "15000.00",
                "EffectiveDate": "2026-12-10",
                "ConfirmedAt": "2026-12-10",
                "Source": "bank",
                "Status": "CONFIRMED",
            },
            {
                "LoanNo": "5",
                "PayoffAmount": "2000.00",
                "EffectiveDate": "2026-12-09",
                "ConfirmedAt": "2026-12-09",
                "Source": "bank",
                "Status": "PENDING",
            },
        ]
        result = source_tables.replace_records(
            lines, source_tables.SECTION_PAYOFF_CONFIRMATIONS, records
        )
        idx44 = next(i for i, line in enumerate(result) if line.startswith("### 4.4"))
        idx45 = next(i for i, line in enumerate(result) if line.startswith("### 4.5"))
        end = next(i for i, line in enumerate(result) if line.startswith("=== END"))
        self.assertTrue(idx44 < idx45 < end)
        self.assertEqual(result[:8], lines[:8])
        self.assertEqual(result[end:], lines[12:])
        self.assertEqual(debt.payoff_confirmed(result), {"3": Decimal("15000.00")})


class ReplaceRecordsTest(unittest.TestCase):
    """replace_records: замена строк user_data.md MODEL 4.5 и отказы пачки до любой записи."""

    def setUp(self):
        self.lines = [
            "## 4. MODEL",
            "",
            "### 4.5. Per-loan payoff confirmations",
            "",
            "| LoanNo|PayoffAmount|EffectiveDate|ConfirmedAt|Source|Status|",
            "| ---|---|---|---|---|---|",
            "| 1|100.00|2026-12-01|2026-12-01|bank|CONFIRMED|",
            "",
            "=== END USER DATA ===",
        ]
        self.before = list(self.lines)

    def test_replaces_existing_rows_roundtrip(self):
        records = [
            {
                "LoanNo": "2",
                "PayoffAmount": "250.00",
                "EffectiveDate": "2026-12-11",
                "ConfirmedAt": "2026-12-11",
                "Source": "bank",
                "Status": "CONFIRMED",
            }
        ]
        result = source_tables.replace_records(
            self.lines, source_tables.SECTION_PAYOFF_CONFIRMATIONS, records
        )
        self.assertEqual(result[:6], self.before[:6])
        self.assertEqual(result[-2:], self.before[-2:])
        self.assertEqual(debt.payoff_confirmed(result), {"2": Decimal("250.00")})
        self.assertEqual(self.lines, self.before)

    def test_duplicate_key_in_batch_refuses(self):
        records = [{"LoanNo": "3"}, {"LoanNo": "3"}]
        with self.assertRaises(source_tables.DuplicateIdError) as ctx:
            source_tables.replace_records(
                self.lines, source_tables.SECTION_PAYOFF_CONFIRMATIONS, records
            )
        self.assertIn("3", str(ctx.exception))
        self.assertEqual(self.lines, self.before)

    def test_missing_key_column_refuses(self):
        records = [{"PayoffAmount": "100.00"}]
        with self.assertRaises(source_tables.ColumnNotFoundError) as ctx:
            source_tables.replace_records(
                self.lines, source_tables.SECTION_PAYOFF_CONFIRMATIONS, records
            )
        self.assertIn("LoanNo", str(ctx.exception))
        self.assertEqual(self.lines, self.before)


class AppendRecordTest(unittest.TestCase):
    """append_record: автономер, создание user_data.md MODEL 4.3, объявление один раз."""

    def test_creates_decisions_section_and_announces_once(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|---|",
            "| Currency|RUB|",
            "",
            "### 4.4. Роллфорвард",
            "| Field|Value|",
            "| ---|---|---|",
            "| DebtBankTotalBalance|0.00 |",
            "",
            "=== END USER DATA ===",
        ]
        before = list(lines)
        calls = []
        result = source_tables.append_record(
            lines,
            source_tables.SECTION_DECISIONS,
            {"Area": "L_norm", "Decision": "закрытие 2026-11", "Effect": "food=100"},
            notify=calls.append,
        )
        idx41 = next(i for i, line in enumerate(result) if line.startswith("### 4.1"))
        idx43 = next(i for i, line in enumerate(result) if line.startswith("### 4.3"))
        idx44 = next(i for i, line in enumerate(result) if line.startswith("### 4.4"))
        self.assertTrue(idx41 < idx43 < idx44)
        records = confirm.decision_records(result)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["Area"], "L_norm")
        self.assertEqual(records[0]["ID"], "D" + "D-001")
        self.assertEqual(
            calls,
            [
                messages.MODEL_SECTION_CREATED.format(
                    heading=source_tables.CANONICAL_HEADINGS[
                        source_tables.SECTION_DECISIONS
                    ]
                )
            ],
        )
        self.assertEqual(lines, before)

    def test_appends_to_existing_without_announcement(self):
        lines = [
            "## 4. MODEL",
            "",
            "### 4.3. Решения модели",
            "",
            "| ID|Area|Decision|Effect|",
            "| ---|---|---|---|",
            "| " + "D" + "D-002" + "|L_norm|старое|x=1|",
            "",
            "=== END USER DATA ===",
        ]
        before = list(lines)
        calls = []
        result = source_tables.append_record(
            lines,
            source_tables.SECTION_DECISIONS,
            {"Area": "L_norm", "Decision": "новое", "Effect": "y=2"},
            notify=calls.append,
        )
        records = confirm.decision_records(result)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["Decision"], "старое")
        self.assertEqual(records[1]["ID"], "D" + "D-003")
        self.assertEqual(calls, [])
        self.assertEqual(result[:7], before[:7])
        self.assertEqual(result[-2:], before[-2:])
        self.assertEqual(lines, before)


class CreationPolicyRefusalTest(unittest.TestCase):
    """Права создания: update не создает; user_data.md MODEL 4.1, 4.4 не создаются никогда."""

    def setUp(self):
        self.lines = ["## 4. MODEL", "", "=== END USER DATA ==="]

    def test_update_never_creates_open_layer(self):
        with self.assertRaises(source_tables.SectionNotFoundError):
            source_tables.update_fields(
                self.lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"Status": "RESOLVED"},
            )

    def test_append_never_creates_parameters(self):
        with self.assertRaises(source_tables.SectionNotFoundError):
            source_tables.append_record(
                self.lines,
                source_tables.SECTION_PARAMETERS,
                {"Parameter": "Currency", "Value": "RUB"},
            )

    def test_replace_never_creates_rollforward(self):
        with self.assertRaises(source_tables.SectionNotFoundError):
            source_tables.replace_records(
                self.lines, source_tables.SECTION_ROLLFORWARD, []
            )


class UpdateRecordTest(unittest.TestCase):
    """Точечное обновление строки по ключу: меняются только заявленные ячейки."""

    def setUp(self):
        self.lines = [
            "## 4. MODEL",
            "",
            "### 4.2. Слой D - открытые проблемы",
            "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
            "| ---|---|---|---|---|---|---|---|---|",
            "| D-001|2026-12-01|расхождение кассы|CASH|HIGH|OPEN|проверить|||",
            "| D-002|2026-12-02|мелочь|CASH|MEDIUM|IN_PROGRESS|в работе|||",
            "",
            "=== END USER DATA ===",
        ]

    def test_updates_only_declared_cells(self):
        result = source_tables.update_record(
            self.lines,
            source_tables.SECTION_OPEN_LAYER,
            "D-001",
            {"Status": "RESOLVED", "Resolution": "сверено"},
        )
        row = next(line for line in result if line.startswith("| D-001"))
        cells = confirm.fields(row)
        self.assertEqual(cells[5], "RESOLVED")
        self.assertEqual(cells[8], "сверено")
        self.assertEqual(cells[2], "расхождение кассы")
        untouched = next(line for line in result if line.startswith("| D-002"))
        self.assertEqual(untouched, self.lines[6])

    def test_input_unchanged(self):
        snapshot = self.lines[:]
        source_tables.update_record(
            self.lines,
            source_tables.SECTION_OPEN_LAYER,
            "D-001",
            {"Status": "RESOLVED"},
        )
        self.assertEqual(self.lines, snapshot)

    def test_refuses_missing_section(self):
        lines = ["## 4. MODEL", "", "=== END USER DATA ==="]
        with self.assertRaises(source_tables.SectionNotFoundError):
            source_tables.update_record(
                lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"Status": "RESOLVED"},
            )

    def test_refuses_bad_header(self):
        lines = self.lines[:]
        lines[3] = lines[3].replace("Action", "Act")
        with self.assertRaises(source_tables.HeaderMismatchError):
            source_tables.update_record(
                lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"Status": "RESOLVED"},
            )

    def test_refuses_unknown_column(self):
        with self.assertRaises(source_tables.ColumnNotFoundError):
            source_tables.update_record(
                self.lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"Status": "RESOLVED", "Comment": "лишнее"},
            )

    def test_refuses_key_rename(self):
        with self.assertRaises(source_tables.KeyRenameError):
            source_tables.update_record(
                self.lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"ID": "D-003"},
            )

    def test_refuses_missing_record(self):
        with self.assertRaises(source_tables.RecordNotFoundError):
            source_tables.update_record(
                self.lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-003",
                {"Status": "RESOLVED"},
            )

    def test_refuses_duplicate_key(self):
        lines = self.lines[:6] + [self.lines[5]] + self.lines[6:]
        with self.assertRaises(source_tables.DuplicateIdError):
            source_tables.update_record(
                lines,
                source_tables.SECTION_OPEN_LAYER,
                "D-001",
                {"Status": "RESOLVED"},
            )


if __name__ == "__main__":
    unittest.main()
