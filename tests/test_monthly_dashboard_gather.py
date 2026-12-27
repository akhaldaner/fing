"""Проверки чтения месячного конверта через gather."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import monthly_budget  # noqa: E402


AS_OF = date(2027, 1, 15)


def model():
    return {
        "data_as_of_date": AS_OF.isoformat(),
        "l_norm_food": "3000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "lnorm_completed_full_months": "2026-01,2026-02,2026-03,2026-04,2026-05,2026-06",
        "arithmetic_residual_tolerance": "0.01",
        "min_cash_required": "0",
        "survival_floor": "0",
        "food_aliases": [],
        "household_aliases": [],
        "health_aliases": [],
        "care_aliases": [],
        "rare_service_categories": [],
        "debt_freshness": "FRESH",
        "balance_scope": "CONFIRMED",
    }


def row(rid, day, kind, amount, sign="-", balance="", category="", eff=""):
    return {
        "id": rid, "date": day, "type": kind, "amount": amount,
        "sign": sign, "balance": balance, "category": category,
        "eff_category": eff, "period": "", "start": "", "ref": "",
        "comment": "", "cashback": "",
    }


def calendar_row(day, kind, amount):
    return {
        "date": day, "type": kind, "amount": amount, "event": "SYN",
        "flag": "", "lifecycle": "CONFIRMED",
    }


def journal():
    budget = monthly_budget.budget_record("SYN-B", "2027-01", "10000", "0")
    return [
        row("SYN-BAL", "2027-01-01", "INFO", "0", sign="", balance="100000"),
        budget,
        row("SYN-REG", AS_OF.isoformat(), "REG", "600", category="еда", eff="Еда"),
    ]


class MonthlyDashboardGatherTest(unittest.TestCase):
    def test_gather_reads_fixed_budget_and_actual_spend(self):
        ctx = dashboard.gather(model(), journal(), [], [], [])
        p = ctx["monthly"]
        self.assertEqual(p["opening_budget"], Decimal("10000"))
        self.assertEqual(p["life_spent"], Decimal("600"))
        self.assertEqual(p["remaining"], Decimal("9400"))
        self.assertNotIn("protected", ctx)

    def test_gather_month_obligations_stop_at_month_end(self):
        cal = [
            calendar_row("2027-01-20", "ESSENT", "-1500"),
            calendar_row("2027-02-01", "ESSENT", "-9000"),
        ]
        ctx = dashboard.gather(model(), journal(), cal, [], [])
        self.assertEqual(ctx["monthly"]["obligations"], Decimal("1500"))

    def test_gather_does_not_mutate_journal_budget_record(self):
        j = journal()
        before = [dict(r) for r in j]
        dashboard.gather(model(), j, [], [], [])
        self.assertEqual(j, before)

    def test_liquidity_limit_note_is_printed_with_date(self):
        ctx = {
            "as_of": AS_OF,
            "available": Decimal("10000"),
            "pillow_target": Decimal("5000"),
            "monthly": {
                "opening_budget": Decimal("10000"),
                "life_spent": Decimal("1000"),
                "remaining": Decimal("9000"),
                "obligations": Decimal("0"),
                "available": Decimal("1000"),
                "shortfall": Decimal("0"),
                "source": "liquidity",
                "liquidity_minimum": Decimal("6000"),
                "liquidity_minimum_date": date(2027, 1, 20),
            },
        }
        out = io.StringIO()
        with redirect_stdout(out):
            dashboard.print_monthly_budget_block(ctx)
        text = out.getvalue()
        norm = " ".join(text.split())
        self.assertIn("[свободная сумма ограничена минимумом кассы 20.01.2027]", norm)
        self.assertIn("20.01.2027", text)
        self.assertNotIn("В самый трудный день", norm)
        self.assertNotIn("6 000.00 ₽", norm)


if __name__ == "__main__":
    unittest.main()
