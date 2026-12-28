"""Инварианты чистого ядра месячного расчета monthly_core (синтетика, без файлов)."""

import copy
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import monthly_budget  # noqa: E402

EXPECTED_KEYS = (
    "month", "opening_budget", "life_spent", "remaining", "overrun",
    "obligations", "obl_plan", "obl_plan_done", "obl_paid", "obl_overrun",
    "obl_savings_hold", "obl_unverified_reserve", "obl_protected",
    "fact_pillow", "fact_pillow_gap", "fact_pillow_formed",
    "life_from_extra", "life_from_pillow", "obl_from_extra", "obl_from_pillow",
    "envelope_free", "liquidity_free", "liquidity_minimum",
    "liquidity_minimum_date", "available", "shortfall", "source",
)

DECIMAL_KEYS = (
    "opening_budget", "life_spent", "remaining", "overrun", "obligations",
    "obl_plan", "obl_plan_done", "obl_paid", "obl_overrun", "obl_savings_hold",
    "obl_unverified_reserve", "obl_protected", "fact_pillow", "fact_pillow_gap",
    "life_from_extra", "life_from_pillow", "obl_from_extra", "obl_from_pillow",
    "envelope_free", "liquidity_free", "liquidity_minimum", "available", "shortfall",
)


def _journal_row(rid, typ, sign, amount, day, ref="", extra=None):
    row = {
        "id": rid, "date": day.isoformat(), "type": typ, "sign": sign,
        "amount": str(amount), "ref": ref, "eff_category": "Еда",
        "balance": "", "period": "", "start": "", "category": "syn", "comment": "",
    }
    if extra:
        row.update(extra)
    return row


def _scenario(rng, as_of):
    start_day = date(2027, 1, 1)
    cal = []
    journal = []
    day = as_of - timedelta(days=4)
    for i in range(rng.randint(0, 8)):
        d = as_of - timedelta(days=rng.randint(-10, 8))
        typ = rng.choice(["ESSENT", "DEBT", "ONEOFF", "REG"])
        amount = Decimal(rng.randint(0, 600)) + Decimal(rng.choice(["0", "0.01", "0.125"]))
        lifecycle = rng.choice(["PLANNED", "CONFIRMED", "CONSUMED", "CANCELLED"])
        ref = ""
        if typ != "REG":
            jid = f"J{rng.randint(1, 5)}"
            ref = jid if rng.random() < 0.75 else ""
            journal.append(_journal_row(f"J{len(journal)+1}", typ, "-", amount, d, ref=ref))
        cal.append({
            "date": d.isoformat(), "event": f"syn-{i}", "type": typ,
            "amount": str(amount), "lifecycle": lifecycle, "journal_ref": ref,
        })
    # часть ссылок CONSUMED ведет на реальные id журнала
    real_ids = [r["id"] for r in journal]
    for c in cal:
        if c["lifecycle"] == "CONSUMED" and real_ids and rng.random() < 0.7:
            c["journal_ref"] = rng.choice(real_ids)
    if rng.random() < 0.5:
        journal.append(_journal_row("BUD", "BUDGET", "", Decimal("5000.00"), start_day, extra={"start": "2027-01", "eff_category": ""}))
    by_date = {}
    for c in cal:
        if c["lifecycle"] in ("PLANNED", "CONFIRMED"):
            by_date.setdefault(c["date"], []).append(c)
    model = {"l_norm_food": "1200.50", "l_norm_household": "300", "l_norm_health": "200", "l_norm_care": "100"}
    args = dict(
        journal=journal, model=model, buffer=Decimal("0.05"), as_of=as_of,
        cash=Decimal(rng.randint(-500, 9000)) + Decimal("0.375"),
        by_date=by_date, pillow_target=Decimal("1800.25"),
        need_fn=lambda d: Decimal("45.6789"), income_date=as_of + timedelta(days=5),
        calendar_rows=cal,
    )
    return args, journal, cal, by_date


