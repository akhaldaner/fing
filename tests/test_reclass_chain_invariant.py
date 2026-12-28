"""Совместимость RECLASS с денежными цепочками и повторный RECLASS (spec:error-corrections)."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import correct  # noqa: E402
import dates  # noqa: E402
import entry  # noqa: E402
import problem_solver  # noqa: E402
import rollover  # noqa: E402
import validate  # noqa: E402

MODEL = {
    "discrepancy_rounding": "0.01",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
    "rare_service_categories": [],
    "food_aliases": ["продукты"],
    "household_aliases": [],
    "health_aliases": ["аптека"],
    "care_aliases": [],
}


def line(rid, eff="Еда", cat="продукты", amount="100.00", bal="900.00"):
    return entry.build_line(
        row_id=rid, day="2027-01-10", sign="-", op_type="REG",
        category=cat, eff_category=eff, amount=amount, balance=bal,
    ).strip()


def dicts(lines):
    cols = [
        "id", "date", "sign", "type", "category", "eff_category", "amount",
        "period", "start", "balance", "cashback", "ref", "comment",
    ]
    return [dict(zip(cols, confirm.fields(x))) for x in lines]


def run_dialog(fn, rows, answers, choices):
    captured = []

    def fake_publish(_root, _src, lines, old_rows, new_lines):
        captured.extend(new_lines)
        return 0

    with (
        patch.object(correct, "_load", return_value=(Path("/tmp/synthetic_user_data.md"), (rows, list(rows)))),
        patch.object(correct, "_publish", side_effect=fake_publish),
        patch("builtins.input", side_effect=answers),
        patch.object(correct.cli, "choose", side_effect=choices),
    ):
        code = fn(ROOT)
    return code, captured


class ReclassChainInvariantTest(unittest.TestCase):
    def tearDown(self):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()

    def test_reclass_does_not_block_fix_candidates(self):
        orig = line("SYN-O")
        rc = correct.reclass_line(confirm.fields(orig), "SYN-RC", "Хозяйство").strip()
        self.assertFalse(correct.has_correction([orig, rc], "SYN-O"))
        self.assertEqual([c[0] for c in correct.fix_candidates([orig, rc])], ["SYN-O"])

    def test_reclass_then_amount_fix_keeps_category_and_cash(self):
        orig = line("SYN-O")
        rc = correct.reclass_line(confirm.fields(orig), "SYN-RC", "Хозяйство").strip()
        code, added = run_dialog(correct.run_fix, [orig, rc], ["з", "SYN-O", "120.00"], [0])
        self.assertEqual(code, 0)
        rows = [orig, rc] + [x.strip() for x in added]
        validate.ERRORS.clear()
        validate.validate_journal(dicts(rows), MODEL)
        self.assertEqual(validate.ERRORS, [])
        fact, _ = rollover.month_fact(dicts(rows), MODEL, 2027, 1)
        self.assertEqual(fact["COMP_HOUSEHOLD"], Decimal("120.00"))
        self.assertEqual(fact["COMP_FOOD"], Decimal("0"))
        self.assertEqual(dates.effective_balance(dicts(rows)), Decimal("880.00"))

    def test_amount_fix_then_reclass_keeps_cash_and_moves_fact(self):
        orig = line("SYN-O")
        r1 = correct.reverse_line(confirm.fields(orig), "SYN-R1").strip()
        n1 = correct.corrected_line(confirm.fields(orig), "SYN-N1", "120.00").strip()
        code, added = run_dialog(correct.run_reclass, [orig, r1, n1], ["SYN-O"], [1])
        self.assertEqual(code, 0)
        self.assertEqual(len(added), 1)
        rows = [orig, r1, n1] + [x.strip() for x in added]
        cols = [confirm.fields(added[0])[i] for i in (3, 11)]
        self.assertEqual(cols, ["RECLASS", "SYN-O"])
        validate.ERRORS.clear()
        validate.validate_journal(dicts(rows), MODEL)
        self.assertEqual(validate.ERRORS, [])
        fact, _ = rollover.month_fact(dicts(rows), MODEL, 2027, 1)
        self.assertEqual(fact["COMP_HOUSEHOLD"], Decimal("120.00"))
        self.assertEqual(fact["COMP_FOOD"], Decimal("0"))
        self.assertEqual(dates.effective_balance(dicts(rows)), Decimal("880.00"))

    def test_second_reclass_wins_and_same_eff_refused(self):
        orig = line("SYN-O")
        rc1 = correct.reclass_line(confirm.fields(orig), "SYN-RC1", "Хозяйство").strip()
        code, added = run_dialog(correct.run_reclass, [orig, rc1], ["SYN-O"], [2])
        self.assertEqual(code, 0)
        self.assertEqual(len(added), 1)
        rows = [orig, rc1] + [x.strip() for x in added]
        fact, _ = rollover.month_fact(dicts(rows), MODEL, 2027, 1)
        self.assertEqual(fact["COMP_HEALTH"], Decimal("100.00"))
        self.assertEqual(fact["COMP_HOUSEHOLD"], Decimal("0"))
        code_same, added_same = run_dialog(correct.run_reclass, rows, ["SYN-O"], [2])
        self.assertEqual(code_same, 1)
        self.assertEqual(added_same, [])

    def test_reclass_by_leaf_id_targets_root_and_reversal_refused(self):
        orig = line("SYN-O")
        r1 = correct.reverse_line(confirm.fields(orig), "SYN-R1").strip()
        n1 = correct.corrected_line(confirm.fields(orig), "SYN-N1", "120.00").strip()
        rows = [orig, r1, n1]
        code, added = run_dialog(correct.run_reclass, rows, ["SYN-N1"], [1])
        self.assertEqual(code, 0)
        self.assertEqual(confirm.fields(added[0])[11], "SYN-O")
        code_rev, added_rev = run_dialog(correct.run_reclass, rows, ["SYN-R1"], [1])
        self.assertEqual(code_rev, 1)
        self.assertEqual(added_rev, [])

    def test_reclass_survives_problem_solver_pair(self):
        orig = line("SYN-O")
        orig_cells = confirm.fields(orig)
        rc = correct.reclass_line(orig_cells, "SYN-RC", "Хозяйство").strip()
        lines = [orig, rc]
        ctx = problem_solver.cash_context(Decimal("900"), Decimal("880"), lines)
        plan = problem_solver.plan_amount_correction(ctx, orig_cells, "120.00")
        self.assertIsNotNone(plan)
        added = [x.strip() for x in plan["journal"]]
        dicts_rows = dicts([orig, rc] + added)
        fact, _ = rollover.month_fact(dicts_rows, MODEL, 2027, 1)
        self.assertEqual(fact["COMP_HOUSEHOLD"], Decimal("120.00"))
        self.assertEqual(fact["COMP_FOOD"], Decimal("0"))
        self.assertEqual(dates.effective_balance(dicts_rows), Decimal("880.00"))


if __name__ == "__main__":
    unittest.main()
