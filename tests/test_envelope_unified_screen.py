"""Проверки единого расчета экрана: конверты, источник перерасхода, слой подушки и погашение."""

from datetime import date, timedelta
from decimal import Decimal
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import forecast  # noqa: E402
import monthly_budget  # noqa: E402

D = Decimal
AS_OF = date(2027, 1, 15)
START = date(2027, 1, 16)
MONTH_END = date(2027, 1, 31)
INCOME = date(2027, 1, 25)


def model():
    return {
        "data_as_of_date": AS_OF.isoformat(),
        "l_norm_food": "10000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "rare_service_categories": [],
    }


def row(rid, day, kind, amount, sign="-", lifecycle=None):
    base = {
        "id": rid,
        "date": day.isoformat(),
        "sign": sign,
        "type": kind,
        "category": "тест",
        "eff_category": "",
        "amount": str(amount),
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }
    if lifecycle is not None:
        base["lifecycle"] = lifecycle
    return base


def cal_row(rid, day, kind, amount, lifecycle):
    r = row(rid, day, kind, amount)
    r["lifecycle"] = lifecycle
    return r


def norm_text(text):
    return " ".join(text.split())


def monthly_value(**over):
    # C = 25000, L_obl = 3000, L = 6000, P = 10000 -> P_now = 16000, F_env = 6000
    base = {
        "opening_budget": D("10000"),
        "life_spent": D("4000"),
        "remaining": D("6000"),
        "overrun": D("0"),
        "obligations": D("3000"),
        "obl_plan": D("8000"),
        "obl_paid": D("5000"),
        "obl_overrun": D("0"),
        "fact_pillow": D("16000"),
        "fact_pillow_gap": D("0"),
        "fact_pillow_formed": True,
        "life_from_extra": D("0"),
        "life_from_pillow": D("0"),
        "obl_from_extra": D("0"),
        "obl_from_pillow": D("0"),
        "envelope_free": D("6000"),
        "liquidity_free": D("4000"),
        "available": D("4000"),
        "shortfall": D("0"),
        "source": "liquidity",
        "liquidity_minimum": D("14000"),
        "liquidity_minimum_date": date(2027, 1, 20),
        "life_schedule": {},
    }
    base.update(over)
    return base


def block_ctx(**over):
    ctx = {
        "as_of": AS_OF,
        "start": START,
        "income_date": INCOME,
        "h_forecast": date(2027, 2, 28),
        "available": D("25000"),
        "pillow_target": D("10000"),
        "by_date": {},
        "need_fn": lambda day: D("500"),
        "em_active": False,
        "sim": {"passed": True},
        "caps": [],
        "monthly": monthly_value(),
    }
    ctx.update(over)
    return ctx


def run_print(fn, *args, **kwargs):
    out = io.StringIO()
    with redirect_stdout(out):
        fn(*args, **kwargs)
    return out.getvalue()


