"""Очередь досрочного погашения: порядок по ставке, писарь No."""

import unittest
from decimal import Decimal

import debt

CREDITS = "\n".join(
    [
        "## 2. CREDITS",
        "| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |",
        "|---|---|---|---|---|---|---|---|---|",
        "| кредит А | 50000.00 | 3000.00 | 12% | 2026-12-05 | 2028-01-01 | - | ACTIVE | x |",
        "| 2 приоритет в очереди на досрочное погашение | 10000.00 | 2000.00 | 15% | 2026-12-01 | 2027-06-01 | - | ACTIVE | x |",
        "| кредит Б | 8000.00 | 1500.00 | 12% | 2026-12-03 | 2027-01-01 | - | ACTIVE | x |",
        "| кредит В | 7000.00 | 1000.00 | мусор | 2026-12-04 | 2026-12-20 | - | ACTIVE | x |",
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
                "кредит Б",  # 12%, остаток 8 000 - меньше
                "кредит А",  # 12%, остаток 50 000
                "кредит В",  # ставка неизвестна - в конец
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


MODEL_TAIL = [
    "",
    "## 4. `MODEL`",
    "### 4.5. Per-loan payoff confirmations",
    "",
    "| LoanNo|PayoffAmount|EffectiveDate|ConfirmedAt|Source|Status|",
    "| ---|---|---|---|---|---|",
    "| старый кредит | 999.00 | 2026-01-01 | 2026-01-01 | сверка с банком | CONFIRMED |",
    "",
    "=== END USER DATA ===",
]


class PayoffConfirmationsEditTest(unittest.TestCase):
    """Г.5а: 'обнови' переписывает user_data.md MODEL 4.5 подтверждениями по активным кредитам."""

    def test_rows_per_active_credit_stale_dropped(self):
        lines = CREDITS + MODEL_TAIL
        result = debt.payoff_confirmations_edit(lines, "2026-11-18")
        joined = "\n".join(result)
        self.assertNotIn("старый кредит", joined)
        self.assertEqual(joined.count("| CONFIRMED |"), 4)  # 4 ACTIVE- кредита
        self.assertIn("=== END USER DATA ===", joined)  # хвост файла цел
        self.assertIn(
            "2 приоритет в очереди на досрочное погашение | 10000.00 | 2026-11-18",
            joined,
        )

    def test_pure(self):
        lines = CREDITS + MODEL_TAIL
        snapshot = lines[:]
        debt.payoff_confirmations_edit(lines, "2026-11-18")
        self.assertEqual(lines, snapshot)


class ApplyPayoffTest(unittest.TestCase):
    """Г.5б: водопад досрочки списывает балансы по очереди приоритета."""

    def test_single_loan_partial(self):
        lines = debt.apply_priority_order(CREDITS, ["кредит Б", "кредит А"])
        result, log = debt.apply_payoff(lines, Decimal("3000.00"))
        self.assertEqual(len(log), 1)
        name, paid, new_balance = log[0]
        self.assertEqual(name, "1 приоритет в очереди на досрочное погашение")
        self.assertEqual(paid, Decimal("3000.00"))
        self.assertEqual(new_balance, Decimal("5000.00"))  # 8000 - 3000

    def test_spillover_to_next_loan(self):
        lines = debt.apply_priority_order(CREDITS, ["кредит Б", "кредит А"])
        result, log = debt.apply_payoff(lines, Decimal("10000.00"))
        self.assertEqual(len(log), 2)
        self.assertEqual(log[0][1], Decimal("8000.00"))  # кредит Б обнулен
        self.assertEqual(log[1][1], Decimal("2000.00"))  # перетекло в следующий

    def test_pure(self):
        snapshot = CREDITS[:]
        debt.apply_payoff(CREDITS, Decimal("1000.00"))
        self.assertEqual(CREDITS, snapshot)

    def test_apply_payoff_rounds_half_up(self):
        """R-ARITH-02: страж правила, не воспроизведение боя.

        Фикстура вне боевого формата: трехзнаковый остаток ни один путь
        CLI не производит, входы всегда двузначные.
        """
        lines = "\n".join(
            [
                "## 2. CREDITS",
                "| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |",
                "|---|---|---|---|---|---|---|---|---|",
                "| кредит А | 100.015 | 10.00 | 12% | 2026-12-05 | 2028-01-01 | - | ACTIVE | x |",
            ]
        ).splitlines()
        result, log = debt.apply_payoff(lines, Decimal("0.01"))
        self.assertIn("| кредит А | 100.01 |", "\n".join(result))
