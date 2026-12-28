"""Отмена потребления требует Ref [R-JOURNAL-03]: без ссылки два ридера
журнала дают разный факт месяца. Возврат дохода - тип INCOME [spec:journal-types].
Синтетика; живые data/ не трогаются [D-014 (песочница)].
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import consumption  # noqa: E402
import rollover  # noqa: E402
import validate  # noqa: E402

MODEL = {
    "l_norm_food": "10000",
    "l_norm_household": "0",
    "l_norm_health": "0",
    "l_norm_care": "0",
    "food_aliases": ["synfood"],
    "household_aliases": [],
    "health_aliases": [],
    "care_aliases": [],
    "rare_service_categories": [],
}


def jrow(rid, sign, amount, typ="REG", ref=""):
    """Строка журнала-минимум для проверок отмены."""
    return {
        "id": rid,
        "date": "2026-11-10",
        "sign": sign,
        "type": typ,
        "category": "synfood",
        "eff_category": "Еда",
        "amount": amount,
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": ref,
        "comment": "",
    }


class CancelRequiresRefTest(unittest.TestCase):
    """'+' у REG/STOCK/RARE без Ref - ошибка; у INCOME/INFO - законно."""

    def _problems(self, rows):
        return validate.correction_errors(rows, {r["id"] for r in rows})

    def test_plus_reg_without_ref_rejected(self):
        rows = [jrow("S1", "-", "100.00"), jrow("S2", "+", "100.00")]
        self.assertTrue(any("Ref" in p for p in self._problems(rows)))

    def test_plus_stock_without_ref_rejected(self):
        rows = [
            jrow("S1", "-", "100.00", typ="STOCK"),
            jrow("S2", "+", "100.00", typ="STOCK"),
        ]
        self.assertTrue(any("Ref" in p for p in self._problems(rows)))

    def test_plus_rare_without_ref_rejected(self):
        rows = [
            jrow("S1", "-", "100.00", typ="RARE"),
            jrow("S2", "+", "100.00", typ="RARE"),
        ]
        self.assertTrue(any("Ref" in p for p in self._problems(rows)))

    def test_plus_reg_with_ref_passes(self):
        rows = [jrow("S1", "-", "100.00"), jrow("S2", "+", "100.00", ref="S1")]
        self.assertEqual(self._problems(rows), [])

    def test_income_without_ref_allowed(self):
        rows = [jrow("S1", "+", "5000.00", typ="INCOME")]
        self.assertEqual(self._problems(rows), [])

    def test_info_without_ref_allowed(self):
        rows = [jrow("S1", "+", "0.00", typ="INFO")]
        self.assertEqual(self._problems(rows), [])


class ReadersAgreementTest(unittest.TestCase):
    """Ссылка есть - ридеры сходятся; без ссылки оба суммируют по знаку."""

    def _chain(self, cancel_ref):
        return [
            jrow("S1", "-", "100.00"),
            jrow("S2", "+", "100.00", ref=cancel_ref),
            jrow("S3", "-", "40.00", ref="S1"),
        ]

    def test_valid_chain_readers_agree(self):
        rows = self._chain("S1")
        fact, _marks = rollover.month_fact(rows, MODEL, 2026, 11)
        consumed, _rest, _total = consumption.remaining_norm(
            rows, MODEL, date(2026, 11, 30)
        )
        self.assertEqual(fact["COMP_FOOD"], Decimal("40"))
        self.assertEqual(consumed["COMP_FOOD"], Decimal("40"))

    def test_refless_chain_readers_agree(self):
        """Без Ref оба ридера дают нетто-расход 40 по знакам строк."""
        rows = self._chain("")
        fact, _marks = rollover.month_fact(rows, MODEL, 2026, 11)
        consumed, _rest, _total = consumption.remaining_norm(
            rows, MODEL, date(2026, 11, 30)
        )
        self.assertEqual(fact["COMP_FOOD"], Decimal("40"))
        self.assertEqual(consumed["COMP_FOOD"], Decimal("40"))


if __name__ == "__main__":
    unittest.main()