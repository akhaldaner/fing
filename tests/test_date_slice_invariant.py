"""Согласованность экономической Date и DataAsOfDate (R-DEF-03, VAL-DATE-05)."""

import json
import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dates  # noqa: E402
import entry  # noqa: E402
import monthly_budget  # noqa: E402
import validate  # noqa: E402

VMODEL = {
    "discrepancy_rounding": "0.01",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
    "rare_service_categories": [],
    "food_aliases": ["продукты"],
}
COLS = [
    "id", "date", "sign", "type", "category", "eff_category", "amount",
    "period", "start", "balance", "cashback", "ref", "comment",
]


def jrow(rid, day, amount, bal="", sign="-", eff="Еда", ref="", typ="REG"):
    vals = [
        rid, day, sign, typ, "продукты" if eff != "-" else "зарплата",
        eff, amount, "", "", bal, "", ref, "",
    ]
    return dict(zip(COLS, vals))


def mline(r):
    return "| " + " | ".join(r) + " |"


def validation_errors(rows, model):
    validate.ERRORS.clear()
    validate.WARNINGS.clear()
    validate.validate_journal(rows, model)
    return list(validate.ERRORS)


class DateSliceInvariantTest(unittest.TestCase):
    def tearDown(self):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()

    def test_data_as_of_date_floor_and_explicit_ahead(self):
        rows = [
            jrow("SYN-A", "2027-01-10", "100.00", bal="1000.00"),
            jrow("SYN-B", "2027-01-11", "200.00", bal="800.00"),
            jrow("SYN-CONF", "2027-01-12", "0.00", bal="800.00", sign="+", eff="-", typ="INFO"),
        ]
        m_behind = dict(VMODEL, data_as_of_date="2027-01-10")
        as_of = dates.data_as_of_date(m_behind, rows)
        self.assertEqual(as_of, date(2027, 1, 12))
        self.assertEqual(monthly_budget.life_spent(rows, "2027-01", VMODEL, as_of), Decimal("300"))
        m_ahead = dict(VMODEL, data_as_of_date="2027-01-20")
        self.assertEqual(dates.data_as_of_date(m_ahead, rows), date(2027, 1, 20))

    def test_validator_rejects_unanchored_future_tail_and_accepts_anchored(self):
        anchor = jrow("SYN-A", "2027-01-10", "1000.00", bal="1000.00", sign="+", eff="-", typ="INCOME")
        bad = [anchor, jrow("SYN-B", "2027-01-12", "200.00")]
        self.assertTrue(validation_errors(bad, VMODEL))
        good = [anchor, jrow("SYN-C", "2027-01-12", "200.00", bal="800.00")]
        self.assertEqual(validation_errors(good, VMODEL), [])

    def test_entry_last_journal_date_is_max_economic_date(self):
        r1 = jrow("SYN-1", "2027-01-10", "100.00")
        r2 = jrow("SYN-2", "2027-01-15", "200.00", bal="700.00")
        corr = jrow("SYN-R", "2027-01-10", "100.00", sign="+", ref="SYN-1")
        rows = [mline(list(r1.values())), mline(list(r2.values())), mline(list(corr.values()))]
        self.assertTrue(hasattr(entry, "last_journal_date"))
        self.assertEqual(entry.last_journal_date(rows), date(2027, 1, 15))

    def test_entry_run_passes_max_journal_date_to_dialog(self):
        l1 = entry.build_line(row_id="SYN-1", day="2027-01-10", sign="-", op_type="REG", category="продукты", eff_category="Еда", amount="100.00", balance="1000.00").strip()
        l2 = entry.build_line(row_id="SYN-2", day="2027-01-15", sign="-", op_type="REG", category="продукты", eff_category="Еда", amount="200.00", balance="800.00").strip()
        rc = entry.build_line(row_id="SYN-RC", day="2027-01-10", sign="", op_type="RECLASS", category="продукты→Еда", eff_category="Еда", amount="0.00", ref="SYN-1").strip()
        text = "\n".join(["## 1. JOURNAL", l1, l2, rc])
        seen = {}

        def fake_ask_date(last_date, today, closed_months=()):
            seen["last_date"] = last_date
            return date(2027, 1, 16)

        real_read = Path.read_text
        def fake_read(self_path, *args, **kwargs):
            if self_path.name == "model.json":
                return "{}"
            return text

        with (
            patch.object(Path, "exists", return_value=True),
            patch.object(entry.confirm, "journal_rows", return_value=[l1, l2, rc]),
            patch.object(Path, "read_text", new=fake_read),
            patch.object(entry, "ask_type", return_value="REG"),
            patch.object(entry, "ask_operation_date", side_effect=fake_ask_date),
            patch.object(entry, "ask_category", return_value=("продукты", "COMP_FOOD")),
            patch.object(entry, "ask_amount", return_value=Decimal("50.00")),
            patch.object(entry, "ask_comment", return_value=""),
            patch.object(entry, "append_and_publish", return_value=0),
        ):
            code = entry.run(Path("/tmp/synthetic_entry_root"))
        self.assertEqual(code, 0)
        self.assertEqual(seen["last_date"], date(2027, 1, 15))


if __name__ == "__main__":
    unittest.main()
