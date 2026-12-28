"""Стойкость тестов денежного ядра: границы равенства, приоритеты и защитные условия.

Модульные проверки на синтетике без обращения к живым данным. Каждый тест
проверяет норму спеки, ранее не пойманную мутационными пробами.
"""

import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import consumption  # noqa: E402
import dashboard  # noqa: E402
import emergency  # noqa: E402
import forecast  # noqa: E402


def _row(rid, typ, sign, amount, ref="", day="2027-01-10"):
    return {
        "id": rid,
        "type": typ,
        "sign": sign,
        "amount": str(amount),
        "ref": ref,
        "date": day,
        "eff_category": "",
    }


class MoneyBoundaryStrengthTest(unittest.TestCase):
    def test_residual_equal_tolerance_passes_and_above_fails(self):
        row = {
            "early_income": Decimal("0"),
            "regular_income": Decimal("0"),
            "scheduled_outflows": Decimal("-50"),
            "deferred_outflows": Decimal("0"),
            "living_need": Decimal("10"),
            "cash_close": Decimal("39.99"),
            "day_min": Decimal("39.99"),
        }
        res_c, res_w, passed = forecast.arithmetic_check([row], Decimal("100"), Decimal("0.01"))
        self.assertEqual(res_c, Decimal("0.01"))
        self.assertEqual(res_w, Decimal("0.00"))
        self.assertTrue(passed)

        row_bad = dict(row, cash_close=Decimal("39.98"))
        _, _, passed_bad = forecast.arithmetic_check([row_bad], Decimal("100"), Decimal("0.01"))
        self.assertFalse(passed_bad)

    def test_emergency_cap_equal_survival_floor_is_ok(self):
        records = emergency.emergency_caps(
            {}, date(2027, 1, 10), date(2027, 1, 10), Decimal("150"),
            lambda day: Decimal("200"), Decimal("0"), Decimal("150"), Decimal("0.0001"),
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["daily_cap_exact"], Decimal("150"))
        self.assertEqual(records[0]["status"], "OK")

    def test_correction_excluded_ids_keeps_non_reversal_pairs(self):
        same_sign = [
            _row("A1", "ESSENT", "-", "100.00"),
            _row("A2", "ESSENT", "-", "100.00", ref="A1"),
        ]
        self.assertEqual(consumption.correction_excluded_ids(same_sign), set())

        diff_type = [
            _row("B1", "ESSENT", "-", "100.00"),
            _row("B2", "REG", "+", "100.00", ref="B1"),
        ]
        self.assertEqual(consumption.correction_excluded_ids(diff_type), set())

        forward_ref = [
            _row("C1", "ESSENT", "+", "100.00", ref="C2"),
            _row("C2", "ESSENT", "-", "100.00"),
        ]
        self.assertEqual(consumption.correction_excluded_ids(forward_ref), set())

    def test_chain_root_id_non_money_row_returns_own_id(self):
        orig = _row("J1", "REG", "-", "100.00")
        reclass = {
            "id": "R1", "type": "RECLASS", "sign": "", "amount": "0",
            "ref": "J1", "date": "2027-01-11", "eff_category": "Еда",
        }
        by_id = {"J1": orig, "R1": reclass}
        self.assertEqual(consumption.chain_root_id(reclass, by_id), "R1")

    def test_monthly_cheaper_pair_gives_zero_overrun_and_nonnegative_sources(self):
        month = "2027-01"
        as_of = date(2027, 1, 15)
        budget = {
            "id": "B-2027-01", "type": "BUDGET", "sign": "", "amount": "5000.00",
            "balance": "", "start": month, "date": "2027-01-05", "ref": "",
            "eff_category": "", "period": "", "comment": "",
        }
        paid = _row("P1", "ESSENT", "-", "60.00", day="2027-01-10")
        cal = [{
            "date": "2027-01-10", "event": "syn", "type": "ESSENT",
            "amount": "100.00", "lifecycle": "CONSUMED", "journal_ref": "P1",
        }]
        model = {"l_norm_food": "1000", "l_norm_household": "0", "l_norm_health": "0", "l_norm_care": "0"}
        m = dashboard.build_monthly_dashboard(
            [budget, paid], model, Decimal("0"), as_of, Decimal("10000"),
            {}, Decimal("1000"), lambda day: Decimal("0"), as_of, calendar_rows=cal,
        )
        self.assertEqual(m["obl_paid"], Decimal("60.00"))
        self.assertEqual(m["obl_plan_done"], Decimal("100.00"))
        self.assertEqual(m["obl_overrun"], Decimal("0"))
        self.assertEqual(m["obl_from_extra"], Decimal("0"))
        self.assertEqual(m["obl_from_pillow"], Decimal("0"))

    def test_first_failed_gate_all_pairs_follow_spec_order(self):
        cases = [
            ({"debt_freshness": "STALE"}, False, False, [], "HG-01"),
            ({"balance_scope": "UNKNOWN"}, False, False, [], "HG-02"),
            ({}, False, False, [{"Severity": "HIGH", "Status": "OPEN"}], "HG-03"),
            ({}, True, False, [], "HG-04"),
            ({}, False, True, [], "HG-05"),
        ]
        clean = {"debt_freshness": "FRESH", "balance_scope": "ALL"}
        for i in range(len(cases)):
            for j in range(i + 1, len(cases)):
                model = dict(clean)
                model.update(cases[i][0])
                model.update(cases[j][0])
                inc = cases[i][1] or cases[j][1]
                em = cases[i][2] or cases[j][2]
                od = cases[i][3] or cases[j][3]
                self.assertEqual(
                    dashboard.first_failed_gate(model, em, inc, od),
                    cases[i][4],
                    msg=f"pair {cases[i][4]} and {cases[j][4]}",
                )

    def test_monthly_obligations_excludes_oneoff(self):
        events = [
            {"date": "2027-02-05", "type": "ESSENT", "amount": "100.00"},
            {"date": "2027-02-10", "type": "DEBT", "amount": "200.00"},
            {"date": "2027-02-12", "type": "ONEOFF", "amount": "999.00"},
            {"date": "2027-03-05", "type": "ESSENT", "amount": "555.00"},
        ]
        self.assertEqual(dashboard.monthly_obligations(events, (2027, 2)), Decimal("300.00"))

    def test_current_floor_counts_early_income_before_scheduled(self):
        by_date = {
            "2027-01-10": [
                {"type": "INCOME", "amount": "500.00", "flag": "income_timing=EARLY_CONFIRMED"},
                {"type": "ESSENT", "amount": "300.00", "flag": ""},
            ]
        }
        floor = emergency.current_floor(
            by_date, date(2027, 1, 10), date(2027, 1, 10), Decimal("1000"),
        )
        self.assertEqual(floor, Decimal("1200"))


    def test_prepay_plan_amount_never_exceeds_exact_counter(self):
        counter = Decimal("100.005")
        loans = [
            {"name": "SYN", "no": "1", "status": "ACTIVE", "balance": "1000.00", "rate": "0"},
        ]
        steps = dashboard.prepay_plan(counter, loans, date(2027, 1, 15), date(2027, 1, 15))
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["amount"], counter)
        self.assertLessEqual(steps[0]["amount"], counter)

    def test_prepay_plan_keeps_exact_interest_and_remainder_across_loans(self):
        interest = Decimal("100") * (Decimal("10") / Decimal("100")) / Decimal("365")
        expected_payoff = Decimal("100") + interest
        counter = expected_payoff + Decimal("50.005")
        loans = [
            {"name": "SYN1", "no": "1", "status": "ACTIVE", "balance": "100.00", "rate": "10"},
            {"name": "SYN2", "no": "2", "status": "ACTIVE", "balance": "100.00", "rate": "10"},
        ]
        steps = dashboard.prepay_plan(
            counter, loans, date(2027, 1, 15), date(2027, 1, 14),
        )
        self.assertEqual(len(steps), 2)
        self.assertTrue(steps[0]["full_close"])
        self.assertEqual(steps[0]["amount"], expected_payoff)
        self.assertFalse(steps[1]["full_close"])
        self.assertEqual(steps[1]["amount"], Decimal("50.005"))
        self.assertEqual(sum(s["amount"] for s in steps), counter)


if __name__ == "__main__":
    unittest.main()
