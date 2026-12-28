"""Подключение горизонта: крышка NextIncomeDate [R-DEF-07], гейт HG-04
[spec:hard-gates, приоритет 4], отказ досрочки при неполном календаре [spec:forecast-horizon].
Синтетика: модель-минимум и календарь из одного события; живые data/
не трогаются [D-014 (песочница)].
"""

import contextlib
import io
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import dates  # noqa: E402
import emergency  # noqa: E402

MODEL = {
    "data_as_of_date": "2026-12-01",
    "balance_scope": "ALL",
    "debt_freshness": "FRESH",
    "l_norm_food": "3000",
    "l_norm_household": "0",
    "l_norm_health": "0",
    "l_norm_care": "0",
    "food_aliases": ["synfood"],
    "household_aliases": [],
    "health_aliases": [],
    "care_aliases": [],
    "rare_service_categories": [],
    "pil_critical": "10000",
    "pil_safe": "15000",
    "survival_floor": "400",
    "arithmetic_residual_tolerance": "1.00",
    "min_cash_required": "0",
}
JOURNAL = [{"id": "SYN-1", "date": "2026-12-01", "balance": "50000.00", "cashback": ""}]
# Активный кредит без даты следующего платежа: долговой блок на экране есть,
# горизонт не сдвигается (next_debt_date пропускает пустую дату).
CREDIT = [
    {
        "no": "1",
        "status": "ACTIVE",
        "payment": "1000.00",
        "balance": "5000.00",
        "next_payment_date": "",
    }
]
SIX_MONTHS = "2026-06,2026-07,2026-08,2026-09,2026-10,2026-11"


def ev(day, typ="ESSENT", amount="-1000.00"):
    """Событие-минимум: дата, тип, сумма, пустой флаг."""
    return {
        "date": day.isoformat(),
        "type": typ,
        "amount": amount,
        "flag": "",
        "event": "SYN",
        "lifecycle": "CONFIRMED",
    }


class NextIncomeDateTest(unittest.TestCase):
    """R-DEF-07: доход есть - его дата; нет - конец горизонта, не цикл."""

    def test_income_inside_horizon(self):
        by_date = {"2026-12-03": [ev(date(2026, 12, 3), "INCOME", "5000.00")]}
        self.assertEqual(
            emergency.next_income_date(by_date, date(2026, 12, 2), date(2026, 12, 31)),
            date(2026, 12, 3),
        )

    def test_no_income_returns_horizon_end(self):
        by_date = {"2026-12-05": [ev(date(2026, 12, 5))]}
        self.assertEqual(
            emergency.next_income_date(by_date, date(2026, 12, 2), date(2026, 12, 31)),
            date(2026, 12, 31),
        )

    def test_empty_calendar_does_not_hang(self):
        self.assertEqual(
            emergency.next_income_date({}, date(2026, 12, 2), date(2026, 12, 31)),
            date(2026, 12, 31),
        )


class GatePriorityTest(unittest.TestCase):
    """spec:hard-gates: приоритет гейтов HG-01, HG-02, HG-03, HG-04, HG-05."""

    CLEAN = {"debt_freshness": "FRESH", "balance_scope": "ALL"}
    HIGH = [{"ID": "D-001", "Severity": "HIGH", "Status": "OPEN"}]

    def test_stale_debt_first(self):
        self.assertEqual(
            dashboard.first_failed_gate(
                {"debt_freshness": "STALE"}, True, True, self.HIGH
            ),
            "HG-01",
        )

    def test_unknown_scope_second(self):
        self.assertEqual(
            dashboard.first_failed_gate(
                {"balance_scope": "UNKNOWN"}, True, True, self.HIGH
            ),
            "HG-02",
        )

    def test_open_high_third(self):
        self.assertEqual(
            dashboard.first_failed_gate(self.CLEAN, False, False, self.HIGH),
            "HG-03",
        )

    def test_open_high_before_incomplete(self):
        self.assertEqual(
            dashboard.first_failed_gate(self.CLEAN, False, True, self.HIGH),
            "HG-03",
        )

    def test_open_high_before_emergency(self):
        self.assertEqual(
            dashboard.first_failed_gate(self.CLEAN, True, True, self.HIGH),
            "HG-03",
        )

    def test_medium_open_does_not_block(self):
        medium = [{"ID": "D-002", "Severity": "MEDIUM", "Status": "OPEN"}]
        self.assertIsNone(dashboard.first_failed_gate(self.CLEAN, False, False, medium))

    def test_resolved_high_does_not_block(self):
        resolved = [{"ID": "D-001", "Severity": "HIGH", "Status": "RESOLVED"}]
        self.assertIsNone(
            dashboard.first_failed_gate(self.CLEAN, False, False, resolved)
        )

    def test_incomplete_before_emergency(self):
        self.assertEqual(
            dashboard.first_failed_gate(self.CLEAN, True, True, []), "HG-04"
        )

    def test_emergency_when_calendar_complete(self):
        self.assertEqual(
            dashboard.first_failed_gate(self.CLEAN, True, False, []), "HG-05"
        )

    def test_all_clean_no_gate(self):
        self.assertIsNone(dashboard.first_failed_gate(self.CLEAN, False, False, []))


