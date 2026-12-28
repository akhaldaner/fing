"""Дыры ссылок Ref и journal_ref в цепочках обязательств [R-JOURNAL-03].

Безссылочный плюс внешнего прихода по ONEOFF разрешен, но ссылка плана на
такой приход как на оплату запрещена. Плюс пин карантина и оплаты замены.
Синтетика SYN-, живые data/ не трогаются.
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import monthly_budget  # noqa: E402
import validate  # noqa: E402

AS_OF = date(2027, 1, 15)


def jrow(rid, sign, amount, typ="ESSENT", ref="", day="2027-01-10"):
    """Строка журнала-минимум для проверок Ref и факта оплаты."""
    return {
        "id": rid,
        "date": day,
        "sign": sign,
        "type": typ,
        "category": "ЖКХ",
        "eff_category": "-",
        "amount": amount,
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": ref,
        "comment": "",
    }


def cal_row(rid, typ="ESSENT", amount="500.00", link="SYN-J1", lifecycle="CONSUMED"):
    """Строка календаря с привязкой journal_ref."""
    return {
        "id": rid,
        "date": "2027-01-10",
        "event": "синтетический план",
        "type": typ,
        "lifecycle": lifecycle,
        "amount": amount,
        "flag": "",
        "journal_ref": link,
        "comment": "",
        "__line": 1,
    }


def problems_for(rows):
    return validate.correction_errors(rows, {r["id"] for r in rows})


class PlusWithoutRefGuardTest(unittest.TestCase):
    """Плюс без Ref у REG/STOCK/RARE/ESSENT/DEBT - отмена ошибки, Ref нужен."""

    def test_plus_essent_without_ref_rejected(self):
        rows = [jrow("SYN-E1", "+", "100.00", typ="ESSENT")]
        found = problems_for(rows)
        self.assertTrue(any("Ref" in p and "SYN-E1" in p for p in found))

    def test_plus_debt_without_ref_rejected(self):
        rows = [jrow("SYN-D1", "+", "100.00", typ="DEBT")]
        found = problems_for(rows)
        self.assertTrue(any("Ref" in p and "SYN-D1" in p for p in found))


class OneoffInflowAndPaymentLinkTest(unittest.TestCase):
    """Внешний приход ONEOFF разрешен, но не может быть оплатой плана."""

    def tearDown(self):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.INFO.clear()

    def _calendar_errors(self, cal, journal):
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.INFO.clear()
        ids = {r["id"] for r in journal}
        validate.validate_calendar(cal, ids, journal, AS_OF)
        return list(validate.ERRORS)

    def test_plus_oneoff_without_ref_external_inflow_allowed(self):
        rows = [jrow("SYN-O1", "+", "100.00", typ="ONEOFF")]
        self.assertEqual(problems_for(rows), [])

    def test_consumed_journal_ref_to_plus_oneoff_without_ref_rejected(self):
        journal = [jrow("SYN-O1", "+", "500.00", typ="ONEOFF")]
        cal = [cal_row("SYN-C1", typ="ONEOFF", link="SYN-O1")]
        errs = self._calendar_errors(cal, journal)
        self.assertTrue(any("а не на оплату плана" in e for e in errs))

    def test_consumed_journal_ref_to_minus_payment_passes(self):
        journal = [jrow("SYN-J1", "-", "500.00", typ="ONEOFF")]
        cal = [cal_row("SYN-C1", typ="ONEOFF", link="SYN-J1")]
        self.assertEqual(self._calendar_errors(cal, journal), [])


class RefToReversalGuardTest(unittest.TestCase):
    """Следующий шаг цепочки ссылается на действующую замену, не на сторно."""

    def test_plus_on_reversal_row_rejected(self):
        rows = [
            jrow("SYN-J1", "-", "500.00"),
            jrow("SYN-J2", "+", "500.00", ref="SYN-J1", day="2027-01-11"),
            jrow("SYN-J3", "+", "100.00", ref="SYN-J2", day="2027-01-12"),
        ]
        found = problems_for(rows)
        self.assertTrue(any("SYN-J3" in p and "сторно" in p for p in found))


class ValidChainControlsTest(unittest.TestCase):
    """Законные ссылки и двухшаговая цепочка остаются валидными."""

    def test_plus_with_ref_reversal_passes_for_all_expense_types(self):
        for typ in ("REG", "STOCK", "RARE", "ESSENT", "DEBT", "ONEOFF"):
            with self.subTest(typ=typ):
                rows = [
                    jrow("SYN-J1", "-", "500.00", typ=typ),
                    jrow("SYN-J2", "+", "500.00", typ=typ, ref="SYN-J1", day="2027-01-11"),
                ]
                self.assertEqual(problems_for(rows), [])

    def test_two_step_chain_to_active_replacement_passes(self):
        rows = [
            jrow("SYN-J1", "-", "500.00"),
            jrow("SYN-R1", "+", "500.00", ref="SYN-J1", day="2027-01-11"),
            jrow("SYN-N1", "-", "450.00", ref="SYN-J1", day="2027-01-11"),
            jrow("SYN-R2", "+", "450.00", ref="SYN-N1", day="2027-01-12"),
            jrow("SYN-N2", "-", "430.00", ref="SYN-N1", day="2027-01-12"),
        ]
        self.assertEqual(problems_for(rows), [])

    def test_income_plus_without_ref_allowed(self):
        rows = [jrow("SYN-I1", "+", "5000.00", typ="INCOME")]
        self.assertEqual(problems_for(rows), [])


class ObligationFactChainPinTest(unittest.TestCase):
    """Факт оплаты и карантин считают только действующие строки цепочки."""

    def test_exact_reversal_without_replacement_goes_to_quarantine(self):
        rows = [
            jrow("SYN-J1", "-", "500.00"),
            jrow("SYN-J2", "+", "500.00", ref="SYN-J1", day="2027-01-11"),
        ]
        self.assertEqual(problems_for(rows), [])
        cal = [cal_row("SYN-C1")]
        self.assertEqual(
            monthly_budget.obligation_plan_fact(rows, cal, "2027-01", AS_OF),
            {"plan_done": Decimal("0"), "obl_paid": Decimal("0")},
        )
        self.assertEqual(
            monthly_budget.unverified_consumed_reserve(rows, cal, AS_OF),
            {"total": Decimal("500"), "by_month": {"2027-01": Decimal("500")}},
        )

    def test_reverse_and_replace_counts_active_replacement(self):
        rows = [
            jrow("SYN-J1", "-", "500.00"),
            jrow("SYN-J2", "+", "500.00", ref="SYN-J1", day="2027-01-11"),
            jrow("SYN-N1", "-", "450.00", ref="SYN-J1", day="2027-01-11"),
        ]
        self.assertEqual(problems_for(rows), [])
        cal = [cal_row("SYN-C1")]
        self.assertEqual(
            monthly_budget.obligation_plan_fact(rows, cal, "2027-01", AS_OF),
            {"plan_done": Decimal("500"), "obl_paid": Decimal("450")},
        )
        self.assertEqual(
            monthly_budget.unverified_consumed_reserve(rows, cal, AS_OF),
            {"total": Decimal("0"), "by_month": {}},
        )


if __name__ == "__main__":
    unittest.main()