class MonthlyCoreInvariantsTest(unittest.TestCase):
    def test_wrapper_and_core_return_equal_dicts(self):
        import monthly_core
        args = _scenario(random.Random(7), date(2027, 1, 15))[0]
        via_core = monthly_core.assemble_monthly(**args)
        via_wrapper = dashboard.build_monthly_dashboard(
            args["journal"], args["model"], args["buffer"], args["as_of"],
            args["cash"], args["by_date"], args["pillow_target"], args["need_fn"],
            args["income_date"], calendar_rows=args["calendar_rows"],
        )
        self.assertEqual(via_core, via_wrapper)
        self.assertEqual(list(via_core.keys()), list(via_wrapper.keys()))

    def test_result_keys_order_and_types(self):
        args = _scenario(random.Random(11), date(2027, 1, 15))[0]
        m = dashboard.build_monthly_dashboard(
            args["journal"], args["model"], args["buffer"], args["as_of"],
            args["cash"], args["by_date"], args["pillow_target"], args["need_fn"],
            args["income_date"], calendar_rows=args["calendar_rows"],
        )
        self.assertEqual(tuple(m.keys()), EXPECTED_KEYS)
        for k in DECIMAL_KEYS:
            self.assertIs(type(m[k]), Decimal, k)
        self.assertIs(type(m["fact_pillow_formed"]), bool)
        self.assertIs(type(m["source"]), str)
        self.assertIs(type(m["month"]), str)
        self.assertIs(type(m["liquidity_minimum_date"]), date)

    def test_algebraic_invariants_across_seeded_scenarios(self):
        rng = random.Random(20261228)
        for i in range(50):
            args, _, _, _ = _scenario(rng, date(2027, 1, rng.choice([1, 15, 28, 31])))
            m = dashboard.build_monthly_dashboard(
                args["journal"], args["model"], args["buffer"], args["as_of"],
                args["cash"], args["by_date"], args["pillow_target"], args["need_fn"],
                args["income_date"], calendar_rows=args["calendar_rows"],
            )
            ceiling = min(m["envelope_free"], m["liquidity_free"])
            self.assertEqual(m["available"], max(Decimal("0"), ceiling))
            self.assertEqual(m["shortfall"], max(Decimal("0"), -ceiling))
            self.assertEqual(
                m["source"], "envelope" if m["envelope_free"] <= m["liquidity_free"] else "liquidity"
            )
            self.assertEqual(
                m["obligations"] + (m["obl_savings_hold"] + m["obl_unverified_reserve"]),
                m["obl_protected"],
            )
            self.assertTrue(m["obl_overrun"] == 0 or m["obl_savings_hold"] == 0)
            pillow = Decimal(str(args["pillow_target"]))
            self.assertEqual(m["fact_pillow_gap"], max(Decimal("0"), pillow - m["fact_pillow"]))
            self.assertEqual(m["fact_pillow_formed"], m["fact_pillow"] >= pillow)

    def test_inputs_not_mutated_and_repeatable(self):
        args = _scenario(random.Random(99), date(2027, 1, 15))[0]
        snap = copy.deepcopy((args["journal"], args["calendar_rows"], args["by_date"], args["model"]))
        def call():
            return dashboard.build_monthly_dashboard(
                args["journal"], args["model"], args["buffer"], args["as_of"],
                args["cash"], args["by_date"], args["pillow_target"], args["need_fn"],
                args["income_date"], calendar_rows=args["calendar_rows"],
            )
        first = call()
        second = call()
        self.assertEqual(first, second)
        self.assertEqual((args["journal"], args["calendar_rows"], args["by_date"], args["model"]), snap)

    def test_budget_row_freezes_opening_without_rounding(self):
        as_of = date(2027, 1, 15)
        budget = _journal_row("B1", "BUDGET", "", "4321.123", date(2027, 1, 5), extra={"start": "2027-01", "eff_category": ""})
        m = dashboard.build_monthly_dashboard(
            [budget], {"l_norm_food": "9999"}, Decimal("0.05"), as_of, Decimal("10000"),
            {}, Decimal("1000"), lambda d: Decimal("10"), date(2027, 1, 20), calendar_rows=[],
        )
        self.assertEqual(m["opening_budget"], Decimal("4321.123"))

    def test_none_calendar_fallback_and_zero_holds(self):
        as_of = date(2027, 1, 15)
        m = dashboard.build_monthly_dashboard(
            [], {"l_norm_food": "100", "l_norm_household": "0", "l_norm_health": "0", "l_norm_care": "0"}, Decimal("0"), as_of, Decimal("5000"),
            {"2027-01-20": [{"type": "ESSENT", "amount": "120.50"}]},
            Decimal("800"), lambda d: Decimal("5"), date(2027, 1, 20), calendar_rows=None,
        )
        self.assertEqual(m["obligations"], Decimal("120.50"))
        self.assertEqual(m["obl_plan"], m["obligations"])
        self.assertEqual(m["obl_plan_done"], Decimal("0"))
        self.assertEqual(m["obl_paid"], Decimal("0"))
        self.assertEqual(m["obl_savings_hold"], Decimal("0"))


if __name__ == "__main__":
    unittest.main()
