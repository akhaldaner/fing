"""Проверки защиты конверта обязательств и высвобождения экономии."""

from contextlib import redirect_stdout
from datetime import date
import calendar
from decimal import Decimal
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import forecast  # noqa: E402
import monthly_budget  # noqa: E402

D = Decimal


def model(day):
    return {
        "data_as_of_date": day.isoformat(),
        "l_norm_food": "10000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "lnorm_completed_full_months": "2026-07,2026-08,2026-09,2026-10,2026-11,2026-12",
        "arithmetic_residual_tolerance": "0.01",
        "min_cash_required": "0",
        "survival_floor": "0",
        "food_aliases": [],
        "household_aliases": [],
        "health_aliases": [],
        "care_aliases": [],
        "rare_service_categories": [],
        "debt_freshness": "FRESH",
        "balance_scope": "CONFIRMED",
        "debt_as_of_date": "",
    }


def cal_row(day, plan, lifecycle="CONFIRMED", link="", kind="ESSENT"):
    return {
        "date": day.isoformat(),
        "type": kind,
        "amount": "-" + str(plan),
        "event": "SYN-OBL",
        "flag": "",
        "lifecycle": lifecycle,
        "journal_ref": link,
    }


def pay_row(rid, day, paid, link):
    return {
        "id": rid,
        "date": day.isoformat(),
        "type": "ESSENT",
        "amount": str(paid),
        "sign": "-",
        "balance": "",
        "category": "SYN-OBL",
        "eff_category": "SYN-OBL",
        "period": "",
        "start": "",
        "ref": link,
        "comment": "",
        "cashback": "",
    }


def build(cal, journal, day, cash, pillow=D("10000")):
    budget = monthly_budget.budget_record(
        "SYN-BUDGET", f"{day.year:04d}-{day.month:02d}", D("10000"), D("0")
    )
    events = forecast.active_events(cal)
    by_date = forecast.group_by_date(events)
    month_end = date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])
    return dashboard.build_monthly_dashboard(
        [budget] + list(journal),
        model(day),
        D("0"),
        day,
        D(str(cash)),
        by_date,
        D(str(pillow)),
        lambda _day: D("0"),
        month_end,
        calendar_rows=cal,
    )


def output(monthly_over=None):
    monthly = {
        "opening_budget": D("10000"),
        "life_spent": D("1000"),
        "remaining": D("9000"),
        "overrun": D("0"),
        "obligations": D("10000"),
        "obl_plan": D("40000"),
        "obl_plan_done": D("30000"),
        "obl_paid": D("29000"),
        "obl_overrun": D("0"),
        "obl_savings_hold": D("1000"),
        "obl_unverified_reserve": D("0"),
        "obl_protected": D("11000"),
        "fact_pillow_formed": True,
        "envelope_free": D("2000"),
        "liquidity_free": D("1000"),
        "liquidity_minimum": D("11000"),
        "liquidity_minimum_date": date(2027, 1, 25),
        "available": D("1000"),
        "shortfall": D("0"),
        "source": "liquidity",
    }
    monthly.update(monthly_over or {})
    ctx = {
        "as_of": date(2027, 1, 20),
        "income_date": date(2027, 1, 31),
        "available": D("50000"),
        "pillow_target": D("10000"),
        "monthly": monthly,
    }
    out = io.StringIO()
    with redirect_stdout(out):
        dashboard.print_monthly_budget_block(ctx)
    return out.getvalue()


def norm(text):
    return " ".join(text.split())