class BlockerAdviceTest(unittest.TestCase):
    """Отказ называет адрес проблемы и ближайший шаг."""

    def test_hg04_names_gap_and_step(self):
        horizon = dates.Horizon(date(2026, 12, 5), date(2026, 12, 31), True)
        advice = dashboard.blocker_advice("HG-04", date(2026, 12, 5), horizon)
        self.assertIn("05.12.2026", advice)
        self.assertIn("31.12.2026", advice)
        self.assertIn("Внесите", advice)

    def test_hg03_names_problem_id(self):
        high = [{"ID": "D-003", "Severity": "HIGH", "Status": "IN_PROGRESS"}]
        advice = dashboard.blocker_advice("HG-03", date(2026, 12, 5), None, high)
        self.assertIn("D-003", advice)
        self.assertIn("проблем", advice)


class GatherWiringTest(unittest.TestCase):
    """Сквозной прогон: обрезанный календарь морозит досрочку в выводе."""

    def _dashboard(self, calendar_rows, open_d=(), model=None):
        ctx = dashboard.gather(
            model or MODEL, JOURNAL, calendar_rows, CREDIT, list(open_d)
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            dashboard.quick_dashboard(ctx, MODEL)
        return ctx, out.getvalue()

    def test_truncated_calendar_freezes_prepay(self):
        ctx, out = self._dashboard([ev(date(2026, 12, 5))])
        self.assertTrue(ctx["horizon"].incomplete)
        self.assertEqual(ctx["h_forecast"], date(2026, 12, 5))
        self.assertEqual(ctx["horizon"].h_required, date(2027, 2, 28))
        self.assertIn("заморожено", out)
        self.assertIn("28.02.2027", out)

    def test_complete_calendar_not_frozen(self):
        ctx, out = self._dashboard([ev(date(2027, 3, 15))])
        self.assertFalse(ctx["horizon"].incomplete)
        self.assertNotIn("заморожено", out)

    def test_open_high_raises_buffer_when_calibrated(self):
        """Стаж >=6: без HIGH буфер 0, с открытой HIGH - 2%."""
        model = {**MODEL, "lnorm_completed_full_months": SIX_MONTHS}
        high = [{"ID": "D-001", "Severity": "HIGH", "Status": "OPEN"}]
        clean, _ = self._dashboard([ev(date(2027, 3, 15))], model=model)
        flagged, _ = self._dashboard([ev(date(2027, 3, 15))], open_d=high, model=model)
        self.assertEqual(clean["buffer"], Decimal("0"))
        self.assertEqual(flagged["buffer"], Decimal("0.02"))

    def test_open_high_freezes_prepay_in_output(self):
        """Сквозной прогон: открытая HIGH морозит досрочку и называется."""
        high = [{"ID": "D-001", "Severity": "HIGH", "Status": "OPEN"}]
        _ctx, out = self._dashboard([ev(date(2027, 3, 15))], open_d=high)
        self.assertIn("заморожено", out)
        self.assertIn("D-001", out)


if __name__ == "__main__":
    unittest.main()