class OverrunSourceMathTest(unittest.TestCase):
    def test_obligation_plan_fact_pairs_only_linked_consumed(self):
        journal = [
            row("SYN-J1", date(2026, 12, 30), "ESSENT", "10400"),
            row("SYN-ORIG", date(2027, 1, 11), "ESSENT", "1000"),
            row("SYN-REV", date(2027, 1, 11), "ESSENT", "1000", sign="+"),
            row("SYN-NEW", date(2027, 1, 11), "ESSENT", "1200"),
            row("SYN-U1", date(2027, 1, 12), "ONEOFF", "2000"),
            row("SYN-PRE", date(2027, 1, 12), "DEBT", "15000"),
            row("SYN-L1", date(2027, 1, 12), "REG", "900"),
        ]
        journal[2]["ref"] = "SYN-ORIG"
        journal[3]["ref"] = "SYN-ORIG"
        journal[5]["comment"] = "досрочное погашение"
        calendar_rows = [
            cal_row("SYN-C1", date(2027, 1, 10), "ESSENT", "10000", "CONSUMED"),
            cal_row("SYN-C2", date(2027, 1, 11), "ESSENT", "2000", "CONSUMED"),
            cal_row("SYN-C3", date(2027, 1, 12), "ONEOFF", "700", "CONSUMED"),
            cal_row("SYN-C4", date(2027, 1, 15), "DEBT", "6000", "PLANNED"),
            cal_row("SYN-C5", date(2026, 12, 20), "ESSENT", "5000", "CONSUMED"),
        ]
        calendar_rows[0]["journal_ref"] = "SYN-J1"
        calendar_rows[1]["journal_ref"] = "SYN-ORIG"
        got = monthly_budget.obligation_plan_fact(
            journal, calendar_rows, "2027-01", AS_OF
        )
        self.assertEqual(got["plan_done"], D("12000"))
        self.assertEqual(got["obl_paid"], D("11600"))
        self.assertEqual(
            monthly_budget.obligation_plan_fact([], calendar_rows, "2027-01", AS_OF),
            {"plan_done": D("0"), "obl_paid": D("0")},
        )
        self.assertEqual(
            monthly_budget.obligation_plan_fact(journal, [], "2027-01", AS_OF),
            {"plan_done": D("0"), "obl_paid": D("0")},
        )

    def test_overrun_breakdown_covers_from_extra_when_enough(self):
        got = monthly_budget.overrun_breakdown(
            D("26000"), D("10000"), D("8000"), D("5000"), D("1000"), D("500")
        )
        self.assertEqual(got["envelope_free"], D("3000"))
        self.assertEqual(got["obl_from_extra"], D("500"))
        self.assertEqual(got["obl_from_pillow"], D("0"))
        self.assertEqual(got["life_from_extra"], D("1000"))
        self.assertEqual(got["life_from_pillow"], D("0"))

    def test_overrun_breakdown_waterfall_obligation_first_then_life(self):
        # C=24600, L_obl=0, L=0, P=25000 -> F_env=-400; перерасходы obl=500, life=1500
        # дополнительного запаса до перерасходов: -400 + 2000 = 1600
        # obl забирает 500 из дополнительных, у life остается 1100 из дополнительных и 400 из подушки
        got = monthly_budget.overrun_breakdown(
            D("24600"), D("0"), D("0"), D("25000"), D("1500"), D("500")
        )
        self.assertEqual(got["envelope_free"], D("-400"))
        self.assertEqual(got["obl_from_extra"], D("500"))
        self.assertEqual(got["obl_from_pillow"], D("0"))
        self.assertEqual(got["life_from_extra"], D("1100"))
        self.assertEqual(got["life_from_pillow"], D("400"))
        self.assertEqual(
            got["life_from_extra"] + got["life_from_pillow"], D("1500")
        )


