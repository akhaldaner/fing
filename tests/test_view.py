"""Просмотр списков (пролог фазы В, 24.11): рендер и словари - без печати."""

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
    def test_money_right_aligned(self):
        lines = view.build_table(
            ("Дата", "Сумма"),
            (("01.12.2026", "1 234.50 ₽"), ("15.12.2026", "−350.00 ₽")),
        )
        money_col = lines[0].index("Сумма")
        self.assertEqual(lines[2][money_col : money_col + 10], "1 234.50 ₽")
        self.assertEqual(lines[3][money_col : money_col + 10], " −350.00 ₽")
        self.assertTrue(lines[2].startswith("01.12.2026"))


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
        lines = view.calendar_view([row])
        self.assertIn("05.12.2026", lines[2])
        self.assertIn("кредит", lines[2])
        self.assertIn("подтверждено", lines[2])
        self.assertIn("после дохода", lines[2])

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
        lines = view.calendar_view([row])
        self.assertIn("ZZZ", lines[2])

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
        lines = view.journal_view(rows)
        self.assertIn("−350.00 ₽", lines[2])
        self.assertIn("100.00 ₽", lines[3])
        self.assertIn("перекласс", lines[3])

    def test_credits_view_status_and_dates(self):
        row = {
            "no": "Кредит А",
            "balance": "168713.11",
            "payment": "15000",
            "rate": "18.9",
            "next_payment_date": "2026-12-10",
            "end_date": "2028-06-10",
            "status": "STALE",
            "comment": "",
        }
        lines = view.credits_view([row])
        self.assertIn("10.12.2026", lines[2])
        self.assertIn("требует сверки", lines[2])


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
