"""Тесты Фазы А.1 для src/entry.py: чистые сборщики строк журнала."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import confirm  # noqa: E402
import consumption  # noqa: E402
import entry  # noqa: E402


class BuildLineTest(unittest.TestCase):
    """Сборка строки JOURNAL в формате spec:journal-columns."""

    def test_minimal_reg_row(self):
        """Минимальная REG-строка: только обязательные колонки."""
        line = entry.build_line(
            "A-20270110-01",
            "2027-01-10",
            "-",
            "REG",
            "synfood",
            "Еда",
            Decimal("1500.00"),
            balance="98500.00",
            comment="тест",
        )
        self.assertEqual(
            line,
            "| A-20270110-01 | 2027-01-10 | - | REG | synfood | Еда "
            "| 1500.00 |  |  | 98500.00 |  |  | тест |",
        )

    def test_stock_row_with_period_and_start(self):
        """STOCK-строка: период и дата начала покрытия на месте."""
        line = entry.build_line(
            "A-20270112-01",
            "2027-01-12",
            "-",
            "STOCK",
            "synhouse",
            "Хозяйство",
            Decimal("6200.00"),
            period="31d",
            start="2027-01-12",
            balance="92300.00",
        )
        self.assertEqual(
            line,
            "| A-20270112-01 | 2027-01-12 | - | STOCK | synhouse "
            "| Хозяйство | 6200.00 | 31d | 2027-01-12 | 92300.00 "
            "|  |  |  |",
        )

    def test_row_splits_into_13_cells(self):
        """Собранная строка режется на 13 ячеек - формат совместим с парсером."""
        line = entry.build_line(
            "A-20270110-01",
            "2027-01-10",
            "-",
            "REG",
            "synfood",
            "Еда",
            Decimal("1500.00"),
            balance="98500.00",
            comment="тест",
        )
        cells = confirm.fields(line)
        self.assertEqual(len(cells), 13)
        self.assertEqual(cells[0], "A-20270110-01")
        self.assertEqual(cells[9], "98500.00")  # Balance - десятая колонка


class NextBalanceTest(unittest.TestCase):
    """Баланс после операции [D-002 (Decimal из строк)]."""

    def test_expense_decreases(self):
        self.assertEqual(
            entry.next_balance("100000.00", "-", Decimal("1500.00")),
            Decimal("98500.00"),
        )

    def test_income_increases(self):
        self.assertEqual(
            entry.next_balance("98500.00", "+", Decimal("50000.00")),
            Decimal("148500.00"),
        )

    def test_accepts_string_balance(self):
        """last_balance[] возвращает строку из файла - функция переваривает."""
        self.assertEqual(
            entry.next_balance("100.50", "-", Decimal("0.50")),
            Decimal("100.00"),
        )


class AskAmountQuantizeTest(unittest.TestCase):
    """Граница ввода: сумма квантуется до копеек [ROUND_HALF_UP]."""

    def test_subkopeck_input_quantized_half_up(self):
        with mock.patch("builtins.input", return_value="0.77777"):
            got = entry.ask_amount("Сумма: ")
        self.assertEqual(got, Decimal("0.78"))

    def test_rounding_to_zero_refused(self):
        with mock.patch("builtins.input", return_value="0.004"):
            got = entry.ask_amount("Сумма: ")
        self.assertIsNone(got)

    def test_non_finite_amount_refused(self):
        for raw in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(raw=raw), mock.patch("builtins.input", return_value=raw):
                got = entry.ask_amount("Сумма: ")
            self.assertIsNone(got)


class ParseEconDateTest(unittest.TestCase):
    """Валидация экономической даты [подключится в А.2]."""

    def test_today_accepted(self):
        today = date(2027, 1, 10)
        self.assertEqual(entry.parse_econ_date("2027-01-10", today), today)

    def test_past_accepted(self):
        today = date(2027, 1, 10)
        self.assertEqual(entry.parse_econ_date("2027-01-05", today), date(2027, 1, 5))

    def test_future_rejected(self):
        today = date(2027, 1, 10)
        self.assertIsNone(entry.parse_econ_date("2027-01-11", today))

    def test_garbage_rejected(self):
        today = date(2027, 1, 10)
        for raw in ("вчера", "2027-13-01", "10.01.2027", ""):
            with self.subTest(raw=raw):
                self.assertIsNone(entry.parse_econ_date(raw, today))


class ParseStartTest(unittest.TestCase):
    """Граница ввода даты начала покрытия: конечный набор форматов,
    будущее разрешено,     мусор - переспрос. today - параметр (D-008 (чистые функции)).
    """

    TODAY = date(2027, 1, 10)

    def test_stock_iso(self):
        got = entry.parse_start("2027-01-05", "d", self.TODAY)
        self.assertEqual(got, "2027-01-05")

    def test_stock_dots(self):
        got = entry.parse_start("05.01.2027", "d", self.TODAY)
        self.assertEqual(got, "2027-01-05")

    def test_stock_slashes(self):
        got = entry.parse_start("05/01/2027", "d", self.TODAY)
        self.assertEqual(got, "2027-01-05")

    def test_stock_spaces_day_first(self):
        got = entry.parse_start("5 1 2027", "d", self.TODAY)
        self.assertEqual(got, "2027-01-05")

    def test_stock_spaces_year_first(self):
        got = entry.parse_start("2027 01 05", "d", self.TODAY)
        self.assertEqual(got, "2027-01-05")

    def test_stock_future_allowed(self):
        got = entry.parse_start("2027-02-01", "d", self.TODAY)
        self.assertEqual(got, "2027-02-01")

    def test_stock_empty_means_today(self):
        got = entry.parse_start("", "d", self.TODAY)
        self.assertEqual(got, "2027-01-10")

    def test_rare_year_month(self):
        got = entry.parse_start("2027-01", "m", self.TODAY)
        self.assertEqual(got, "2027-01")

    def test_rare_full_date_drops_day(self):
        got = entry.parse_start("15.01.2027", "m", self.TODAY)
        self.assertEqual(got, "2027-01")

    def test_rare_month_name_current_year(self):
        got = entry.parse_start("декабрь", "m", self.TODAY)
        self.assertEqual(got, "2027-12")

    def test_rare_month_name_current_month(self):
        got = entry.parse_start("январь", "m", self.TODAY)
        self.assertEqual(got, "2027-01")

    def test_rare_month_name_next_year(self):
        later = date(2027, 12, 15)
        got = entry.parse_start("январь", "m", later)
        self.assertEqual(got, "2028-01")

    def test_rare_empty_means_current_month(self):
        got = entry.parse_start("", "m", self.TODAY)
        self.assertEqual(got, "2027-01")

    def test_stock_garbage_rejected(self):
        for raw in ("вчера", "30.02.2027", "2027-13-01", "январь", "2027-01"):
            with self.subTest(raw=raw):
                self.assertIsNone(entry.parse_start(raw, "d", self.TODAY))

    def test_rare_garbage_rejected(self):
        for raw in ("вчера", "2027-13", "15", "13 месяц"):
            with self.subTest(raw=raw):
                self.assertIsNone(entry.parse_start(raw, "m", self.TODAY))


class ResolveTypeTest(unittest.TestCase):
    """А.2: алиасы типов [расход/доход/закупка/обязательство/разовая]."""

    def test_expense_aliases(self):
        self.assertEqual(entry.resolve_type("расход"), "REG")
        self.assertEqual(entry.resolve_type("-"), "REG")

    def test_essent_and_oneoff_aliases(self):
        self.assertEqual(entry.resolve_type("обязательство"), "ESSENT")
        self.assertEqual(entry.resolve_type("разовая"), "ONEOFF")

    def test_unknown_returns_none(self):
        self.assertIsNone(entry.resolve_type("спам"))


class InfoEntryTest(unittest.TestCase):
    """А.3, spec:scn-info-cashback-separate-from-cash: INFO-кэшбэк - рублевый остаток не меняется,
    снимок бонусов живет в своей колонке [spec:cashback-rules]."""

    def test_info_aliases(self):
        """'кэшбэк' и 'бонус' опознаются как INFO."""
        self.assertEqual(entry.resolve_type("кэшбэк"), "INFO")
        self.assertEqual(entry.resolve_type("бонус"), "INFO")

    def test_info_line_layout(self):
        """INFO-строка: Amount = 0.00, баланс прежний, Cashback = снимок,
        13 колонок - формат совместим с парсером [spec:journal-columns]."""
        line = entry.build_line(
            "SYN-INFO-01",
            "2027-01-02",
            "+",
            "INFO",
            "кэшбэк",
            "-",
            Decimal("0.00"),
            balance="5000.00",
            cashback="1234.56",
            comment="начисление за январь",
        )
        cells = confirm.fields(line)
        self.assertEqual(len(cells), 13)
        self.assertEqual(cells[6], "0.00")  # Amount не двигает деньги
        self.assertEqual(cells[9], "5000.00")  # Balance не изменился
        self.assertEqual(cells[10], "1234.56")  # Cashback = новый снимок

    def test_info_keeps_balance(self):
        """spec:scn-info-cashback-separate-from-cash: нулевая сумма не двигает остаток ни в одну сторону."""
        for sign in ("+", "-"):
            self.assertEqual(
                entry.next_balance("5000.00", sign, Decimal("0.00")),
                Decimal("5000.00"),
            )


class LastBalanceEffectiveTest(unittest.TestCase):
    """Эффективный остаток: корректировки spec:error-corrections [пустой баланс] учитываются."""

    def test_corrections_shift_balance(self):
        rows = [
            "| A-1 | 2026-11-13 | + | INCOME | Зарплата | - | 34800.00 |  |  | 34800.55 |  |  | факт |",
            "| A-2 | 2026-11-13 | - | INCOME | Зарплата | - | 34800.00 |  |  |  |  | A-1 | отмена |",
            "| A-3 | 2026-11-13 | + | INCOME | Зарплата | - | 31320.00 |  |  |  |  | A-1 | корректная |",
        ]
        self.assertEqual(entry.last_balance(rows), "31320.55")

    def test_plain_last_balance_unchanged(self):
        rows = [
            "| A-1 | 2026-11-13 | + | INCOME | Зарплата | - | 100.00 |  |  | 100.50 |  |  | факт |",
        ]
        self.assertEqual(entry.last_balance(rows), "100.50")

    def test_no_anchor_returns_empty(self):
        self.assertEqual(entry.last_balance([]), "")


class AskCategoryTest(unittest.TestCase):
    """D-038 (переспрос поведением): переспрос категории - мимо алиаса не выбрасывает
    из команды; [выход]/0 отменяют. Сосед [resolve_component] подменен -
    проверяем сам цикл диалога."""

    def _ask(self, inputs):
        def fake_resolve(row, _model):
            # имитация алиасов: 'мусор' не опознается, остальное - 'food'
            return None if row["category"] == "мусор" else "food"

        with mock.patch("builtins.input", side_effect=inputs), mock.patch(
            "consumption.resolve_component", side_effect=fake_resolve
        ), redirect_stdout(io.StringIO()):
            return entry.ask_category({})

    def test_alias_accepted_first_try(self):
        self.assertEqual(self._ask(["продукты"]), ("продукты", "food"))

    def test_unknown_asks_again(self):
        self.assertEqual(self._ask(["мусор", "хлеб"]), ("хлеб", "food"))

    def test_exit_word_cancels(self):
        self.assertIsNone(self._ask(["выход"]))

    def test_zero_cancels(self):
        self.assertIsNone(self._ask(["0"]))


class AppendAndPublishSeamTest(unittest.TestCase):
    """D-073 (публикация после любой пишущей команды): запись делегирует публикацию."""

    def test_append_and_publish_delegates_to_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "user_data.md"
            src.write_text(
                "## 1. JOURNAL\n"
                "| A-20270110-01 | 2027-01-10 | - | REG | synfood | Еда "
                "| 1500.00 |  |  | 98500.00 |  |  | факт |\n"
                "## 2. CREDITS\n",
                encoding="utf-8",
            )
            lines = src.read_text(encoding="utf-8").splitlines()
            rows = confirm.journal_rows(lines)
            new_line = entry.build_line(
                row_id="A-20270110-02",
                day="2027-01-10",
                sign="-",
                op_type="REG",
                category="synfood",
                eff_category="Еда",
                amount=Decimal("100.00"),
                balance="98400.00",
            )

            with mock.patch("confirm.convert_and_validate", return_value=0), mock.patch(
                "publication.publish", return_value=0
            ) as publish, redirect_stdout(io.StringIO()):
                rc = entry.append_and_publish(root, src, lines, rows, new_line)

        self.assertEqual(rc, 0)
        publish.assert_called_once_with(root)


if __name__ == "__main__":
    unittest.main()