class MonthlyDashboardFieldsTest(unittest.TestCase):
    def build_with_calendar(self, journal, calendar_rows, cash):
        by_date = forecast.group_by_date(forecast.active_events(calendar_rows))
        return dashboard.build_monthly_dashboard(
            journal, model(), D("0"), AS_OF, D(str(cash)), by_date,
            D("10000"), lambda day: D("1000"), INCOME,
            calendar_rows=calendar_rows,
        )

    def test_obligation_envelope_plan_paid_left_and_overrun_math(self):
        # Полный план месяца 10000: CONSUMED 4000 (факт 4500 по связи) + PLANNED 6000.
        # Непривязанный ONEOFF 20000 не входит ни в obl_paid, ни в перерасход.
        budget = monthly_budget.budget_record("SYN-B", "2027-01", "10000", "0")
        paid = row("SYN-P1", date(2027, 1, 10), "ESSENT", "4500")
        stray = row("SYN-U1", date(2027, 1, 11), "ONEOFF", "20000")
        cal = [
            cal_row("SYN-C1", date(2027, 1, 10), "ESSENT", "4000", "CONSUMED"),
            cal_row("SYN-C2", date(2027, 1, 20), "DEBT", "6000", "PLANNED"),
        ]
        cal[0]["journal_ref"] = "SYN-P1"
        got = self.build_with_calendar([budget, paid, stray], cal, "90000")
        self.assertEqual(got.get("obl_plan"), D("10000"))
        self.assertEqual(got.get("obl_plan_done"), D("4000"))
        self.assertEqual(got.get("obl_paid"), D("4500"))
        self.assertEqual(got.get("obligations"), D("6000"))
        self.assertEqual(got.get("obl_overrun"), D("500"))
        self.assertEqual(got.get("fact_pillow"), D("74000"))
        self.assertTrue(got.get("fact_pillow_formed"))

    def test_phantom_oneoff_does_not_distort_obligation_waterfall(self):
        # F_env = 15800 - 6000 - 0 - 10000 = -200; парный перерасход obl = 4500 - 4000 = 500.
        # Верный водопад: 300 из дополнительных + 200 из подушки = 500.
        # Старый широкий факт с ONEOFF 20000 ломал бы и перерасход, и источники.
        budget = monthly_budget.budget_record("SYN-B", "2027-01", "10000", "0")
        life = row("SYN-R1", date(2027, 1, 5), "REG", "10000")
        paid = row("SYN-P1", date(2027, 1, 10), "ESSENT", "4500")
        stray = row("SYN-U1", date(2027, 1, 11), "ONEOFF", "20000")
        cal = [
            cal_row("SYN-C1", date(2027, 1, 10), "ESSENT", "4000", "CONSUMED"),
            cal_row("SYN-C2", date(2027, 1, 20), "DEBT", "6000", "PLANNED"),
        ]
        cal[0]["journal_ref"] = "SYN-P1"
        got = self.build_with_calendar(
            [budget, life, paid, stray], cal, "15800"
        )
        self.assertEqual(got.get("overrun"), D("0"))
        self.assertEqual(got.get("obl_overrun"), D("500"))
        self.assertEqual(got.get("obl_from_extra"), D("300"))
        self.assertEqual(got.get("obl_from_pillow"), D("200"))

    def test_monthly_liquidity_uses_need_fn_and_drops_schedule_keys(self):
        budget = monthly_budget.budget_record("SYN-B", "2027-01", "10000", "0")
        got = self.build_with_calendar([budget], [], "100000")
        self.assertEqual(got["remaining"], D("10000"))
        self.assertNotIn("life_schedule", got)
        self.assertNotIn("life_outflow", got)
        expected = monthly_budget.liquidity_plan(
            D("100000"), {}, START, INCOME, lambda day: D("1000"), D("10000")
        )
        self.assertEqual(got["liquidity_minimum"], expected["minimum"])
        self.assertEqual(got["liquidity_free"], expected["headroom"])

    def test_liquidity_minimum_uses_one_canonical_day_min_window(self):
        budget = monthly_budget.budget_record("SYN-B", "2027-01", "10000", "0")
        cal = [
            cal_row("SYN-C1", date(2027, 1, 20), "ESSENT", "2000", "PLANNED"),
        ]
        got = self.build_with_calendar([budget], cal, "30000")
        self.assertIsInstance(got.get("liquidity_minimum"), Decimal)
        self.assertIsInstance(got.get("liquidity_minimum_date"), date)
        self.assertEqual(
            got.get("liquidity_free"),
            got.get("liquidity_minimum") - D("10000"),
        )


