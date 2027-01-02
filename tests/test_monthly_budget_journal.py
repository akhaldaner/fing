"""Проверки чтения фактического расхода месяца из журнала."""

import importlib
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def subject():
    return importlib.import_module("monthly_budget")


def row(rid, day, kind, amount, sign="-", ref="", category="продукты", period=""):
    return {
        "id": rid,
        "date": day,
        "type": kind,
        "amount": amount,
        "sign": sign,
        "ref": ref,
        "category": category,
        "eff_category": "",
        "period": period,
        "comment": "",
        "balance": "",
    }


def model():
    return {
        "rare_service_categories": ["сервис_не_жизнь"],
    }


class MonthlyLifeSpendTest(unittest.TestCase):
    def test_stock_and_rare_spend_full_amount_without_amortization(self):
        m = subject()
        journal = [
            row("SYN-1", "2027-01-05", "STOCK", "3100", period="31d"),
            row("SYN-2", "2027-01-06", "RARE", "1200", period="12m"),
            row("SYN-3", "2027-01-07", "REG", "300"),
        ]
        got = m.life_spent(journal, "2027-01", model(), date(2027, 1, 31))
        self.assertEqual(got, Decimal("4600"))

    def test_type_sign_and_date_filter_for_envelope(self):
        m = subject()
        journal = [
            row("SYN-1", "2026-12-31", "REG", "100"),
            row("SYN-2", "2027-01-10", "REG", "200"),
            row("SYN-3", "2027-01-10", "ONEOFF", "300"),
            row("SYN-4", "2027-01-10", "ESSENT", "400"),
            row("SYN-5", "2027-01-10", "RARE", "500", category="сервис_не_жизнь"),
            row("SYN-6", "2027-01-11", "ONEOFF", "600"),
            row("SYN-8", "2027-01-12", "ONEOFF", "700", sign="+"),
            row("SYN-9", "2027-01-13", "DEBT", "800"),
            row("SYN-7", "2027-02-01", "ONEOFF", "900"),
        ]
        got = m.life_spent(journal, "2027-01", model(), date(2027, 1, 31))
        self.assertEqual(got, Decimal("1100"))

    def test_reverse_new_chain_is_counted_once_at_effective_amount(self):
        m = subject()
        journal = [
            row("SYN-1", "2027-01-05", "REG", "500"),
            row("SYN-2", "2027-01-05", "REG", "500", sign="+", ref="SYN-1"),
            row("SYN-3", "2027-01-05", "REG", "250", ref="SYN-1"),
            row("SYN-4", "2027-01-06", "STOCK", "100"),
        ]
        got = m.life_spent(journal, "2027-01", model(), date(2027, 1, 31))
        self.assertEqual(got, Decimal("350"))

    def test_correction_after_report_date_does_not_change_earlier_spend(self):
        m = subject()
        journal = [
            row("SYN-1", "2027-01-10", "REG", "500"),
            row("SYN-2", "2027-01-20", "REG", "500", sign="+", ref="SYN-1"),
        ]
        got = m.life_spent(journal, "2027-01", model(), date(2027, 1, 15))
        self.assertEqual(got, Decimal("500"))


if __name__ == "__main__":
    unittest.main()
