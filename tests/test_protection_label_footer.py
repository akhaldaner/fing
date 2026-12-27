"""Проверки подписи защиты с месяцем в родительном падеже и пустой строки футера."""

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

D = Decimal
MONTHS_GEN = (
    "", "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


class ProtectionLabelAndFooterTest(unittest.TestCase):
    def test_protected_label_uses_month_genitive_and_column(self):
        for month in range(1, 13):
            day = date(2027, month, 20)
            ctx = {
                "as_of": day,
                "income_date": day,
                "available": D("50000"),
                "pillow_target": D("10000"),
                "monthly": {
                    "opening_budget": D("10000"),
                    "life_spent": D("0"),
                    "remaining": D("10000"),
                    "overrun": D("0"),
                    "obligations": D("1000"),
                    "obl_plan": D("1000"),
                    "obl_paid": D("0"),
                    "obl_overrun": D("0"),
                    "obl_protected": D("1000"),
                    "fact_pillow_formed": True,
                    "available": D("1000"),
                    "shortfall": D("0"),
                    "source": "envelope",
                },
            }
            out = io.StringIO()
            with redirect_stdout(out):
                dashboard.print_monthly_budget_block(ctx)
            label = "Защищено до исполнения всех обязательств " + MONTHS_GEN[month]
            expected = f"  {label:50s} 1 000.00 ₽"
            self.assertIn(expected, out.getvalue().splitlines())

    def test_footer_has_blank_line_only_when_bonus_exists(self):
        out = io.StringIO()
        with redirect_stdout(out):
            dashboard.print_footer({
                "cashback_date": "2027-01-15",
                "cashback": D("683.63"),
            })
        self.assertEqual(out.getvalue(), "\nБонусный счет 683.63\n")
        out_empty = io.StringIO()
        with redirect_stdout(out_empty):
            dashboard.print_footer({"cashback_date": "", "cashback": D("0")})
        self.assertEqual(out_empty.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