class MonthlyBlockUnifiedOutputTest(unittest.TestCase):
    def test_formed_pillow_bracket_status_and_target_amount(self):
        text = run_print(dashboard.print_monthly_budget_block, block_ctx())
        self.assertRegex(
            text, r"Подушка безопасности \[сформирована\] +10 000\.00 ₽"
        )
        self.assertNotIn("не сформирована", text)

    def test_exhausted_envelope_exact_phrase_and_no_zero_amounts(self):
        ctx = block_ctx(monthly=monthly_value(
            life_spent=D("10000"), remaining=D("0"), overrun=D("0")
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        self.assertIn(
            "Бюджет жизни на этот месяц израсходован, избегайте новых трат на жизнь до конца месяца.",
            norm_text(text),
        )
        self.assertNotRegex(text, r"(?<!\d)0\.00 ₽")

    def test_life_overrun_row_and_bracket_source_line(self):
        ctx = block_ctx(monthly=monthly_value(
            life_spent=D("12000"), remaining=D("0"), overrun=D("2000"),
            life_from_extra=D("2000"), life_from_pillow=D("0"),
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        norm = norm_text(text)
        expected_row = f"  {dashboard.messages.MONTHLY_LIFE_OVER_LABEL:50s} 2 000.00 ₽"
        self.assertIn(expected_row, text.splitlines())
        self.assertIn(
            "[покрыт из дополнительных средств, целевая подушка безопасности не задета]",
            norm,
        )
        self.assertNotIn("Перерасход месячного бюджета на жизнь:", text)
        self.assertNotRegex(text, r"(?<!\d)0\.00 ₽")

    def test_life_overrun_source_waterfall_amounts(self):
        ctx = block_ctx(monthly=monthly_value(
            life_spent=D("12500"), remaining=D("0"), overrun=D("2500"),
            life_from_extra=D("1500"), life_from_pillow=D("1000"),
        ))
        norm = norm_text(run_print(dashboard.print_monthly_budget_block, ctx))
        self.assertIn(
            "из дополнительных средств: 1 500.00 ₽, из подушки: 1 000.00 ₽",
            norm,
        )

    def test_obligation_new_labels_and_bracket_overrun_source(self):
        ctx = block_ctx(monthly=monthly_value(
            obl_plan=D("10000"), obl_paid=D("4500"), obligations=D("6000"),
            obl_overrun=D("500"), obl_from_extra=D("500"), obl_from_pillow=D("0"),
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        norm = norm_text(text)
        self.assertIn("Месячный план обязательных платежей", text)
        self.assertIn("Факт оплат уже закрытых счетов по обязательствам", text)
        self.assertNotIn("Оплачено обязательств по плану", text)
        self.assertIn("Остаток обязательств к оплате", text)
        self.assertNotIn("Остаток к оплате обязательств", text)
        expected_row = f"  {dashboard.messages.MONTHLY_OBL_OVER_LABEL:50s} 500.00 ₽"
        self.assertIn(expected_row, text.splitlines())
        self.assertIn(
            "[покрыт из дополнительных средств, целевая подушка безопасности не задета]",
            norm,
        )

    def test_unformed_fact_pillow_shows_fact_amount_and_steps(self):
        ctx = block_ctx(monthly=monthly_value(
            fact_pillow=D("8000"), fact_pillow_gap=D("2000"),
            fact_pillow_formed=False, available=D("0"),
            shortfall=D("2000"), source="envelope",
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        norm = norm_text(text)
        self.assertRegex(
            text, r"Подушка безопасности \[не сформирована\] +8 000\.00 ₽"
        )
        self.assertNotIn("[сформирована]", text)
        self.assertIn("меню Календарь -> Просмотр", norm)
        self.assertIn("меню Календарь -> Редактировать запись", norm)
        self.assertIn("2 000.00 ₽", norm)
        self.assertNotRegex(text, r"(?<!\d)0\.00 ₽")

    def test_forecast_risk_with_formed_fact_pillow_warns_and_steps(self):
        ctx = block_ctx(monthly=monthly_value(
            available=D("0"), shortfall=D("1500"), source="liquidity",
            liquidity_minimum=D("8500"),
            liquidity_minimum_date=date(2027, 1, 24),
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        norm = norm_text(text)
        self.assertRegex(
            text, r"Подушка безопасности \[сформирована\] +10 000\.00 ₽"
        )
        self.assertIn("24.01.2027", norm)
        self.assertIn("1 500.00", norm)
        self.assertIn("меню Календарь -> Редактировать запись", norm)
        self.assertNotRegex(text, r"(?<!\d)0\.00 ₽")

    def test_zero_available_pillow_intact_no_zero_and_warns_pillow(self):
        ctx = block_ctx(monthly=monthly_value(
            available=D("0"), shortfall=D("0"), source="liquidity",
            liquidity_minimum=D("10000"),
        ))
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        norm = norm_text(text)
        self.assertNotRegex(text, r"(?<!\d)0\.00 ₽")
        self.assertNotIn("Доступно для дополнительных расходов", text)
        self.assertIn("подушк", norm.lower())
        self.assertNotIn("покрытия всех резервов", norm)
        self.assertNotIn("Проверьте обязательства", norm)

    def test_emergency_total_row_removed_from_monthly_block(self):
        ctx = block_ctx(
            em_active=True,
            caps=[{
                "start": date(2027, 1, 16),
                "end": date(2027, 1, 20),
                "daily_cap_floor": D("500"),
            }],
        )
        text = run_print(dashboard.print_monthly_budget_block, ctx)
        self.assertNotIn("Доступно до дохода", text)


class PrepayHoldTextTest(unittest.TestCase):
    def test_pillow_shortfall_stops_plan_with_reason(self):
        ctx = {
            "monthly": {"shortfall": D("1500"), "available": D("0")},
        }
        view = {"counter": D("0"), "steps": []}
        text = run_print(dashboard.print_prepay_block, ctx, {}, view=view)
        norm = norm_text(text)
        self.assertIn("Досрочное погашение откладывается", norm)
        self.assertIn("1 500.00", norm)
        self.assertNotIn("План внесения по очереди", text)

    def test_no_extra_stops_plan_with_hold_phrase(self):
        ctx = {
            "monthly": {"shortfall": D("0"), "available": D("0")},
        }
        view = {"counter": D("0"), "steps": []}
        text = run_print(dashboard.print_prepay_block, ctx, {}, view=view)
        norm = norm_text(text)
        self.assertIn("Досрочное погашение лучше отложить", norm)
        self.assertNotIn("0.00", text)


class UnifiedWorksheetPrepayWindowTest(unittest.TestCase):
    def window_ctx(self, cash, life_need):
        by_date = {}
        worksheet = forecast.build_worksheet(
            START, MONTH_END, by_date, D(str(cash)),
            living_need_fn=lambda day: D(str(life_need)),
        )
        return {
            "start": START,
            "h_forecast": MONTH_END,
            "available": D(str(cash)),
            "reported": D(str(cash)),
            "by_date": by_date,
            "need_fn": lambda day: D(str(life_need)),
            "worksheet": worksheet,
        }

    def test_prepay_counter_uses_base_window_min_day(self):
        ctx = self.window_ctx("50000", "500")
        ws = dashboard.envelope_forecast_worksheet(ctx)
        self.assertIs(ws, ctx["worksheet"])
        counter = dashboard.prepay_counter(ws, date(2027, 1, 16), D("10000"))
        self.assertEqual(counter, D("32000"))
        self.assertEqual(
            dashboard.prepay_counter(ws, date(2027, 2, 1), D("10000")),
            D("0"),
        )

    def test_prepay_counter_zero_when_below_target(self):
        ctx = self.window_ctx("15000", "500")
        ws = dashboard.envelope_forecast_worksheet(ctx)
        self.assertFalse(
            dashboard.pillow_formed(ws, date(2027, 1, 16), D("10000"))
        )
        self.assertEqual(
            dashboard.prepay_counter(ws, date(2027, 1, 16), D("10000")),
            D("0"),
        )


if __name__ == "__main__":
    unittest.main()
