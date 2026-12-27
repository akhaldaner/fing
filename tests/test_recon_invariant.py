import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import validate


def row(rid, typ, amount, balance="", sign="+", eff="-", ref=""):
    return {
        "id": rid,
        "date": "2027-01-10",
        "sign": sign,
        "type": typ,
        "category": "test",
        "eff_category": eff,
        "amount": str(amount),
        "period": "",
        "start": "",
        "balance": str(balance),
        "cashback": "",
        "ref": ref,
        "comment": "",
    }


MODEL = {
    "discrepancy_rounding": "0.01",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
}


class ReconInvariantTest(unittest.TestCase):
    def check(self, rows):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.validate_journal(rows, MODEL)
        return list(validate.ERRORS)

    def test_recon_requires_balance_empty_ref_and_dash_effcategory(self):
        base = [row("A-1", "INCOME", "1000.00", "1000.00", "+")]
        cases = [
            base + [row("A-2", "RECON", "100.00", "", "+", "-", "")],
            base + [row("A-2", "RECON", "0.00", "1000.00", "+", "-", "A-1")],
            base + [row("A-2", "RECON", "0.00", "1000.00", "+", "food", "")],
        ]
        self.assertTrue(all(self.check(rows) for rows in cases))

    def test_recon_amount_precision_and_zero_sign(self):
        base = [row("A-1", "INCOME", "1000.00", "1000.00", "+")]
        cases = [
            base + [row("A-2", "RECON", "10.005", "1010.00", "+")],
            base + [row("A-2", "RECON", "0.00", "1000.00", "-")],
        ]
        self.assertTrue(all(self.check(rows) for rows in cases))

    def test_recon_delta_and_sign_must_match_chain_balance(self):
        base = [row("A-1", "INCOME", "1000.00", "1000.00", "+")]
        cases = [
            base + [row("A-2", "RECON", "100.00", "1000.00", "+")],
            base + [row("A-2", "RECON", "100.00", "1100.00", "-")],
        ]
        self.assertTrue(all(self.check(rows) for rows in cases))

    def test_valid_recon_contract(self):
        base = [row("A-1", "INCOME", "1000.00", "1000.00", "+")]
        valid = [
            base + [row("A-2", "RECON", "100.00", "1100.00", "+")],
            base + [row("A-2", "RECON", "100.00", "900.00", "-")],
            base + [row("A-2", "RECON", "0.00", "1000.00", "+")],
        ]
        self.assertEqual([self.check(rows) for rows in valid], [[], [], []])


if __name__ == "__main__":
    unittest.main()
