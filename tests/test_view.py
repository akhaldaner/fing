"""Просмотр списков [пролог фазы В, 24.11]: рендер и словари - без печати."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import messages  # noqa: E402
import validate  # noqa: E402
import view  # noqa: E402


class DayAndMoneyTest(unittest.TestCase):
    def test_day_ru(self):
        self.assertEqual(view.day_ru(date(2026, 12, 5)), "05.12.2026")

    def test_parse_day_formats(self):
        self.assertEqual(view.parse_day("2026-12-05", 2026), date(2026, 12, 5))
        self.assertEqual(view.parse_day("05.12.2026", 2026), date(2026, 12, 5))
        self.assertEqual(view.parse_day("05.12.", 2026), date(2026, 12, 5))
        self.assertIsNone(view.parse_day("вчера", 2026))

    def test_parse_range_month_word(self):
        rng = view.parse_range("декабрь", date(2026, 11, 24))
        self.assertEqual(rng, (date(2026, 12, 1), date(2026, 12, 31)))

    def test_parse_range_two_dates(self):
        rng = view.parse_range("01.12 15.12", date(2026, 11, 24))
        self.assertEqual(rng, (date(2026, 12, 1), date(2026, 12, 15)))

    def test_money_ru(self):
        self.assertEqual(view.money_ru("1234.5"), "1 234.50 ₽")
        self.assertEqual(view.money_ru("-350"), "−350.00 ₽")


class TableTest(unittest.TestCase):
    def test_flat_table_money_right(self):
        lines = view.build_table(
            ("Дата", "Сумма"),
            (("01.12.2026", "1 234.50 ₽"), ("15.12.2026", "−350.00 ₽")),
            width=200,
        )
        self.assertEqual(len(lines), 4)  # шапка, разделитель, 2 записи
        money_col = lines[0].index("Сумма")
        self.assertEqual(lines[2][money_col : money_col + 10], "1 234.50 ₽")
        self.assertEqual(lines[3][money_col : money_col + 10], " −350.00 ₽")
        self.assertTrue(lines[2].startswith("01.12.2026"))

    def test_narrow_window_card_mode(self):
        lines = view.build_table(
            ("Дата", "Тип", "Сумма", "Комментарий"),
            (("01.11.2026", "обязательное", "−582.00 ₽", "оплачено, перенос"),),
            width=30,
        )
        pairs = (
            ("Дата:", "01.11.2026"),
            ("Тип:", "обязательное"),
            ("Сумма:", "−582.00 ₽"),
            ("Комментарий:", "оплачено, перенос"),
        )
        for label, value in pairs:
            self.assertTrue(
                any(label in line and value in line for line in lines),
                f"{label} {value}",
            )
        self.assertTrue(all(len(line) <= 30 for line in lines))

    def test_exact_fit_stays_table(self):
        lines = view.build_table(("А", "Б"), (("1", "2"),), width=7)
        self.assertEqual(lines, ["А  Б", "-  -", "1  2"])


class ViewsTest(unittest.TestCase):
    def test_calendar_view_translates(self):
        row = {
            "date": "2026-12-05",
            "event": "Кредит",
            "amount": "15000",
            "type": "DEBT",
            "lifecycle": "CONFIRMED",
            "flag": "pay_after_income=true",
            "comment": "ежемесячный",
        }
        lines = view.calendar_view([row], width=200)
        self.assertTrue(any("05.12.2026" in line for line in lines))
        self.assertTrue(any("кредит" in line for line in lines))
        self.assertTrue(any("подтверждено" in line for line in lines))
        joined = " ".join(lines)
        self.assertIn("после", joined)
        self.assertIn("дохода", joined)

    def test_calendar_view_unknown_code_passthrough(self):
        row = {
            "date": "2026-12-05",
            "event": "?",
            "amount": "1",
            "type": "ZZZ",
            "lifecycle": "?",
            "flag": "",
            "comment": "",
        }
        lines = view.calendar_view([row], width=200)
        self.assertTrue(any("ZZZ" in line for line in lines))

    def test_journal_view_sign(self):
        rows = [
            {
                "date": "2026-12-05",
                "type": "REG",
                "category": "Еда",
                "sign": "-",
                "amount": "350",
                "balance": "12000.50",
                "comment": "",
            },
            {
                "date": "2026-12-06",
                "type": "RECLASS",
                "category": "ЖКХ",
                "sign": "",
                "amount": "100",
                "balance": "",
                "comment": "перекласс",
            },
        ]
        lines = view.journal_view(rows, width=200)
        self.assertTrue(any("−350.00 ₽" in line for line in lines))
        self.assertTrue(any("100.00 ₽" in line for line in lines))
        self.assertTrue(any("перекласс" in line for line in lines))

    def test_credits_view_status_and_dates(self):
        row = {
            "no": "Кредит А",
            "balance": "168713.11",
            "payment": "15000",
            "rate": "18.9",
            "next_payment_date": "2026-12-10",
            "end_date": "2028-06-10",
            "status": "ACTIVE",
            "comment": "",
        }
        lines = view.credits_view([row], width=200)
        self.assertTrue(any("10.12.2026" in line for line in lines))
        self.assertTrue(any("открыт" in line for line in lines))


class RareNeutralLabelTest(unittest.TestCase):
    """RARE в просмотре - нейтральная подпись, не утверждение о сервисе."""

    def test_calendar_rare_label_is_neutral(self):
        row = {
            "date": "2026-12-05",
            "event": "Химчистка",
            "amount": "100",
            "type": "RARE",
            "lifecycle": "PLANNED",
            "flag": "",
            "comment": "",
        }
        lines = view.calendar_view([row], width=200)
        joined = "\n".join(lines)
        self.assertIn("редкое", joined)
        self.assertNotIn("сервис", joined)

    def test_journal_rare_label_is_neutral(self):
        row = {
            "date": "2026-12-05",
            "type": "RARE",
            "category": "Химчистка",
            "sign": "-",
            "amount": "100",
            "balance": "",
            "comment": "",
        }
        lines = view.journal_view([row], width=200)
        joined = "\n".join(lines)
        self.assertIn("редкое", joined)
        self.assertNotIn("сервис", joined)


class VocabularyGuardTest(unittest.TestCase):
    def test_view_covers_allowed_values(self):
        self.assertTrue(
            validate.ALLOWED_JOURNAL_TYPES <= set(messages.VIEW_JOURNAL_TYPE)
        )
        self.assertTrue(
            validate.ALLOWED_CALENDAR_TYPES <= set(messages.VIEW_CALENDAR_TYPE)
        )
        self.assertTrue(validate.ALLOWED_LIFECYCLES <= set(messages.VIEW_LIFECYCLE))


class SortTest(unittest.TestCase):
    def test_journal_by_date_then_numeric_id(self):
        rows = [
            {"date": "2026-12-05", "id": "10"},
            {"date": "2026-12-05", "id": "2"},
            {"date": "2026-12-01", "id": "1"},
        ]
        ordered = view.sort_journal(rows)
        self.assertEqual([r["id"] for r in ordered], ["1", "2", "10"])

    def test_calendar_stable_within_day(self):
        rows = [
            {"date": "2026-12-05", "event": "первое"},
            {"date": "2026-12-01", "event": "раньше"},
            {"date": "2026-12-05", "event": "второе"},
        ]
        ordered = view.sort_calendar(rows)
        self.assertEqual(
            [r["event"] for r in ordered],
            ["раньше", "первое", "второе"],
        )


class JournalServiceRowsTest(unittest.TestCase):
    """spec:cash-confirmation: служебные balance_confirmation не показываются в журнале,
    их количество - одной строкой под таблицей."""

    def test_balance_confirmation_hidden_and_counted(self):
        rows = [
            {
                "id": "SYN-1",
                "date": "2026-12-01",
                "sign": "-",
                "type": "REG",
                "category": "synfood",
                "eff_category": "Еда",
                "amount": "100.00",
                "period": "",
                "start": "",
                "balance": "1 000.00",
                "cashback": "-",
                "ref": "",
                "comment": "",
            },
            {
                "id": "SYN-2",
                "date": "2026-12-01",
                "sign": "+",
                "type": "INFO",
                "category": "balance_confirmation",
                "eff_category": "",
                "amount": "0.00",
                "period": "",
                "start": "",
                "balance": "1 000.00",
                "cashback": "-",
                "ref": "",
                "comment": "NO_TRANSACTIONS_FROM=2026-12-01 " "TO=2026-12-01",
            },
        ]
        lines = view.journal_view(rows, width=200)
        joined = "\n".join(lines)
        self.assertNotIn("NO_TRANSACTIONS", joined)
        self.assertNotIn("balance_confirmation", joined)
        self.assertIn("Подтверждений остатка за период: 1", joined)


if __name__ == "__main__":
    unittest.main()