class ObligationProtectionTest(unittest.TestCase):
    def test_cheaper_payment_moves_saving_to_hold_without_raising_free(self):
        before_cal = [
            cal_row(date(2027, 1, 10), "10000"),
            cal_row(date(2027, 1, 25), "5000"),
        ]
        before = build(before_cal, [], date(2027, 1, 9), "100000")
        after_cal = [
            cal_row(date(2027, 1, 10), "10000", "CONSUMED", "SYN-L-A"),
            cal_row(date(2027, 1, 25), "5000"),
        ]
        after = build(
            after_cal,
            [pay_row("SYN-PAY-A", date(2027, 1, 10), "8000", "SYN-L-A")],
            date(2027, 1, 11),
            "92000",
        )
        self.assertEqual(before["envelope_free"], D("65000"))
        self.assertEqual(after["envelope_free"], before["envelope_free"])
        self.assertEqual(after["available"], before["available"])
        self.assertEqual(after.get("obl_savings_hold"), D("2000"))
        self.assertEqual(after.get("obl_protected"), D("7000"))
        self.assertEqual(after["fact_pillow"], D("75000"))

    def test_release_happens_after_all_current_month_positions_are_verified(self):
        cal = [cal_row(date(2027, 1, 10), "10000", "CONSUMED", "SYN-L-A")]
        got = build(
            cal,
            [pay_row("SYN-PAY-A", date(2027, 1, 10), "8000", "SYN-L-A")],
            date(2027, 1, 11),
            "92000",
        )
        self.assertEqual(got.get("obl_savings_hold"), D("0"))
        self.assertEqual(got.get("obl_protected"), D("0"))
        self.assertEqual(got["envelope_free"], D("72000"))

    def test_open_bill_earlier_in_calendar_blocks_release_even_if_paid_later_plan_date(self):
        cal = [
            cal_row(date(2027, 1, 28), "10000", "CONSUMED", "SYN-L-A"),
            cal_row(date(2027, 1, 20), "5000"),
        ]
        got = build(
            cal,
            [pay_row("SYN-PAY-A", date(2027, 1, 15), "8000", "SYN-L-A")],
            date(2027, 1, 15),
            "92000",
        )
        self.assertEqual(got.get("obl_savings_hold"), D("2000"))
        self.assertEqual(got.get("obl_protected"), D("7000"))

    def test_previous_month_overdue_stays_in_reserve_without_blocking_release(self):
        cal = [
            cal_row(date(2026, 12, 28), "3000"),
            cal_row(date(2027, 1, 10), "10000", "CONSUMED", "SYN-L-A"),
        ]
        got = build(
            cal,
            [pay_row("SYN-PAY-A", date(2027, 1, 10), "8000", "SYN-L-A")],
            date(2027, 1, 11),
            "92000",
        )
        self.assertEqual(got["obligations"], D("3000"))
        self.assertEqual(got.get("obl_savings_hold"), D("0"))
        self.assertEqual(got.get("obl_protected"), D("3000"))
        self.assertEqual(got["envelope_free"], D("69000"))

    def test_unverified_consumed_keeps_quarantine_and_blocks_release(self):
        cal = [
            cal_row(date(2027, 1, 9), "10000", "CONSUMED", "SYN-MISSING"),
            cal_row(date(2027, 1, 10), "5000", "CONSUMED", "SYN-L-B"),
        ]
        got = build(
            cal,
            [pay_row("SYN-PAY-B", date(2027, 1, 10), "4000", "SYN-L-B")],
            date(2027, 1, 11),
            "100000",
        )
        self.assertEqual(got.get("obl_unverified_reserve"), D("10000"))
        self.assertEqual(got.get("obl_savings_hold"), D("1000"))
        self.assertEqual(got.get("obl_protected"), D("11000"))
        self.assertEqual(got["envelope_free"], D("69000"))

    def test_unverified_previous_month_quarantine_survives_month_boundary(self):
        cal = [cal_row(date(2026, 12, 20), "7000", "CONSUMED", "SYN-MISSING-OLD")]
        got = build(cal, [], date(2027, 1, 11), "100000")
        self.assertEqual(got.get("obl_unverified_reserve"), D("7000"))
        self.assertEqual(got.get("obl_protected"), D("7000"))

    def test_quarantine_is_recomputed_from_journal_without_stored_balance(self):
        cal = [cal_row(date(2027, 1, 10), "10000", "CONSUMED", "SYN-LATE")]
        first = build(cal, [], date(2027, 1, 11), "100000")
        journal = [pay_row("SYN-PAY-LATE", date(2027, 1, 10), "9000", "SYN-LATE")]
        second = build(cal, journal, date(2027, 1, 11), "91000")
        repeated = build(cal, list(journal), date(2027, 1, 11), "91000")
        self.assertEqual(first.get("obl_unverified_reserve"), D("10000"))
        self.assertEqual(second.get("obl_unverified_reserve"), D("0"))
        self.assertEqual(second, repeated)

    def test_overpayment_first_consumes_accumulated_savings(self):
        cal = [
            cal_row(date(2027, 1, 9), "10000", "CONSUMED", "SYN-L-A"),
            cal_row(date(2027, 1, 10), "5000", "CONSUMED", "SYN-L-B"),
        ]
        journal = [
            pay_row("SYN-PAY-A", date(2027, 1, 9), "8000", "SYN-L-A"),
            pay_row("SYN-PAY-B", date(2027, 1, 10), "7500", "SYN-L-B"),
        ]
        got = build(cal, journal, date(2027, 1, 11), "84500")
        self.assertEqual(got["obl_overrun"], D("500"))
        self.assertEqual(got.get("obl_savings_hold"), D("0"))
        self.assertEqual(got.get("obl_protected"), D("0"))

    def test_liquidity_ceiling_also_subtracts_hold_and_quarantine(self):
        cal = [
            cal_row(date(2027, 1, 9), "10000", "CONSUMED", "SYN-MISSING"),
            cal_row(date(2027, 1, 10), "5000", "CONSUMED", "SYN-L-B"),
        ]
        journal = [pay_row("SYN-PAY-B", date(2027, 1, 10), "4000", "SYN-L-B")]
        day = date(2027, 1, 11)
        got = build(cal, journal, day, "100000")
        events = forecast.active_events(cal)
        raw = monthly_budget.liquidity_plan(
            D("100000"), forecast.group_by_date(events), date(2027, 1, 12),
            date(2027, 1, 31), lambda _day: D("0"), D("10000"),
        )
        expected = raw["minimum"] - D("10000") - D("1000") - D("10000")
        self.assertEqual(got["liquidity_free"], expected)
        expected_available = max(D("0"), min(got["envelope_free"], expected))
        self.assertEqual(got["available"], expected_available)

    def test_cancelled_current_month_position_does_not_block_release(self):
        cal = [
            cal_row(date(2027, 1, 10), "10000", "CONSUMED", "SYN-L-A"),
            cal_row(date(2027, 1, 20), "5000", "CANCELLED"),
        ]
        got = build(
            cal,
            [pay_row("SYN-PAY-A", date(2027, 1, 10), "8000", "SYN-L-A")],
            date(2027, 1, 11),
            "92000",
        )
        self.assertEqual(got.get("obl_savings_hold"), D("0"))


