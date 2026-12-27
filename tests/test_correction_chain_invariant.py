"""Инварианты цепочек корректировок: касса и расход не расходятся [D-021 (цепочке корректировок)]."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import consumption  # noqa: E402
import correct  # noqa: E402
import dates  # noqa: E402
import monthly_budget  # noqa: E402
import messages  # noqa: E402
import problem_solver  # noqa: E402
import rollover  # noqa: E402
import validate  # noqa: E402

MODEL = {
    "discrepancy_rounding": "0.01",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
    "rare_service_categories": [],
}
FACT_MODEL = dict(
    MODEL,
    food_aliases=["продукты"],
    household_aliases=[],
    health_aliases=[],
    care_aliases=[],
)
COLS = [
    "id", "date", "sign", "type", "category", "eff_category", "amount",
    "period", "start", "balance", "cashback", "ref", "comment",
]


def cells(rid, sign="-", typ="REG", amount="100.00", bal="", ref="", eff="Еда"):
    return [rid, "2027-01-10", sign, typ, "продукты", eff, amount, "", "", bal, "", ref, ""]


def mline(row):
    return "| " + " | ".join(row) + " |"


def as_dicts(rows):
    return [dict(zip(COLS, r)) for r in rows]


def base_rows():
    return [
        cells("SYN-INC", sign="+", typ="INCOME", amount="1000.00", bal="1000.00", eff="-"),
        cells("SYN-O", amount="100.00", bal="900.00"),
    ]


def validation_errors(rows):
    validate.ERRORS.clear()
    validate.WARNINGS.clear()
    validate.validate_journal(as_dicts(rows), MODEL)
    return list(validate.ERRORS)


class CorrectionChainInvariantTest(unittest.TestCase):
    def tearDown(self):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()

    def test_partial_reverse_cannot_erase_target(self):
        partial = cells("SYN-P", sign="+", amount="30.00", ref="SYN-O")
        rows = base_rows() + [partial]
        self.assertTrue(validation_errors(rows))
        dicts = as_dicts(rows)
        self.assertEqual(consumption.correction_excluded_ids(dicts), set())
        self.assertEqual(monthly_budget.life_spent(dicts, "2027-01", FACT_MODEL, "2027-01-31"), Decimal("70"))

    def test_branching_replacements_and_reversals_rejected(self):
        orig = cells("SYN-O")
        r1 = confirm.fields(correct.reverse_line(orig, "SYN-R1"))
        n1 = confirm.fields(correct.corrected_line(orig, "SYN-N1", "120.00"))
        n2 = confirm.fields(correct.corrected_line(orig, "SYN-N2", "130.00"))
        self.assertTrue(validation_errors(base_rows() + [r1, n1, n2]))
        r2 = confirm.fields(correct.reverse_line(orig, "SYN-R2"))
        self.assertTrue(validation_errors(base_rows() + [r1, n1, r2, n2]))

    def test_income_plus_without_ref_is_not_excluded(self):
        rows = [cells("SYN-I", sign="+", typ="INCOME", amount="500.00", eff="-"), cells("SYN-O")]
        self.assertEqual(consumption.correction_excluded_ids(as_dicts(rows)), set())

    def test_problem_solver_rejects_already_fixed_and_correction_rows(self):
        orig = cells("SYN-O")
        r1 = confirm.fields(correct.reverse_line(orig, "SYN-R1"))
        n1 = confirm.fields(correct.corrected_line(orig, "SYN-N1", "120.00"))
        lines = [mline(r) for r in base_rows() + [r1, n1]]
        ctx = problem_solver.cash_context(Decimal("880"), Decimal("870"), lines)
        self.assertIsNone(problem_solver.plan_amount_correction(ctx, orig, "110.00"))
        self.assertIsNone(problem_solver.plan_amount_correction(ctx, n1, "130.00"))

    def test_linear_two_step_chain_agrees_with_cash(self):
        orig = cells("SYN-O")
        r1 = confirm.fields(correct.reverse_line(orig, "SYN-R1"))
        n1 = confirm.fields(correct.corrected_line(orig, "SYN-N1", "120.00"))
        r2 = confirm.fields(correct.reverse_line(n1, "SYN-R2"))
        n2 = confirm.fields(correct.corrected_line(n1, "SYN-N2", "130.00"))
        rows = base_rows() + [r1, n1, r2, n2]
        self.assertEqual(validation_errors(rows), [])
        dicts = as_dicts(rows)
        self.assertEqual(dates.effective_balance(dicts), Decimal("870.00"))
        self.assertEqual(rollover.month_fact(dicts, FACT_MODEL, 2027, 1)[0]["COMP_FOOD"], Decimal("130"))
        self.assertEqual(monthly_budget.life_spent(dicts, "2027-01", FACT_MODEL, "2027-01-31"), Decimal("130"))

    def test_two_step_chain_keeps_calendar_journal_link(self):
        orig = cells("SYN-O", typ="ESSENT", eff="-")
        inc = cells("SYN-INC", sign="+", typ="INCOME", amount="1000.00", bal="1000.00", eff="-")
        r1 = confirm.fields(correct.reverse_line(orig, "SYN-R1"))
        n1 = confirm.fields(correct.corrected_line(orig, "SYN-N1", "120.00"))
        r2 = confirm.fields(correct.reverse_line(n1, "SYN-R2"))
        n2 = confirm.fields(correct.corrected_line(n1, "SYN-N2", "130.00"))
        dicts = as_dicts([inc, orig, r1, n1, r2, n2])
        cal = [{
            "type": "ESSENT", "lifecycle": "CONSUMED", "date": "2027-01-10",
            "journal_ref": "SYN-O", "amount": "120.00",
        }]
        paid = monthly_budget.obligation_plan_fact(dicts, cal, "2027-01", "2027-01-31")
        self.assertEqual(paid, {"plan_done": Decimal("120.00"), "obl_paid": Decimal("130.00")})
        reserve = monthly_budget.unverified_consumed_reserve(dicts, cal, "2027-01-31")
        self.assertEqual(reserve, {"total": Decimal("0"), "by_month": {}})

    def test_cash_dialog_refuses_repeated_fix_by_typed_id(self):
        orig = cells("SYN-O")
        r1 = confirm.fields(correct.reverse_line(orig, "SYN-R1"))
        n1 = confirm.fields(correct.corrected_line(orig, "SYN-N1", "120.00"))
        lines = [mline(r) for r in base_rows() + [r1, n1]]
        ctx = problem_solver.cash_context(Decimal("880"), Decimal("870"), lines)
        out = io.StringIO()
        with (
            patch.object(problem_solver.cli, "choose", side_effect=["amount", None]),
            patch("builtins.input", side_effect=["SYN-O", "110.00"]) as ask,
            patch.object(problem_solver, "run_plan", return_value=0),
            redirect_stdout(out),
        ):
            code = problem_solver._run_cash_dialog(ROOT, ctx)
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn(messages.CORRECT_ALREADY_FIXED.format(rid="SYN-O"), text)
        self.assertEqual(ask.call_count, 1)


if __name__ == "__main__":
    unittest.main()
