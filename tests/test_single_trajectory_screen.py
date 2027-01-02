"""Проверки итогового контракта месячного экрана: одна потребность жизни, без секции месяцев."""

from datetime import date, timedelta
from decimal import Decimal
import io
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import forecast  # noqa: E402
import monthly_budget  # noqa: E402

D = Decimal
AS_OF = date(2027, 1, 15)
START = date(2027, 1, 16)
MONTH_END = date(2027, 1, 31)
INCOME_IN_MONTH = date(2027, 1, 25)
H_FORECAST = date(2027, 3, 31)

OVER_EXTRA_TEXT = "[покрыт из дополнительных средств, целевая подушка безопасности не задета]"


def norm_text(text):
    return " ".join(text.split())


def run_out(fn, *args, **kwargs):
    buf = io.StringIO()
    with redirect_stdout(buf), mock.patch(
        "shutil.get_terminal_size", return_value=SimpleNamespace(columns=100)
    ):
        fn(*args, **kwargs)
    return buf.getvalue()


def budget_model():
    return {
        "l_norm_food": "10000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "rare_service_categories": [],
        "debt_freshness": "FRESH",
        "balance_scope": "CONFIRMED",
        "debt_as_of_date": "",
    }


def jrow(rid, day, kind, amount, sign="-"):
    return {
        "id": rid,
        "date": day.isoformat(),
        "sign": sign,
        "type": kind,
        "category": "SYN-CAT",
        "eff_category": "SYN-CAT",
        "amount": str(amount),
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def monthly_value(**over):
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
        "liquidity_minimum": D("14000"),
        "liquidity_minimum_date": date(2027, 1, 20),
        "available": D("4000"),
        "shortfall": D("0"),
        "source": "liquidity",
    }
    base.update(over)
    return base


def report_ctx(**over):
    need = lambda day: D("500")
    cash = D("25000")
    by_date = {}
    ws = forecast.build_worksheet(START, H_FORECAST, by_date, cash, living_need_fn=need)
    ctx = {
        "as_of": AS_OF,
        "start": START,
        "income_date": INCOME_IN_MONTH,
        "h_forecast": H_FORECAST,
        "available": cash,
        "by_date": by_date,
        "need_fn": need,
        "worksheet": ws,
        "horizon": SimpleNamespace(incomplete=False, h_forecast=H_FORECAST, h_required=H_FORECAST),
        "open_d": [],
        "em_active": False,
        "sim": {"passed": True},
        "pillow_worst": D("20000"),
        "overdue_risks": [],
        "has_debts": False,
        "debt_total": D("0"),
        "next_regular": D("0"),
        "credits": [],
        "pillow_target": D("10000"),
        "passed": True,
        "cashback_date": "",
        "month_norm_total": D("10000"),
        "month_norms": {(2027, 1): D("10000")},
        "monthly": monthly_value(),
    }
    ctx.update(over)
    return ctx


class CanonicalLifeTrajectoryTest(unittest.TestCase):
    def _build_monthly(self, need_value=D("800")):
        budget = monthly_budget.budget_record("SYN-B1", "2027-01", D("10000"), D("0"), record_date=AS_OF)
        spent_row = jrow("SYN-R1", AS_OF, "REG", "12000")
        need_fn = lambda day: need_value
        income = INCOME_IN_MONTH
        m = dashboard.build_monthly_dashboard(
            [budget, spent_row], budget_model(), D("0"), AS_OF, D("50000"), {},
            D("20000"), need_fn, income, calendar_rows=[],
        )
        return m, need_fn

    def test_liquidity_uses_real_need_when_budget_overrun(self):
        m, need_fn = self._build_monthly(D("800"))
        self.assertEqual(m["remaining"], D("0"))
        self.assertEqual(m["overrun"], D("2000"))
        expected = monthly_budget.liquidity_plan(
            D("50000"), {}, START, INCOME_IN_MONTH, need_fn, D("20000")
        )
        self.assertEqual(m["liquidity_minimum"], expected["minimum"])
        self.assertEqual(m["liquidity_minimum_date"], expected["minimum_date"])
        self.assertNotIn("life_schedule", m)
        self.assertNotIn("life_outflow", m)

    def test_liquidity_minimum_matches_base_worksheet_window(self):
        m, need_fn = self._build_monthly(D("800"))
        ws = forecast.build_worksheet(START, H_FORECAST, {}, D("50000"), living_need_fn=need_fn)
        in_window = [
            row for row in ws if date.fromisoformat(row["date"]) <= INCOME_IN_MONTH
        ]
        candidates = [(D("50000"), START)] + [
            (D(str(r["day_min"])), date.fromisoformat(r["date"])) for r in in_window
        ]
        low_val, low_day = min(candidates, key=lambda item: item[0])
        self.assertEqual(m["liquidity_minimum"], low_val)
        self.assertEqual(m["liquidity_minimum_date"], low_day)

    def test_envelope_forecast_worksheet_returns_base_worksheet(self):
        need_fn = lambda day: D("800")
        ws = forecast.build_worksheet(START, H_FORECAST, {}, D("50000"), living_need_fn=need_fn)
        ctx = report_ctx(worksheet=ws, need_fn=need_fn)
        got = dashboard.envelope_forecast_worksheet(ctx)
        self.assertIs(got, ws)
        self.assertEqual(got[0]["living_need"], D("800"))


