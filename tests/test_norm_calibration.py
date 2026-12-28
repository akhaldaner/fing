"""Калибровка нормы spec:lnorm-update: среднее последних трех полных месяцев,
low-confidence из MODEL, outlier-пометки без исключения месяца.
Синтетика; живые data/ не трогаются [D-014 (песочница)].
"""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import rollover  # noqa: E402


def model(months, food="100"):
    return {
        "lnorm_completed_full_months": months,
        "l_norm_food": food,
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "food_aliases": [],
        "household_aliases": [],
        "health_aliases": [],
        "care_aliases": [],
        "rare_service_categories": [],
    }


def reg(ym, amount):
    return {
        "id": f"SYN-{ym}",
        "date": f"{ym}-10",
        "sign": "-",
        "type": "REG",
        "category": "synfood",
        "eff_category": "Еда",
        "amount": amount,
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def care(ym, amount):
    return {
        "id": f"SYN-CARE-{ym}",
        "date": f"{ym}-10",
        "sign": "-",
        "type": "REG",
        "category": "syncare",
        "eff_category": "Уход",
        "amount": amount,
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


class CalibratedNormTest(unittest.TestCase):
    def test_three_months_mean(self):
        journal = [
            reg("2026-09", "100.00"),
            reg("2026-10", "100.00"),
            reg("2026-11", "100.00"),
        ]
        got = rollover.calibrated_norm(journal, model("2026-09,2026-10,2026-11"))
        self.assertEqual(got.status, "calibrated")
        self.assertEqual(got.l_norm["COMP_FOOD"], Decimal("100"))
        self.assertEqual(got.outliers, [])

    def test_outlier_enters_mean(self):
        journal = [
            reg("2026-09", "100.00"),
            reg("2026-10", "100.00"),
            reg("2026-11", "175.00"),
        ]
        got = rollover.calibrated_norm(journal, model("2026-09,2026-10,2026-11"))
        self.assertEqual(got.l_norm["COMP_FOOD"], Decimal("125"))
        self.assertEqual([d.month for d in got.outliers], ["2026-11"])
        self.assertEqual(got.outliers[0].component, "COMP_FOOD")
        self.assertEqual(got.outliers[0].fact, Decimal("175"))
        self.assertEqual(got.outliers[0].norm, Decimal("125"))

    def test_low_confidence_uses_model(self):
        journal = [reg("2026-11", "100.00")]
        got = rollover.calibrated_norm(journal, model("2026-11", food="100"))
        self.assertEqual(got.status, "low-confidence")
        self.assertEqual(got.l_norm["COMP_FOOD"], Decimal("100"))
        self.assertEqual(got.outliers, [])
        self.assertEqual(got.warnings, [])

    def test_low_confidence_warning_over_40(self):
        journal = [reg("2026-11", "150.00")]
        got = rollover.calibrated_norm(journal, model("2026-11", food="100"))
        self.assertEqual([d.month for d in got.warnings], ["2026-11"])
        self.assertEqual(got.warnings[0].component, "COMP_FOOD")
        self.assertEqual(got.l_norm["COMP_FOOD"], Decimal("100"))

    def test_no_closed_months_no_warning(self):
        got = rollover.calibrated_norm([], model("", food="100"))
        self.assertEqual(got.status, "low-confidence")
        self.assertEqual(got.warnings, [])

    def test_zero_norm_low_confidence_warns(self):
        journal = [reg("2026-11", "10.00")]
        got = rollover.calibrated_norm(journal, model("2026-11", food="0"))
        self.assertEqual([d.month for d in got.warnings], ["2026-11"])
        self.assertEqual(got.warnings[0].norm, Decimal("0"))

    def test_two_components_both_reported(self):
        """Отклонились две корзины - записи две, а не одна на месяц."""
        journal = [
            reg("2026-09", "100.00"),
            reg("2026-10", "100.00"),
            reg("2026-11", "175.00"),
            care("2026-09", "100.00"),
            care("2026-10", "100.00"),
            care("2026-11", "175.00"),
        ]
        m = model("2026-09,2026-10,2026-11")
        m["l_norm_care"] = "100"
        got = rollover.calibrated_norm(journal, m)
        self.assertEqual(
            [(d.month, d.component) for d in got.outliers],
            [("2026-11", "COMP_FOOD"), ("2026-11", "COMP_CARE")],
        )


if __name__ == "__main__":
    unittest.main()
