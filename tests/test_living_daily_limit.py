"""Дневная сумма на жизнь от нормы окна и реального потолка подушки.

Проверки чистого расчета и пользовательского вывода на круглой синтетике.
"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import forecast  # noqa: E402

D = Decimal


def ev(day_str, kind, amount, flag="", name="SYN"):
    return {
        "date": day_str,
        "type": kind,
        "amount": amount,
        "flag": flag,
        "event": name,
        "lifecycle": "CONFIRMED",
    }


def model_base(**over):
    model = {
        "pil_critical": "0",
        "pil_safe": "0",
        "balance_scope": "CONFIRMED",
        "debt_freshness": "FRESH",
    }
    model.update(over)
    return model


def ctx_for(available, start, income_date, by_date, target, need=None, **over):
    if need is None:
        need = lambda day: D("2000")
    worksheet = forecast.build_worksheet(
        start, income_date, by_date, D(str(available)), living_need_fn=need
    )
    ctx = {
        "as_of": start - timedelta(days=1),
        "start": start,
        "income_date": income_date,
        "h_forecast": income_date,
        "available": D(str(available)),
        "by_date": by_date,
        "target_floor": D("0"),
        "pillow_target": D(str(target)),
        "em_active": False,
        "sim": {"passed": True},
        "caps": [],
        "worksheet": worksheet,
        "credits": [],
        "cashback": D("0"),
        "cashback_date": "",
        "month_norms": {},
        "has_debts": False,
        "horizon": SimpleNamespace(incomplete=False),
    }
    ctx.update(over)
    return ctx


def envelope_out(ctx, model=None, plan=None, columns=88):
    if model is None:
        model = model_base()
    if plan is None:
        plan = dashboard.money_until_income(
            ctx["available"],
            ctx["by_date"],
            lambda day: D("2000"),
            ctx["start"],
            ctx["income_date"],
        )
    buf = io.StringIO()
    with redirect_stdout(buf), mock.patch(
        "shutil.get_terminal_size",
        return_value=SimpleNamespace(columns=columns),
    ):
        dashboard.print_envelope_block(ctx, model, plan)
    return buf.getvalue()


def base_window():
    return {
        "start": date(2027, 1, 11),
        "income": date(2027, 1, 15),
        "by_date": {
            "2027-01-11": [ev("2027-01-11", "ESSENT", "5000", name="Платеж")],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000", name="Зарплата")],
        },
        "target": D("40000"),
    }


class LivingDailyLimitTest(unittest.TestCase):
    def test_norm_wins_when_real_money_plentiful(self):
        w = base_window()
        res = dashboard.living_daily_limit(
            D("60000"), w["by_date"], w["start"], w["income"], D("10000"), w["target"]
        )
        self.assertEqual(res["kind"], "limit")
        self.assertEqual(res["amount"], D("2000.00"))
        self.assertIs(res["below_norm"], False)

    def test_real_money_lowers_daily_amount_below_norm(self):
        w = base_window()
        res = dashboard.living_daily_limit(
            D("50000"), w["by_date"], w["start"], w["income"], D("10000"), w["target"]
        )
        self.assertEqual(res["kind"], "limit")
        self.assertEqual(res["amount"], D("1250.00"))
        self.assertIs(res["below_norm"], True)

    def test_floor_to_kopecks_exact_boundary(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 31)
        by_date = {"2027-01-11": [ev("2027-01-11", "ESSENT", "5000")]}
        res = dashboard.living_daily_limit(
            D("60000"), by_date, start, end, D("15000"), D("40000")
        )
        self.assertEqual(res["kind"], "limit")
        self.assertEqual(res["amount"], D("714.28"))
        self.assertEqual(res["amount"], (D("15000") / D("21")).quantize(D("0.01"), rounding=ROUND_FLOOR))
        ws_safe = forecast.build_worksheet(
            start, end, by_date, D("60000"), living_need_fn=lambda day: res["amount"]
        )
        self.assertGreaterEqual(min(r["day_min"] for r in ws_safe), D("40000"))
        ws_next = forecast.build_worksheet(
            start, end, by_date, D("60000"),
            living_need_fn=lambda day: res["amount"] + D("0.01"),
        )
        self.assertLess(min(r["day_min"] for r in ws_next), D("40000"))

    def test_income_day_pre_income_outflow_point_checked(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-11": [ev("2027-01-11", "ESSENT", "5000")],
            "2027-01-15": [
                ev("2027-01-15", "ESSENT", "12000", name="Платеж утром"),
                ev("2027-01-15", "INCOME", "20000", name="Зарплата"),
            ],
        }
        res = dashboard.living_daily_limit(
            D("60000"), by_date, start, end, D("50000"), D("40000")
        )
        self.assertEqual(res["kind"], "limit")
        self.assertEqual(res["amount"], D("750.00"))
        self.assertIs(res["below_norm"], True)
        ws = forecast.build_worksheet(
            start, end, by_date, D("60000"), living_need_fn=lambda day: res["amount"]
        )
        self.assertEqual(min(r["day_min"] for r in ws), D("40000"))
        self.assertEqual(ws[-1]["cash_after_scheduled"], D("40000"))

    def test_early_income_and_deferred_outflows_respected_by_engine(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-12": [
                ev("2027-01-12", "INCOME", "10000", flag="income_timing=EARLY_CONFIRMED"),
                ev("2027-01-12", "DEBT", "4000", flag="pay_after_income=true"),
            ],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000")],
        }
        res = dashboard.living_daily_limit(
            D("48000"), by_date, start, end, D("50000"), D("40000")
        )
        self.assertEqual(res["kind"], "limit")
        self.assertLess(res["amount"], D("10000"))
        ws = forecast.build_worksheet(
            start, end, by_date, D("48000"), living_need_fn=lambda day: res["amount"]
        )
        self.assertGreaterEqual(min(r["day_min"] for r in ws), D("40000"))
        ws_up = forecast.build_worksheet(
            start, end, by_date, D("48000"),
            living_need_fn=lambda day: res["amount"] + D("0.01"),
        )
        self.assertLess(min(r["day_min"] for r in ws_up), D("40000"))

    def test_overdue_mandatory_reserved_like_converge_obligations(self):
        w = base_window()
        overdue_row = ev("2027-01-10", "DEBT", "3500", name="Просрочка")
        by_over = dict(w["by_date"])
        by_over["2027-01-10"] = [overdue_row]
        res_over = dashboard.living_daily_limit(
            D("60000"), by_over, w["start"], w["income"], D("10000"), w["target"]
        )
        by_day1 = dict(w["by_date"])
        by_day1["2027-01-11"] = w["by_date"]["2027-01-11"] + [
            ev("2027-01-11", "DEBT", "3500", name="Тот же платеж в день 1")
        ]
        res_day1 = dashboard.living_daily_limit(
            D("60000"), by_day1, w["start"], w["income"], D("10000"), w["target"]
        )
        self.assertEqual(res_over, res_day1)
        plan_over = dashboard.money_until_income(
            D("60000"), by_over, lambda day: D("2000"), w["start"], w["income"]
        )
        plan_day1 = dashboard.money_until_income(
            D("60000"), by_day1, lambda day: D("2000"), w["start"], w["income"]
        )
        self.assertEqual(plan_over["obligations"], plan_day1["obligations"])

    def test_tight_kind_when_cushion_intact_but_margin_below_kopeck(self):
        w = base_window()
        res = dashboard.living_daily_limit(
            D("45000"), w["by_date"], w["start"], w["income"], D("10000"), w["target"]
        )
        self.assertEqual(res["kind"], "tight")
        self.assertEqual(res["min_amount"], D("40000"))
        self.assertEqual(res["date"], "2027-01-11")

    def test_structural_kind_reports_worst_day_and_exact_gap(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-12": [ev("2027-01-12", "ESSENT", "18500")],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000")],
        }
        res = dashboard.living_daily_limit(
            D("50000"), by_date, start, end, D("10000"), D("40000")
        )
        self.assertEqual(res["kind"], "structural")
        self.assertEqual(res["min_amount"], D("31500"))
        self.assertEqual(res["gap"], D("8500"))
        self.assertEqual(res["date"], "2027-01-12")

    def test_zero_norm_total_skips_daily_amount_without_blaming_cushion(self):
        w = base_window()
        res_zero = dashboard.living_daily_limit(
            D("90000"), w["by_date"], w["start"], w["income"], D("0"), w["target"]
        )
        res_pos = dashboard.living_daily_limit(
            D("90000"), w["by_date"], w["start"], w["income"], D("10000"), w["target"]
        )
        self.assertEqual(res_zero["kind"], "skip")
        self.assertEqual(res_pos["kind"], "limit")

    def test_randomized_limits_hold_cushion_target_in_real_worksheet(self):
        import random

        rng = random.Random(20261224)
        produced = 0
        start = date(2027, 1, 10)
        for _ in range(150):
            n = rng.randint(1, 25)
            end = start + timedelta(days=n - 1)
            available = D(rng.randint(20, 120)) * D("1000")
            target = D(rng.choice([10000, 20000, 30000]))
            norm_total = D(rng.randint(5, 40)) * D("1000")
            by_date = {}
            for k in range(n):
                ds = (start + timedelta(days=k)).isoformat()
                rows = []
                if rng.random() < 0.25:
                    rows.append(ev(ds, "ESSENT", str(D(rng.randint(1, 15)) * D("500"))))
                if rng.random() < 0.12:
                    rows.append(ev(ds, "INCOME", str(D(rng.randint(5, 30)) * D("1000"))))
                if rows:
                    by_date[ds] = rows
            res = dashboard.living_daily_limit(
                available, by_date, start, end, norm_total, target
            )
            if res["kind"] != "limit":
                continue
            produced += 1
            norm_daily = norm_total / D(n)
            self.assertLessEqual(res["amount"], norm_daily)
            ws = forecast.build_worksheet(
                start, end, by_date, available, living_need_fn=lambda day, v=res["amount"]: v
            )
            self.assertGreaterEqual(min(r["day_min"] for r in ws), target)
        self.assertGreater(produced, 20)


class LivingDailyOutputTest(unittest.TestCase):
    def test_daily_row_shown_with_norm_amount(self):
        w = base_window()
        ctx = ctx_for(D("60000"), w["start"], w["income"], w["by_date"], w["target"])
        out = envelope_out(ctx)
        self.assertIn(f"  {'На жизнь в день':32s} 2 000.00 ₽", out)
        self.assertIn("На жизнь по норме до дохода", out)
        self.assertNotIn("Сумма ниже нормы", out)

    def test_below_norm_note_printed_only_when_money_caps_limit(self):
        w = base_window()
        ctx = ctx_for(D("50000"), w["start"], w["income"], w["by_date"], w["target"])
        out = envelope_out(ctx)
        flat = " ".join(out.split())
        self.assertIn(f"  {'На жизнь в день':32s} 1 250.00 ₽", out)
        self.assertIn(
            "Сумма ниже нормы, чтобы после всех платежей подушка безопасности "
            "не опускалась ниже целевой [40 000.00 ₽].",
            flat,
        )

    def test_tight_scenario_prints_explanation_instead_of_zero(self):
        w = base_window()
        ctx = ctx_for(D("45000"), w["start"], w["income"], w["by_date"], w["target"])
        out = envelope_out(ctx)
        flat = " ".join(out.split())
        self.assertNotIn("На жизнь в день", out)
        self.assertIn(
            "Свободных денег на жизнь сверх подушки не осталось. На 11.01.2027 "
            "после платежей останется 40 000.00 ₽ при целевой [40 000.00 ₽], "
            "и любой расход здесь уже съедает подушку.",
            flat,
        )
        self.assertIn("На 11.01.2027 после платежей", flat)

    def test_structural_scenario_prints_gap_date_and_view_step(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-12": [ev("2027-01-12", "ESSENT", "18500")],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000", name="Зарплата")],
        }
        ctx = ctx_for(D("50000"), start, end, by_date, D("40000"))
        out = envelope_out(ctx)
        flat = " ".join(out.split())
        self.assertNotIn("На жизнь в день", out)
        self.assertIn(
            "Обязательные платежи сами по себе опускают подушку ниже целевой: "
            "12.01.2027 на счете будет 31 500.00 ₽ вместо [40 000.00 ₽], "
            "не хватает 8 500.00 ₽.",
            flat,
        )
        self.assertIn("Проверьте платежи и даты доходов: меню Календарь -> Просмотр.", flat)
        self.assertNotIn("в день 12.01.2027", flat)

    def test_no_income_header_label_and_window_note(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 31)
        by_date = {"2027-01-11": [ev("2027-01-11", "ESSENT", "5000")]}
        ctx = ctx_for(D("60000"), start, end, by_date, D("40000"))
        plan = {"obligations": D("5000"), "living": D("15000")}
        out = envelope_out(ctx, plan=plan)
        flat = " ".join(out.split())
        self.assertIn(
            "Деньги до 31.01.2027 [доход в календаре не указан, расчет на 21 день]:",
            out,
        )
        self.assertNotIn("Деньги до ближайшего дохода", out)
        self.assertIn("На жизнь по норме за период", out)
        self.assertNotIn("На жизнь по норме до дохода", out)
        self.assertIn(f"  {'На жизнь в день':32s} 714.28 ₽", out)
        self.assertNotIn("Сумма ниже нормы", out)
        self.assertIn(
            "Лимит посчитан до конца прогноза [31.01.2027]. Добавьте доход через "
            "меню Календарь -> Запланировать событие - и дневная сумма "
            "пересчитается уже до него.",
            flat,
        )

    def test_tight_and_structural_without_income_add_income_step(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 20)
        by_tight = {"2027-01-11": [ev("2027-01-11", "ESSENT", "5000")]}
        ctx_tight = ctx_for(D("45000"), start, end, by_tight, D("40000"))
        out_tight = envelope_out(ctx_tight)
        self.assertIn("Свободных денег на жизнь сверх подушки не осталось.", out_tight)
        self.assertIn("меню Календарь -> Запланировать событие.", " ".join(out_tight.split()))

        by_struct = {"2027-01-11": [ev("2027-01-11", "ESSENT", "25000")]}
        ctx_struct = ctx_for(D("60000"), start, end, by_struct, D("40000"))
        out_struct = envelope_out(ctx_struct)
        self.assertIn("Обязательные платежи сами по себе опускают подушку ниже целевой", out_struct)
        flat_struct = " ".join(out_struct.split())
        self.assertIn("меню Календарь -> Просмотр.", flat_struct)
        self.assertIn("меню Календарь -> Запланировать событие.", flat_struct)

    def test_emergency_mode_hides_daily_limit(self):
        w = base_window()
        ctx_base = ctx_for(D("60000"), w["start"], w["income"], w["by_date"], w["target"])
        base_out = envelope_out(ctx_base)
        self.assertIn("На жизнь в день", base_out)
        ctx_em = ctx_for(
            D("60000"), w["start"], w["income"], w["by_date"], w["target"],
            em_active=True,
        )
        out_em = envelope_out(ctx_em)
        self.assertNotIn("На жизнь в день", out_em)
        self.assertNotIn("Свободных денег на жизнь", out_em)

    def test_hg02_unknown_balance_hides_limit_but_hg01_keeps_it(self):
        w = base_window()
        ctx_unknown = ctx_for(D("60000"), w["start"], w["income"], w["by_date"], w["target"])
        out_ok = envelope_out(ctx_unknown, model=model_base(balance_scope="CONFIRMED"))
        self.assertIn("На жизнь в день", out_ok)
        out_unknown = envelope_out(ctx_unknown, model=model_base(balance_scope="UNKNOWN"))
        self.assertNotIn("На жизнь в день", out_unknown)
        self.assertNotIn("Свободных денег на жизнь", out_unknown)

        ctx_stale = ctx_for(D("60000"), w["start"], w["income"], w["by_date"], w["target"])
        out_stale = envelope_out(ctx_stale, model=model_base(debt_freshness="STALE"))
        self.assertIn("На жизнь в день", out_stale)

    def test_shortage_envelopes_still_shows_real_daily_limit_after_short_row(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-11": [ev("2027-01-11", "ESSENT", "5000")],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000", name="Зарплата")],
        }
        ctx = ctx_for(D("60000"), start, end, by_date, D("40000"))
        plan = {"obligations": D("5000"), "living": D("100000")}
        out = envelope_out(ctx, plan=plan)
        self.assertIn("Не хватает", out)
        self.assertIn("На жизнь в день", out)
        self.assertIn("3 750.00 ₽", out)
        self.assertIn("Сумма ниже нормы", out)
        self.assertLess(out.index("Не хватает"), out.index("На жизнь в день"))
        self.assertNotIn("Подушка безопасности:", out)

    def test_narrow_terminal_wraps_notes_and_keeps_brackets_intact(self):
        start = date(2027, 1, 11)
        end = date(2027, 1, 15)
        by_date = {
            "2027-01-12": [ev("2027-01-12", "ESSENT", "18500")],
            "2027-01-15": [ev("2027-01-15", "INCOME", "20000", name="Зарплата")],
        }
        ctx = ctx_for(D("50000"), start, end, by_date, D("40000"))
        plan = {"obligations": D("18500"), "living": D("10000")}
        buf = io.StringIO()
        with redirect_stdout(buf):
            dashboard.print_living_daily_block(ctx, model_base(), plan, width=60)
        out = buf.getvalue()
        self.assertTrue(out.strip())
        for line in out.splitlines():
            self.assertLessEqual(len(line), 60, line)
            self.assertNotIn("(", line)
            self.assertNotIn(")", line)
            self.assertNotIn(chr(0), line)
        self.assertIn("[40 000.00 ₽]", out)
        self.assertIn("31 500.00 ₽", " ".join(out.split()))

    def test_quick_dashboard_and_full_report_show_daily_row_once(self):
        model = {
            "data_as_of_date": "2027-01-10",
            "balance_scope": "ALL",
            "debt_freshness": "FRESH",
            "l_norm_food": "30000",
            "l_norm_household": "0",
            "l_norm_health": "0",
            "l_norm_care": "0",
            "food_aliases": ["synfood"],
            "household_aliases": [],
            "health_aliases": [],
            "care_aliases": [],
            "rare_service_categories": [],
            "pil_critical": "0",
            "pil_safe": "0",
            "survival_floor": "400",
            "arithmetic_residual_tolerance": "1.00",
            "min_cash_required": "0",
        }
        journal = [{"id": "SYN-1", "date": "2027-01-10", "balance": "60000.00", "cashback": ""}]
        cal = [
            ev("2027-01-11", "ESSENT", "5000", name="Платеж"),
            ev("2027-01-15", "INCOME", "20000", name="Зарплата"),
        ]
        credits = []
        ctx = dashboard.gather(model, journal, cal, credits, [])
        for fn in (dashboard.quick_dashboard, dashboard.full_report):
            buf = io.StringIO()
            with redirect_stdout(buf), mock.patch(
                "shutil.get_terminal_size",
                return_value=SimpleNamespace(columns=88),
            ):
                if fn is dashboard.full_report:
                    fn(ctx, model, [])
                else:
                    fn(ctx, model)
            out = buf.getvalue()
            self.assertEqual(out.count("Доступно для дополнительных расходов"), 1)
            self.assertRegex(
                out,
                r"Доступно для дополнительных расходов +[0-9 ]+\.[0-9]{2} ₽",
            )
            self.assertIn("Остаток конверта жизни", out)
            self.assertNotIn("На жизнь в день", out)
            self.assertNotIn("На жизнь по норме", out)


if __name__ == "__main__":
    unittest.main()
