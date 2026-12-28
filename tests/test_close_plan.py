"""План закрытия месяца [spec:monthly-rollover]: очередь со стопом, идемпотентность,
дельта нормы, отказ до записи. Синтетика; живые data/ не трогаются
[D-014 (песочница)].
"""

import sys
import unittest
from calendar import monthrange
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import rollover  # noqa: E402

AS_OF = date(2026, 12, 6)


def model(months, food="100", household="0"):
    return {
        "lnorm_completed_full_months": months,
        "l_norm_food": food,
        "l_norm_household": household,
        "l_norm_health": "0",
        "l_norm_care": "0",
        "food_aliases": [],
        "household_aliases": [],
        "health_aliases": [],
        "care_aliases": [],
        "rare_service_categories": [],
    }


def reg(ym, amount, eff="Еда"):
    return {
        "id": f"SYN-REG-{ym}-{eff}",
        "date": f"{ym}-10",
        "sign": "-",
        "type": "REG",
        "category": "syn",
        "eff_category": eff,
        "amount": amount,
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def anchor(ym):
    """Остаток на последний день месяца - месяц признан подтвержденным."""
    y, m = (int(part) for part in ym.split("-"))
    last = date(y, m, monthrange(y, m)[1])
    return {
        "id": f"SYN-CONF-{ym}",
        "date": last.isoformat(),
        "sign": "+",
        "type": "INFO",
        "category": "balance_confirmation",
        "eff_category": "-",
        "amount": "0.00",
        "period": "",
        "start": "",
        "balance": "1000.00",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def three_months():
    return [
        reg("2026-09", "100.00"),
        anchor("2026-09"),
        reg("2026-10", "100.00"),
        anchor("2026-10"),
        reg("2026-11", "100.00"),
        anchor("2026-11"),
    ]


class ClosePlanTest(unittest.TestCase):
    def test_third_month_gives_calibrated(self):
        plan = rollover.close_plan(three_months(), [], model("2026-09,2026-10"), AS_OF)
        self.assertEqual(plan.stop, [])
        self.assertEqual([c.ym for c in plan.closures], ["2026-11"])
        self.assertEqual(plan.closures[0].status, "calibrated")
        self.assertEqual(plan.months, ["2026-09", "2026-10", "2026-11"])
        self.assertEqual(plan.calibration.l_norm["COMP_FOOD"], Decimal("100"))

    def test_incomplete_month_stops_queue(self):
        """Октябрь без подтверждения: ноябрь полный, но ждет очереди."""
        journal = [
            reg("2026-09", "100.00"),
            anchor("2026-09"),
            reg("2026-10", "100.00"),
            reg("2026-11", "100.00"),
            anchor("2026-11"),
        ]
        plan = rollover.close_plan(journal, [], model("2026-09"), AS_OF)
        self.assertEqual(plan.closures, [])
        self.assertEqual(plan.months, ["2026-09"])
        self.assertTrue(plan.stop)
        self.assertIn("2026-10", plan.stop[0])

    def test_repeat_run_closes_nothing(self):
        plan = rollover.close_plan(
            three_months(), [], model("2026-09,2026-10,2026-11"), AS_OF
        )
        self.assertEqual(plan.closures, [])
        self.assertEqual(plan.stop, [])
        self.assertEqual(len(plan.months), 3)

    def test_open_high_blocks(self):
        high = [
            {
                "id": "D-001",
                "severity": "HIGH",
                "status": "OPEN",
                "event": "расхождение кассы",
            }
        ]
        plan = rollover.close_plan(
            three_months(), high, model("2026-09,2026-10"), AS_OF
        )
        self.assertEqual(plan.closures, [])
        self.assertTrue(any("D-001" in r for r in plan.stop))

    def test_delta_is_norm_minus_fact(self):
        journal = [
            anchor("2026-09"),
            anchor("2026-10"),
            reg("2026-11", "5154.00", eff="Хозяйство"),
            anchor("2026-11"),
        ]
        plan = rollover.close_plan(
            journal, [], model("2026-09,2026-10", household="2227"), AS_OF
        )
        self.assertEqual(plan.closures[0].delta["COMP_HOUSEHOLD"], Decimal("-2927"))

    def test_inputs_unchanged(self):
        journal = three_months()
        m = model("2026-09,2026-10")
        journal_snapshot = [dict(r) for r in journal]
        model_snapshot = dict(m)
        rollover.close_plan(journal, [], m, AS_OF)
        self.assertEqual(journal, journal_snapshot)
        self.assertEqual(m, model_snapshot)

    def test_gap_in_closed_list_stops(self):
        plan = rollover.close_plan(three_months(), [], model("2026-09,2026-11"), AS_OF)
        self.assertEqual(plan.closures, [])
        self.assertTrue(plan.stop)
        self.assertIn("2026-10", plan.stop[0])

    def test_empty_journal_empty_plan(self):
        plan = rollover.close_plan([], [], model(""), AS_OF)
        self.assertEqual(plan.closures, [])
        self.assertEqual(plan.stop, [])
        self.assertEqual(plan.months, [])


if __name__ == "__main__":
    unittest.main()