class ObligationProtectionOutputTest(unittest.TestCase):
    def test_paid_label_economy_line_and_protection_row(self):
        text = output()
        lines = text.splitlines()
        label = "Факт оплат уже закрытых счетов по обязательствам"
        self.assertEqual(len(label), 48)
        expected = f"  {label:50s} 29 000.00 ₽"
        self.assertIn(expected, lines)
        idx = lines.index(expected)
        self.assertEqual(norm(lines[idx + 1]), "[дешевле плана на 1 000.00 ₽]")
        self.assertTrue(lines[idx + 2].startswith("  Остаток обязательств к оплате"))
        self.assertIn("  Защищено до исполнения всех обязательств ", text)
        self.assertIn("11 000.00 ₽", text)
        self.assertNotIn("Оплачено обязательств по плану", text)

    def test_economy_line_absent_without_payments_or_without_saving(self):
        text_zero = output({"obl_paid": D("0"), "obl_plan_done": D("0")})
        self.assertIn("Оплат по плану обязательств в этом месяце пока нет.", text_zero)
        self.assertNotIn("Факт оплат уже закрытых счетов по обязательствам", text_zero)
        self.assertNotIn("[дешевле плана", text_zero)
        text_equal = output({"obl_plan_done": D("29000"), "obl_paid": D("29000")})
        self.assertIn("Факт оплат уже закрытых счетов по обязательствам", text_equal)
        self.assertNotIn("[дешевле плана", text_equal)

    def test_liquidity_bridge_is_only_date_explanation(self):
        text = output({"liquidity_minimum": D("12000")})
        self.assertIn(
            "[свободная сумма ограничена минимумом кассы 25.01.2027]", norm(text)
        )
        self.assertNotIn("В самый трудный день", text)
        self.assertNotIn("12 000.00 ₽", text)

    def test_overrun_sources_start_lowercase(self):
        text_extra = output({
            "overrun": D("2000"), "remaining": D("0"),
            "life_from_extra": D("2000"), "life_from_pillow": D("0"),
        })
        self.assertIn("[покрыт из дополнительных средств", text_extra)
        self.assertNotIn("[Покрыт", text_extra)
        text_both = output({
            "obl_overrun": D("500"), "obl_from_extra": D("300"),
            "obl_from_pillow": D("200"),
        })
        self.assertIn(
            "[из дополнительных средств: 300.00 ₽, из подушки: 200.00 ₽]",
            norm(text_both),
        )
        text_pillow = output({
            "obl_overrun": D("500"), "obl_from_extra": D("0"),
            "obl_from_pillow": D("500"),
        })
        self.assertIn("[весь перерасход взят из подушки безопасности]", norm(text_pillow))

    def test_quarantine_warning_names_amount_and_reconciliation(self):
        text = norm(output({"obl_unverified_reserve": D("10000")}))
        self.assertIn("не подтверждена оплатой", text)
        self.assertIn("10 000.00 ₽", text)


if __name__ == "__main__":
    unittest.main()
