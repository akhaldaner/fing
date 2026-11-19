"""Г.3: 'обнови' пишет следующий платеж в календарь."""

import unittest
from decimal import Decimal

import debt
import plan

CREDITS = "\n".join(
    [
        "## 2. CREDITS",
        "| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |",
        "|---|---|---|---|---|---|---|---|---|",
        "| 1 | 50000.00 | 3000.00 | 12% | 2026-12-05 | 2028-01-01 | - | ACTIVE | кредит 1 |",
        "| 2 | 10000.00 | 2000.00 | 15% | 2026-12-01 | 2027-06-01 | - | ACTIVE | кредит 2 |",
        "| 3 | 7000.00 | 1000.00 | 20% | 2026-11-20 | 2026-12-20 | - | CLOSED | старый |",
    ]
).splitlines()

CAL = "\n".join(
    [
        "## 3.",
        "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
        "|---|---|---|---|---|---|---|---|",
        "| 2026-12-01 | Кредиты | -5000.00 | DEBT | PLANNED | | | |",
        "## 4. MODEL",
    ]
).splitlines()


class AggregatePaymentTest(unittest.TestCase):
    """Ближайший платеж: минимум дат и сумма платежей активных кредитов."""

    def test_min_date_and_total(self):
        agg = debt.aggregate_payment(CREDITS)
        self.assertEqual(agg.date, "2026-12-01")
        self.assertEqual(agg.total, Decimal("5000.00"))

    def test_closed_ignored(self):
        creds = [l for l in CREDITS if "CLOSED" not in l]
        agg = debt.aggregate_payment(creds)
        self.assertEqual(agg.total, Decimal("5000.00"))


class HasLivePlanTest(unittest.TestCase):
    def test_live_plan_found(self):
        self.assertTrue(plan.has_live_plan(CAL, "2026-12-01", debt.AGGREGATE_EVENT))

    def test_case_insensitive_event(self):
        # живой план со строчной буквы - тоже дубль (трофей 19.11)
        lower = [l.replace("Кредиты", "кредиты") for l in CAL]
        self.assertTrue(plan.has_live_plan(lower, "2026-12-01", debt.AGGREGATE_EVENT))

    def test_other_date_not_found(self):
        self.assertFalse(plan.has_live_plan(CAL, "2026-12-05", debt.AGGREGATE_EVENT))

    def test_consumed_not_live(self):
        dead = [l.replace("PLANNED", "CONSUMED") for l in CAL]
        self.assertFalse(plan.has_live_plan(dead, "2026-12-01", debt.AGGREGATE_EVENT))


class AddPlanLineTest(unittest.TestCase):
    def test_appends_after_last_calendar_row(self):
        line = "| 2026-12-05 | Кредиты | -3000.00 | DEBT | PLANNED | | | x |"
        result = plan.add_plan_line(CAL, line)
        self.assertIn(line, result)
        self.assertLess(result.index(CAL[3]), result.index(line))
        self.assertLess(result.index(line), result.index("## 4. MODEL"))

    def test_empty_calendar_goes_before_marker(self):
        bare = ["## 3.", "## 4. MODEL"]
        line = "| 2026-12-01 | Кредиты | -5000.00 | DEBT | PLANNED | | | |"
        result = plan.add_plan_line(bare, line)
        self.assertEqual(result[1], line)