class MonthlyNewLabelsOutputTest(unittest.TestCase):
    def test_new_labels_and_aligned_amount_column(self):
        text = run_out(dashboard.print_monthly_budget_block, report_ctx())
        lines = text.splitlines()
        for new_label in (
            "Месячный бюджет на жизнь по статистике",
            "Месячный план обязательных платежей",
            "Факт оплат уже закрытых счетов по обязательствам",
            "Остаток обязательств к оплате",
            "Остаток конверта жизни",
        ):
            self.assertTrue(any(l.startswith("  " + new_label) for l in lines), new_label)
        for old_label in (
            "Начальный бюджет жизни",
            "План обязательных платежей",
            "Оплачено по плану обязательств",
            "Остаток к оплате обязательств",
        ):
            self.assertFalse(any(l.startswith("  " + old_label) for l in lines), old_label)
        positions = []
        for label in (
            "На счете сейчас",
            "Месячный бюджет на жизнь по статистике",
            "Месячный план обязательных платежей",
            "Подушка безопасности [сформирована]",
        ):
            line = next(l for l in lines if l.startswith("  " + label))
            rest = line[2 + len(label):]
            positions.append(len(line) - len(rest.lstrip(" ")))
        self.assertEqual(positions, [53] * len(positions))

    def test_life_overrun_extra_amount_row_and_bracket_source(self):
        m = monthly_value(
            remaining=D("0"), overrun=D("2000"), life_spent=D("12000"),
            life_from_extra=D("2000"), life_from_pillow=D("0"),
        )
        text = run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m))
        norm = norm_text(text)
        self.assertRegex(text, r"  Перерасход месячного бюджета на жизнь +2 000\.00 ₽")
        self.assertIn(OVER_EXTRA_TEXT, norm)
        self.assertNotIn("Перерасход месячного бюджета на жизнь:", norm)

    def test_life_overrun_both_and_pillow_bracket_sources(self):
        m_both = monthly_value(
            remaining=D("0"), overrun=D("2000"), life_spent=D("12000"),
            life_from_extra=D("500"), life_from_pillow=D("1500"),
        )
        norm_both = norm_text(run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m_both)))
        self.assertIn("[из дополнительных средств: 500.00 ₽, из подушки: 1 500.00 ₽]", norm_both)
        self.assertRegex(run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m_both)), r"Перерасход месячного бюджета на жизнь +2 000\.00 ₽")

        m_pil = monthly_value(
            remaining=D("0"), overrun=D("2000"), life_spent=D("12000"),
            life_from_extra=D("0"), life_from_pillow=D("2000"),
        )
        norm_pil = norm_text(run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m_pil)))
        self.assertIn("[весь перерасход взят из подушки безопасности]", norm_pil)

    def test_obligation_overrun_same_pair_format(self):
        m = monthly_value(
            obl_overrun=D("500"), obl_from_extra=D("500"), obl_from_pillow=D("0"),
        )
        text = run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m))
        norm = norm_text(text)
        self.assertRegex(text, r"  Перерасход обязательных платежей +500\.00 ₽")
        self.assertIn(OVER_EXTRA_TEXT, norm)
        self.assertNotIn("Перерасход по обязательным платежам:", norm)

    def test_zero_states_still_words_without_zero_sum(self):
        m = monthly_value(
            remaining=D("0"), overrun=D("0"), obl_paid=D("0"), obligations=D("0"),
            available=D("0"), source="envelope",
        )
        text = run_out(dashboard.print_monthly_budget_block, report_ctx(monthly=m))
        norm = norm_text(text)
        self.assertIn("Месячный план обязательных платежей", text)
        self.assertIn("Бюджет жизни на этот месяц израсходован", norm)
        self.assertNotIn("Перерасход месячного бюджета на жизнь", text)
        self.assertIsNone(re.search(r"(?<!\d)0\.00 ₽", text))


class ReportNoMonthsSectionTest(unittest.TestCase):
    def test_full_report_without_months_section_or_surplus(self):
        text = run_out(dashboard.full_report, report_ctx(), budget_model())
        self.assertIn("Доклад", text)
        self.assertIn("Конверт на жизнь", text)
        self.assertNotIn("Прогноз по месяцам", text)
        self.assertNotIn("Сверх подушки", text)
        self.assertNotIn("Это остатки на конец месяца", text)

    def test_both_dashboards_clean_and_prepay_hold_without_zero_sum(self):
        credits = [{"no": "1", "balance": "20000", "rate": "20", "status": "ACTIVE", "payment": "1000"}]
        m = monthly_value(available=D("0"), shortfall=D("0"), source="envelope")
        ws = forecast.build_worksheet(START, H_FORECAST, {}, D("200000"), living_need_fn=lambda day: D("2000"))
        ctx = report_ctx(monthly=m, available=D("9500"), has_debts=True, credits=credits, worksheet=ws, debt_total=D("20000"), next_regular=D("1000"))
        full_text = run_out(dashboard.full_report, ctx, budget_model())
        quick_text = run_out(dashboard.quick_dashboard, ctx, budget_model())
        for text in (full_text, quick_text):
            norm = norm_text(text)
            self.assertNotIn("Прогноз по месяцам", text)
            self.assertNotIn("Доступно для досрочного погашения долга сверх подушки безопасности:", norm)
            self.assertIn("Досрочное погашение лучше отложить", norm)
            self.assertIsNone(re.search(r"(?<!\d)0\.00 ₽", text))


if __name__ == "__main__":
    unittest.main()
