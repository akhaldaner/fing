"""Тесты Фазы Б.3 для src/plan.py: ввод календаря и удаление планов."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import plan  # noqa: E402  (импорт ниже sys.path — норма для тестов)


def cells_of(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


class ResolveCalendarTypeTest(unittest.TestCase):
    """Алиасы типов: по каждому виду услуг и платежей."""

    def test_income_aliases(self):
        for raw in ("доход", "Зарплата", " премия ", "поступление"):
            self.assertEqual(plan.resolve_calendar_type(raw), "INCOME")

    def test_essent_service_aliases(self):
        for raw in (
            "ЖКХ",
            "коммуналка",
            "интернет",
            "домашний интернет",
            "связь",
            "телефон",
            "подписка",
            "услуга",
            "услуги",
            "страховка",
            "обязательство",
            "обязательный",
        ):
            self.assertEqual(plan.resolve_calendar_type(raw), "ESSENT")

    def test_debt_aliases(self):
        for raw in ("кредит", "платёж по кредиту", "платеж по кредиту", "долг"):
            self.assertEqual(plan.resolve_calendar_type(raw), "DEBT")

    def test_oneoff_aliases(self):
        for raw in ("разовая", "разовое", "покупка"):
            self.assertEqual(plan.resolve_calendar_type(raw), "ONEOFF")

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_calendar_type("лотерея"))


class ResolveLifecycleTest(unittest.TestCase):
    """Lifecycle: подтверждаю / планируется / ориентировочно."""

    def test_default_is_planned(self):
        self.assertEqual(plan.resolve_lifecycle(""), "PLANNED")
        self.assertEqual(plan.resolve_lifecycle("планируется"), "PLANNED")

    def test_confirmed(self):
        self.assertEqual(plan.resolve_lifecycle("подтверждаю"), "CONFIRMED")
        self.assertEqual(plan.resolve_lifecycle("точно"), "CONFIRMED")

    def test_tentative(self):
        self.assertEqual(plan.resolve_lifecycle("ориентировочно"), "TENTATIVE")

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_lifecycle("наверное"))

    def test_cancelled(self):
        self.assertEqual(plan.resolve_lifecycle("отменено"), "CANCELLED")


class ResolveFlagTest(unittest.TestCase):
    """Внутридневной порядок -> колонка Flag (§10.3)."""

    def test_empty_is_default(self):
        self.assertEqual(plan.resolve_flag(""), "")

    def test_after_income(self):
        self.assertEqual(plan.resolve_flag("после дохода"), "pay_after_income=true")
        self.assertEqual(plan.resolve_flag("После"), "pay_after_income=true")

    def test_pay_after(self):
        self.assertEqual(
            plan.resolve_flag("не раньше 2027-02-01"), "pay_after=2027-02-01"
        )

    def test_pay_after_bad_date(self):
        self.assertIsNone(plan.resolve_flag("не раньше завтра"))

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_flag("пока не знаю"))


class BuildCalendarLineTest(unittest.TestCase):
    """Формат строки CALENDAR: 8 ячеек строго по порядку колонок."""

    def test_line_format(self):
        line = plan.build_calendar_line(
            "2027-01-15",
            "домашний интернет",
            "500.00",
            "ESSENT",
            "CONFIRMED",
            flag="pay_after_income=true",
            comment="месяц",
        )
        self.assertEqual(
            cells_of(line),
            [
                "2027-01-15",
                "домашний интернет",
                "500.00",
                "ESSENT",
                "CONFIRMED",
                "pay_after_income=true",
                "",
                "месяц",
            ],
        )

    def test_defaults_empty(self):
        line = plan.build_calendar_line(
            "2027-01-15", "премия", "30000.00", "INCOME", "PLANNED"
        )
        self.assertEqual(cells_of(line)[5:], ["", "", ""])


class IsDeletableTest(unittest.TestCase):
    """D-022: CONSUMED — доказательство, удалить нельзя."""

    def test_consumed_not_deletable(self):
        cells = [
            "2027-01-10",
            "кредит",
            "5000.00",
            "DEBT",
            "CONSUMED",
            "",
            "A-20270110-01",
            "",
        ]
        self.assertFalse(plan.is_deletable(cells))

    def test_planned_deletable(self):
        cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", "PLANNED", "", "", ""]
        self.assertTrue(plan.is_deletable(cells))

    def test_cancelled_deletable(self):
        cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", "CANCELLED", "", "", ""]
        self.assertTrue(plan.is_deletable(cells))


class CalendarRowsParserTest(unittest.TestCase):
    """Выбор строк CALENDAR из текста: шапка и разделитель пропускаются."""

    SAMPLE = [
        "## 1. JOURNAL",
        "| A-20270101-01 | 2027-01-01 |",
        "## 3. CALENDAR",
        "| Date | Event | Amount | Type | Lifecycle | Flag | " "JournalRef | Comment |",
        "|---|---|---|---|---|---|---|---|",
        "| 2027-01-15 | домашний интернет | 500.00 | ESSENT | PLANNED | | | |",
        "| 2027-01-20 | кредит | 5000.00 | DEBT | CONFIRMED | | | |",
        "## 4. MODEL",
        "| Параметр | Значение |",
    ]

    def test_rows_extracted(self):
        rows = plan.calendar_rows(self.SAMPLE)
        self.assertEqual(len(rows), 2)
        self.assertIn("домашний интернет", rows[0])
        self.assertIn("кредит", rows[1])

    def test_stops_at_model(self):
        rows = plan.calendar_rows(self.SAMPLE)
        self.assertFalse(any("Параметр" in r for r in rows))


class FindDuplicateTest(unittest.TestCase):
    """Страж задвоения дохода: точный дубль, живой lifecycle."""

    ROW = "| 2027-01-15 | зарплата | 80000.00 | INCOME | PLANNED | | | |"

    def test_exact_match_found(self):
        found = plan.find_duplicate([self.ROW], "2027-01-15", "зарплата", "INCOME")
        self.assertEqual(found, self.ROW)

    def test_other_date_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-16", "зарплата", "INCOME")
        )

    def test_other_event_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-15", "премия", "INCOME")
        )

    def test_other_type_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-15", "зарплата", "ESSENT")
        )

    def test_consumed_not_a_duplicate(self):
        consumed = self.ROW.replace("PLANNED", "CONSUMED")
        self.assertIsNone(
            plan.find_duplicate([consumed], "2027-01-15", "зарплата", "INCOME")
        )


class SetLifecycleTest(unittest.TestCase):
    """Смена Lifecycle на месте: меняется только ячейка 5, остальное — как было."""

    ROW = "| 2027-01-15 | премия | 30000.00 | INCOME | PLANNED | | | ждём |"

    def test_lifecycle_replaced(self):
        new_line = plan.set_lifecycle(self.ROW, "CONFIRMED")
        self.assertEqual(
            cells_of(new_line),
            cells_of(self.ROW)[:4] + ["CONFIRMED"] + cells_of(self.ROW)[5:],
        )

    def test_other_cells_untouched(self):
        new_line = plan.set_lifecycle(self.ROW, "TENTATIVE")
        self.assertEqual(cells_of(new_line)[5:], ["", "", "ждём"])


if __name__ == "__main__":
    unittest.main()
