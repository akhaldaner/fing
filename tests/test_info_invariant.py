import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import validate


def row(rid, typ, amount, balance="", cashback="", sign="+", category="кэшбэк"):
    return {
        "id": rid,
        "date": "2027-01-10",
        "sign": sign,
        "type": typ,
        "category": category,
        "eff_category": "-",
        "amount": str(amount),
        "period": "",
        "start": "",
        "balance": str(balance),
        "cashback": str(cashback),
        "ref": "",
        "comment": "",
    }


MODEL = {
    "discrepancy_rounding": "0.01",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
}


class InfoInvariantTest(unittest.TestCase):
    def check(self, rows):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.validate_journal(rows, MODEL)
        return list(validate.ERRORS)

    def test_bonus_info_cannot_change_cash_or_anchor_balance(self):
        base = [row("A-1", "REG", "100.00", "900.00", "50.00", "-")]
        cases = [
            base + [row("A-2", "INFO", "100.00", "1000.00", "200.00")],
            base + [row("A-2", "INFO", "0.00", "899.00", "200.00")],
            [row("A-1", "INFO", "0.00", "900.00", "200.00")],
        ]
        bad = [i for i, rows in enumerate(cases) if not self.check(rows)]
        self.assertEqual(bad, [])

    def test_bonus_info_requires_finite_nonnegative_cashback_snapshot(self):
        base = [row("A-1", "REG", "100.00", "900.00", "50.00", "-")]
        bad = []
        for raw in ("", "abc", "-1", "NaN", "Infinity"):
            rows = base + [row("A-2", "INFO", "0.00", "", raw)]
            if not self.check(rows):
                bad.append(raw)
        self.assertEqual(bad, [])

    def test_valid_info_forms_and_technical_confirmation(self):
        base = [row("A-1", "REG", "100.00", "900.00", "50.00", "-")]
        valid = [
            base + [row("A-2", "INFO", "0.00", "900.00", "0.00")],
            base + [row("A-2", "INFO", "0.00", "", "123.45", "-")],
            base
            + [row("A-2", "INFO", "0.00", "900.00", "", "+", "balance_confirmation")],
        ]
        self.assertEqual([self.check(rows) for rows in valid], [[], [], []])

    def test_technical_confirmation_needs_zero_amount_and_balance(self):
        base = [row("A-1", "REG", "100.00", "900.00", "50.00", "-")]
        bad = [
            base
            + [row("A-2", "INFO", "10.00", "900.00", "", "+", "balance_confirmation")],
            base + [row("A-2", "INFO", "0.00", "", "", "+", "balance_confirmation")],
        ]
        self.assertTrue(all(self.check(rows) for rows in bad))


if __name__ == "__main__":
    unittest.main()
