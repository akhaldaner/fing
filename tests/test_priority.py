"""Очередь досрочного погашения: порядок по ставке, писарь No."""

import unittest
from decimal import Decimal

import debt

CREDITS = "\n".join(
    [
        "## 2. CREDITS",
        "| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |",
        "|---|---|---|---|---|---|---|---|---|",
        "| кредит А | 50000.00 | 3000.00 | 12% | 2026-12-05 | 2028-01-01 | — | ACTIVE | x |",
        "| 2 приоритет в очереди на досрочное погашение | 10000.00 | 2000.00 | 15% | 2026-12-01 | 2027-06-01 | — | ACTIVE | x |",
        "| кредит Б | 8000.00 | 1500.00 | 12% | 2026-12-03 | 2027-01-01 | — | ACTIVE | x |",
        "| кредит В | 7000.00 | 1000.00 | мусор | 2026-12-04 | 2026-12-20 | — | ACTIVE | x |",
    ]
).splitlines()


class ParseRateTest(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(debt.parse_rate("12%"), Decimal("12"))

    def test_fractional(self):
        self.assertEqual(debt.parse_rate("8.5%"), Decimal("8.5"))

    def test_empty_and_garbage(self):
        self.assertIsNone(debt.parse_rate(""))
        self.assertIsNone(debt.parse_rate("мусор"))


class ParsePriorityTest(unittest.TestCase):
    def test_full_name(self):
        self.assertEqual(
            debt.parse_priority("1 приоритет в очереди на досрочное погашение"), 1
        )

    def test_plain_number(self):
        self.assertEqual(debt.parse_priority("2"), 2)

    def test_no_digits(self):
        self.assertIsNone(debt.parse_priority("в очереди"))


class SuggestedOrderTest(unittest.TestCase):
    def test_rate_desc_balance_tiebreak_unknown_last(self):
        order = debt.suggested_priority_order(CREDITS)
        names = [no for no, _, _ in order]
        self.assertEqual(
            names,
            [
                "2 приоритет в очереди на досрочное погашение",  # 15%
                "кредит Б",  # 12%, остаток 8 000 — меньше
                "кредит А",  # 12%, остаток 50 000
                "кредит В",  # ставка неизвестна — в конец
            ],
        )


class CurrentOrderTest(unittest.TestCase):
    def test_numbered_first_unnumbered_tail(self):
        order = debt.current_priority_order(CREDITS)
        self.assertEqual(order[0], "2 приоритет в очереди на досрочное погашение")
        self.assertEqual(order[1:], ["кредит А", "кредит Б", "кредит В"])


class ApplyOrderTest(unittest.TestCase):
    def test_rewrites_no_and_keeps_rest(self):
        result = debt.apply_priority_order(CREDITS, ["кредит Б", "кредит А"])
        row_b = [l for l in result if "кредит Б" in l or "8000.00" in l]
        self.assertTrue(
            any("1 приоритет в очереди на досрочное погашение" in l for l in row_b)
        )
        self.assertTrue(
            any("2 приоритет в очереди на досрочное погашение" in l for l in result)
        )

    def test_pure(self):
        original = CREDITS[:]
        debt.apply_priority_order(CREDITS, ["кредит Б", "кредит А"])
        self.assertEqual(CREDITS, original)
