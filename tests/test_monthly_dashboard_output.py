"""Проверки вывода месячного конверта и его связи с лимитами."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import fing  # noqa: E402
import messages  # noqa: E402


AS_OF = date(2027, 1, 15)


def monthly_value(**over):
    value = {
        "opening_budget": Decimal("10000"),
        "life_spent": Decimal("10000"),
        "remaining": Decimal("0"),
        "obligations": Decimal("10000"),
        "available": Decimal("1000"),
        "shortfall": Decimal("0"),
        "source": "envelope",
        "life_schedule": {},
    }
    value.update(over)
    return value


def context(**over):
    ctx = {
        "as_of": AS_OF,
        "start": date(2027, 1, 16),
        "income_date": date(2027, 1, 25),
        "h_forecast": date(2027, 2, 28),
        "available": Decimal("16000"),
        "by_date": {},
        "need_fn": lambda day: Decimal("1000"),
        "pillow_target": Decimal("5000"),
        "monthly": monthly_value(),
    }
    ctx.update(over)
    return ctx


class MonthlyOutputTest(unittest.TestCase):
    def run_block(self, ctx):
        out = io.StringIO()
        with redirect_stdout(out):
            dashboard.print_monthly_budget_block(ctx)
        return out.getvalue()

    def test_output_shows_new_labels_envelope_facts_and_available(self):
        text = self.run_block(context())
        norm = " ".join(text.split())
        self.assertIn("Конверт на жизнь [январь 2027]", text)
        self.assertIn("Месячный бюджет на жизнь по статистике", text)
        self.assertIn("Потрачено из конверта", text)
        self.assertIn("Бюджет жизни на этот месяц израсходован", norm)
        self.assertIn("Остаток обязательств к оплате", text)
        self.assertIn("Подушка безопасности [сформирована]", text)
        self.assertNotIn("Начальный бюджет жизни", text)
        self.assertNotIn("Остаток к оплате обязательств", text)
        self.assertNotIn("[не использовать]", text)
        self.assertRegex(text, r"Доступно для дополнительных расходов +1 000\.00 ₽")
        self.assertNotIn("На жизнь по норме", text)
        self.assertNotIn("Резерв на обычные расходы", text)
        self.assertLess(text.index("Остаток обязательств к оплате"), text.index("Доступно для дополнительных расходов"))

    def test_envelope_forecast_worksheet_uses_need_fn_not_life_schedule(self):
        base = context(need_fn=lambda day: Decimal("1000"))
        base.pop("worksheet", None)
        ws = dashboard.envelope_forecast_worksheet(base)
        self.assertEqual(ws[0]["living_need"], Decimal("1000"))
        self.assertEqual(ws[1]["living_need"], Decimal("1000"))

        base["worksheet"] = ws
        self.assertIs(dashboard.envelope_forecast_worksheet(base), ws)
        self.assertFalse(hasattr(messages, "MONTH_FORECAST_NOTE"))

    def test_shortfall_is_visible_with_next_step(self):
        ctx = context(monthly=monthly_value(
            available=Decimal("0"),
            shortfall=Decimal("2000"),
            fact_pillow_formed=True,
            liquidity_minimum=Decimal("3000"),
        ))
        text = self.run_block(ctx)
        norm = " ".join(text.split())
        self.assertIn("Подушка сейчас в порядке", norm)
        self.assertIn("2 000.00 ₽", norm)
        self.assertIn("Что сделать заранее, чтобы не задеть подушку:", norm)
        self.assertIn("меню Календарь -> Просмотр", norm)
        self.assertNotIn("Отложите дополнительные траты", norm)
        self.assertNotIn("Ограничена", text)
        self.assertNotIn("Доступно для дополнительных расходов", text)

    def test_quick_and_full_use_monthly_block_and_months_section_removed(self):
        ctx = context()
        ctx.update(
            {
                "horizon": SimpleNamespace(incomplete=False),
                "open_d": [],
                "em_active": False,
                "pillow_worst": Decimal("1000"),
                "caps": [],
                "h_emergency": date(2027, 1, 20),
                "sim": {"passed": True},
                "overdue_risks": [],
                "cashback": Decimal("0"),
                "cashback_date": "",
                "passed": True,
                "has_debts": False,
                "worksheet": [{"date": "2027-01-16", "cash_close": Decimal("1000")}],
                "month_norms": {},
                "month_norm_total": Decimal("0"),
            }
        )
        model = {"debt_freshness": "FRESH", "balance_scope": "CONFIRMED"}
        self.assertFalse(hasattr(dashboard, "print_next_section"))
        self.assertFalse(hasattr(dashboard, "monthly_rollout"))
        with mock.patch.object(
            dashboard, "print_monthly_budget_block"
        ) as new_block, mock.patch.object(
            dashboard, "print_envelope_block"
        ) as old_block:
            dashboard.quick_dashboard(ctx, model)
            dashboard.full_report(ctx, model)
        self.assertEqual(new_block.call_count, 2)
        old_block.assert_not_called()


class MonthlyPrepayAndServiceTest(unittest.TestCase):
    def test_prepay_limit_never_exceeds_monthly_available(self):
        ctx = context(
            monthly=monthly_value(available=Decimal("5000"), remaining=Decimal("7000")),
            need_fn=lambda day: Decimal("0"),
            credits=[
                {"no": "1", "balance": "50000", "rate": "0%", "status": "ACTIVE"}
            ],
            worksheet=[{"date": "2027-01-16", "day_min": Decimal("90000")}],
        )
        view = dashboard.resolve_prepay_view(ctx, {"debt_as_of_date": "2027-01-15"})
        self.assertEqual(view["counter"], Decimal("5000"))
        self.assertTrue(all(step["amount"] <= Decimal("5000") for step in view["steps"]))

    def test_run_dashboard_ensures_budget_and_reloads_data(self):
        before_data = ({"data_as_of_date": "2027-01-15"}, [], [], [])
        after_data = ({"data_as_of_date": "2027-01-15"}, [{"type": "BUDGET"}], [], [])
        with mock.patch.object(
            fing, "load_data", side_effect=[before_data, after_data]
        ) as load_mock, mock.patch.object(
            fing.budget_service, "ensure_root_budget", return_value=(0, True)
        ) as ensure_mock, mock.patch.object(
            fing, "warn_if_stale"
        ), mock.patch.object(
            fing.confirm, "read_open_d", return_value=[]
        ), mock.patch.object(
            fing.dashboard, "gather", return_value={"ready": True}
        ) as gather_mock, mock.patch.object(
            fing.dashboard, "quick_dashboard"
        ) as quick_mock:
            code = fing.run_dashboard("прогноз")
        self.assertEqual(code, 0)
        self.assertEqual(ensure_mock.call_count, 1)
        self.assertEqual(load_mock.call_count, 2)
        self.assertEqual(gather_mock.call_count, 1)
        self.assertEqual(quick_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
