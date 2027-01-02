"""Досрочное погашение по единой подушке: цель, счетчик, очередь, факт банка.

Синтетика в формате реальных таблиц во временных каталогах; живые data/
не читаются. План и счетчик от даты внесения по худшему дню горизонта.
"""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402
import debt  # noqa: E402
import prepay  # noqa: E402


class PureCalcTest(unittest.TestCase):
    """Чистые расчеты: проценты, допуск, слово дней, цель и счетчик."""

    def test_loan_interest_estimate_days_and_rate(self):
        est = debt.loan_interest_estimate(
            Decimal("10000.00"), "36.5%", date(2026, 12, 14), date(2026, 12, 24)
        )
        self.assertEqual(est, Decimal("100"))
        self.assertEqual(
            debt.loan_interest_estimate("10000", "36.5", "2026-12-14", "2026-12-24"),
            Decimal("100"),
        )
        self.assertEqual(
            debt.loan_interest_estimate(
                "10000", "36.5%", date(2026, 12, 24), date(2026, 12, 24)
            ),
            Decimal("0"),
        )

    def test_payoff_tolerance_floor_and_rate(self):
        self.assertEqual(debt.payoff_tolerance(Decimal("10000")), Decimal("100"))
        self.assertEqual(debt.payoff_tolerance(Decimal("500000")), Decimal("250"))

    def test_days_word_pluralization(self):
        cases = {
            1: "день", 21: "день", 31: "день",
            2: "дня", 4: "дня", 22: "дня",
            0: "дней", 5: "дней", 11: "дней", 14: "дней", 25: "дней",
        }
        for n, expected in cases.items():
            with self.subTest(n=n):
                self.assertEqual(dashboard.days_word(n), expected)

    def test_next_month_rollover(self):
        self.assertEqual(dashboard.next_month(2026, 12), (2027, 1))
        self.assertEqual(dashboard.next_month(2027, 6), (2027, 7))

    def test_monthly_obligations_next_month_and_abs(self):
        events = [
            {"date": "2027-01-05", "type": "ESSENT", "amount": "-12000.00"},
            {"date": "2027-01-10", "type": "DEBT", "amount": "-8000.00"},
            {"date": "2027-01-12", "type": "INCOME", "amount": "50000.00"},
            {"date": "2027-02-05", "type": "ESSENT", "amount": "-99000.00"},
            {"date": "2026-12-05", "type": "ESSENT", "amount": "-77000.00"},
        ]
        self.assertEqual(
            dashboard.monthly_obligations(events, (2027, 1)), Decimal("20000.00")
        )
        self.assertEqual(
            dashboard.pillow_target(Decimal("30000"), Decimal("10000")),
            Decimal("35000"),
        )

    def test_counter_ignores_days_before_target_and_finds_lowest(self):
        worksheet = [
            {"date": "2026-12-23", "day_min": Decimal("10000")},
            {"date": "2026-12-24", "day_min": Decimal("55000")},
            {"date": "2027-01-13", "day_min": Decimal("40000")},
            {"date": "2027-01-14", "day_min": Decimal("46000")},
        ]
        target_day = date(2026, 12, 24)
        target = Decimal("32500")
        self.assertEqual(
            dashboard.prepay_counter(worksheet, target_day, target),
            Decimal("7500"),
        )
        self.assertTrue(dashboard.pillow_formed(worksheet, target_day, target))
        self.assertEqual(
            dashboard.prepay_counter(worksheet, target_day, Decimal("40000")),
            Decimal("0"),
        )
        self.assertTrue(
            dashboard.pillow_formed(worksheet, target_day, Decimal("40000"))
        )

    def test_pillow_not_formed_and_counter_zero(self):
        worksheet = [{"date": "2027-01-10", "day_min": Decimal("30000")}]
        target_day = date(2026, 12, 24)
        self.assertEqual(
            dashboard.prepay_counter(worksheet, target_day, Decimal("32500")),
            Decimal("0"),
        )
        self.assertFalse(
            dashboard.pillow_formed(worksheet, target_day, Decimal("32500"))
        )
        self.assertFalse(dashboard.pillow_formed([], target_day, Decimal("1")))

    def test_prepay_plan_queue_interest_and_partial_tail(self):
        loans = [
            {
                "no": "4 в очереди", "balance": "40000.00",
                "rate": "0%", "status": "ACTIVE",
            },
            {"no": "3 в очереди", "balance": "7000.00", "rate": "0%", "status": "CLOSED"},
            {"no": "2 в очереди", "balance": "5000.00", "rate": "0%", "status": "ACTIVE"},
            {
                "no": "1 в очереди", "balance": "10000.00",
                "rate": "36.5%", "status": "ACTIVE",
            },
        ]
        steps = dashboard.prepay_plan(
            Decimal("40000"),
            loans,
            date(2026, 12, 24),
            date(2026, 12, 14),
        )
        self.assertEqual(
            [s["name"] for s in steps],
            ["1 в очереди", "2 в очереди", "4 в очереди"],
        )
        self.assertEqual(steps[0]["interest"], Decimal("100"))
        self.assertEqual(steps[0]["payoff_est"], Decimal("10100.00"))
        self.assertEqual(steps[0]["tol"], Decimal("100"))
        self.assertTrue(steps[0]["full_close"])
        self.assertEqual(steps[0]["amount"], Decimal("10100.00"))
        self.assertEqual(steps[0]["body"], Decimal("10000.00"))
        self.assertEqual(steps[1]["amount"], Decimal("5000.00"))
        self.assertFalse(steps[2]["full_close"])
        self.assertEqual(steps[2]["amount"], Decimal("24900.00"))
        self.assertEqual(steps[2]["body"], Decimal("40000.00"))

    def test_prepay_plan_stops_when_counter_exhausted(self):
        loans = [
            {"no": "1 в очереди", "balance": "10000.00", "rate": "0%", "status": "ACTIVE"},
            {"no": "2 в очереди", "balance": "5000.00", "rate": "0%", "status": "ACTIVE"},
        ]
        steps = dashboard.prepay_plan(
            Decimal("8000"), loans, date(2026, 12, 24), date(2026, 12, 24)
        )
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["name"], "1 в очереди")
        self.assertEqual(steps[0]["amount"], Decimal("8000.00"))
        self.assertFalse(steps[0]["full_close"])
        self.assertEqual(
            dashboard.prepay_plan(
                Decimal("0"), loans, date(2026, 12, 24), date(2026, 12, 24)
            ),
            [],
        )


class BlockRenderTest(unittest.TestCase):
    """Текст дашборда: заголовок дохода, подушка, план, очередь столбиком."""

    def setUp(self):
        p = mock.patch("shutil.get_terminal_size",
            return_value=SimpleNamespace(columns=88),
        )
        p.start()
        self.addCleanup(p.stop)

    def _model(self):
        return {
            "pil_critical": "0",
            "pil_safe": "0",
            "debt_freshness": "FRESH",
            "balance_scope": "CONFIRMED",
            "debt_as_of_date": "2026-12-24",
        }

    def _ctx(self, **over):
        ctx = {
            "as_of": date(2026, 12, 24),
            "start": date(2026, 12, 25),
            "income_date": date(2027, 1, 14),
            "available": Decimal("90000"),
            "target_floor": Decimal("0"),
            "by_date": {
                "2027-01-14": [
                    {
                        "date": "2027-01-14", "type": "INCOME",
                        "event": "синтдоход", "amount": "50000",
                    }
                ]
            },
            "em_active": False,
            "sim": {"passed": True},
            "worksheet": [
                {"date": "2026-12-24", "day_min": Decimal("80000")},
                {"date": "2027-01-13", "day_min": Decimal("70000")},
            ],
            "pillow_target": Decimal("60000"),
            "month_norm_total": Decimal("10000"),
            "has_debts": True,
            "credits": [
                {"no": "1 в очереди", "balance": "10000.00", "rate": "0%", "status": "ACTIVE"}
            ],
            "h_emergency": date(2027, 1, 1),
            "horizon": SimpleNamespace(
                incomplete=False,
                h_forecast=date(2027, 1, 31),
                h_required=date(2027, 1, 31),
            ),
            "open_d": [],
        }
        ctx.update(over)
        return ctx

    def _capture(self, fn, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = fn(*args)
        return result, buf.getvalue()

    def test_envelope_income_title_and_pillow_block(self):
        ctx = self._ctx()
        plan = {"obligations": Decimal("0"), "living": Decimal("0")}
        _, out = self._capture(dashboard.print_envelope_block, ctx, self._model(), plan)
        self.assertIn(
            "Деньги до ближайшего дохода [синтдоход 14.01.2027, через 21 день]:",
            out,
        )
        self.assertIn("Подушка безопасности:", out)
        self.assertIn("Цель", out)
        self.assertIn("60 000.00 ₽", out)
        self.assertIn("сформирована", out)
        self.assertNotIn("не сформирована", out)
        self.assertNotIn("ENVELOPE_PREPAY_ARROW", out)

    def test_envelope_title_fallback_and_not_formed(self):
        ctx = self._ctx(
            by_date={},
            income_date=date(2026, 12, 26),
            start=date(2026, 12, 25),
            worksheet=[{"date": "2026-12-24", "day_min": Decimal("50000")}],
        )
        plan = {"obligations": Decimal("0"), "living": Decimal("0")}
        _, out = self._capture(dashboard.print_envelope_block, ctx, self._model(), plan)
        self.assertIn(
            "Деньги до 26.12.2026 [доход в календаре не указан, расчет на 2 дня]:",
            out,
        )
        self.assertNotIn(
            "Деньги до ближайшего дохода [доход в календаре не указан",
            out,
        )
        self.assertIn("На жизнь по норме за период", out)
        self.assertNotIn("На жизнь по норме до дохода", out)
        self.assertIn("не сформирована", out)

    def test_format_queue_lines_column_arrows_and_brackets(self):
        rows = [
            {"no": "2 в очереди", "balance": "25000.50", "status": "ACTIVE"},
            {"no": "3 в очереди", "balance": "900.00", "status": "CLOSED"},
            {"no": "1 в очереди", "balance": "10000.00", "status": "ACTIVE"},
        ]
        lines = dashboard.format_queue_lines(rows)
        self.assertEqual(
            lines,
            [
                "  №1 в очереди [10 000.00 ₽] ->",
                "  №2 в очереди [25 000.50 ₽]",
            ],
        )
        for line in lines:
            self.assertNotIn("(", line)
            self.assertNotIn("→", line)

    def test_print_prepay_block_positive_partial_and_footer(self):
        ctx = self._ctx()
        view, out = self._capture(dashboard.print_prepay_block, ctx, self._model())
        self.assertEqual(view["counter"], Decimal("10000"))
        self.assertIn(
            "Доступно для досрочного погашения долга сверх подушки безопасности: 10 000.00 ₽",
            out,
        )
        self.assertIn("Рекомендуемая дата внесения: 24.12.2026", out)
        self.assertIn("План внесения по очереди:", out)
        self.assertIn(
            "  1. №1 в очереди [10 000.00 ₽]: внести 10 000.00 ₽ [закрывает кредит полностью]",
            out,
        )
        self.assertIn(
            "После внесения этой суммы в день с минимальной кассой [13.01.2027] "
            "подушка безопасности не опускается ниже целевой [60 000.00 ₽].",
            " ".join(out.split()),
        )
        self.assertNotIn("досрочк", out.lower())
        self.assertNotIn("→", out)

    def test_print_prepay_block_partial_tag_and_debt_block_gate(self):
        ctx = self._ctx(
            worksheet=[{"date": "2026-12-26", "day_min": Decimal("68000")}],
            credits=[
                {
                    "no": "1 в очереди", "balance": "10000.00",
                    "rate": "0%", "status": "ACTIVE",
                },
                {
                    "no": "2 в очереди", "balance": "50000.00",
                    "rate": "0%", "status": "ACTIVE",
                },
            ],
        )
        _, out = self._capture(dashboard.print_prepay_block, ctx, self._model())
        self.assertIn(
            "1. №1 в очереди [10 000.00 ₽]: внести 8 000.00 ₽ [частичное погашение]",
            out,
        )
        self.assertIn("в день с минимальной кассой [26.12.2026]", out)

        _, frozen_out = self._capture(
            dashboard.print_debt_block, ctx, self._model(), "HG-01"
        )
        self.assertIn("Досрочное погашение", frozen_out)
        self.assertNotIn("План внесения", frozen_out)

    def test_zero_counter_below_pillow_target_prints_gap_reason(self):
        ctx = self._ctx(
            worksheet=[{"date": "2026-12-25", "day_min": Decimal("59000")}],
            credits=[
                {
                    "no": "1 в очереди", "balance": "10000.00",
                    "rate": "0%", "status": "ACTIVE",
                }
            ],
        )
        view, out = self._capture(dashboard.print_prepay_block, ctx, self._model())
        self.assertEqual(view["counter"], Decimal("0"))
        self.assertIn("Досрочное погашение откладывается", out)
        self.assertIn("1 000.00 ₽", out)
        self.assertNotIn("План внесения", out)
        self.assertNotIn("Доступно для досрочного", out)
        self.assertNotRegex(out, r"(?<!\d)0\.00 ₽")


JOURNAL = [
    "## 1. JOURNAL",
    "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
    "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
    "| SYN-20261224-01|2026-12-24|-|REG|продукты|Еда|1000.00|||90000.00||| |",
    "| SYN-20261224-CONF|2026-12-24|+|INFO|balance_confirmation|-|0.00|||90000.00|||x|",
]
CREDITS = [
    "## 2. CREDITS",
    "| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|",
    "| ---|---|---|---|---|---|---|---|---|",
    "| 1 в очереди|10000.00|1000.00|0%|2027-01-16|2027-12-16|TERM_REDUCTION|ACTIVE|-|",
    "| 2 в очереди|5000.00|500.00|0%|2027-01-16|2027-06-16|TERM_REDUCTION|ACTIVE|-|",
]
MODEL_SECTION = [
    "",
    "## 4. MODEL",
    "",
    "### 4.1. Параметры",
    "| Parameter|Value|",
    "| ---|---|",
    "| DebtFreshness|FRESH|",
    "| DebtAsOfDate|2026-12-24|",
    "",
    "=== END USER DATA ===",
]


class RunPrepayFlowTest(unittest.TestCase):
    """Поток команды погашения: план, факт банка, отмена без записи, фиксация."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"
        self.lines = JOURNAL + CREDITS + MODEL_SECTION
        p = mock.patch("shutil.get_terminal_size",
            return_value=SimpleNamespace(columns=88),
        )
        p.start()
        self.addCleanup(p.stop)
        self.model = {
            "debt_freshness": "FRESH",
            "balance_scope": "CONFIRMED",
            "debt_as_of_date": "2026-12-24",
        }
        self.ctx = {
            "as_of": date(2026, 12, 24),
            "em_active": False,
            "horizon": SimpleNamespace(
                incomplete=False,
                h_forecast=date(2027, 1, 31),
                h_required=date(2027, 1, 31),
            ),
            "open_d": [],
            "h_emergency": date(2027, 1, 1),
            "worksheet": [
                {"date": "2026-12-24", "day_min": Decimal("80000")},
                {"date": "2027-01-10", "day_min": Decimal("80000")},
            ],
            "pillow_target": Decimal("50000"),
            "credits": [
                {"no": "1 в очереди", "balance": "10000.00", "rate": "0%", "status": "ACTIVE"},
                {"no": "2 в очереди", "balance": "5000.00", "rate": "0%", "status": "ACTIVE"},
            ],
            "has_debts": True,
            "current_floor": Decimal("80000"),
            "next_regular": Decimal("1500"),
            "pillow_worst": Decimal("80000"),
            "target_floor": Decimal("50000"),
        }

    def _write_source(self):
        self.src.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        return self.src.read_bytes()

    def _run(self, inputs, publish_rc=0):
        before = self._write_source()
        out = io.StringIO()
        with mock.patch.object(
            prepay, "load_tables", return_value=(self.model, [], [], [])
        ), mock.patch.object(
            prepay.confirm, "read_open_d", return_value=[]
        ), mock.patch.object(
            prepay.dashboard, "gather", return_value=self.ctx
        ), mock.patch(
            "builtins.input", side_effect=inputs
        ), mock.patch(
            "publication.publish", return_value=publish_rc
        ) as publish, contextlib.redirect_stdout(out):
            rc = prepay.run(self.root)
        unchanged = self.src.read_bytes() == before
        return rc, out.getvalue(), unchanged, publish

    def test_cancel_first_question_keeps_file(self):
        rc, out, unchanged, publish = self._run(["н"])
        self.assertEqual(rc, 1)
        self.assertTrue(unchanged)
        publish.assert_not_called()
        self.assertIn(
            "Доступно для досрочного погашения долга сверх подушки безопасности: 30 000.00 ₽",
            out,
        )
        self.assertNotIn("Будет записано в журнал", out)

    def test_cancel_final_question_keeps_file(self):
        rc, _out, unchanged, publish = self._run(["д", "6000", "2000", "н"])
        self.assertEqual(rc, 1)
        self.assertTrue(unchanged)
        publish.assert_not_called()

    def test_all_skipped_keeps_file(self):
        rc, out, unchanged, publish = self._run(["д", "0", "пропустить"])
        self.assertEqual(rc, 1)
        self.assertTrue(unchanged)
        publish.assert_not_called()
        self.assertNotIn("Будет записано в журнал", out)

    def test_bad_and_negative_reprompt_then_back_cancels(self):
        rc, out, unchanged, publish = self._run(
            ["д", "мусор", "-5", "0", "выход"]
        )
        self.assertEqual(rc, 1)
        self.assertTrue(unchanged)
        publish.assert_not_called()
        self.assertIn("мусор", out)

    def test_back_at_fact_prompt_cancels_whole_run(self):
        rc, _out, unchanged, publish = self._run(["д", "6000", "отмена"])
        self.assertEqual(rc, 1)
        self.assertTrue(unchanged)
        publish.assert_not_called()

    def test_gate_refuses_before_questions(self):
        self.ctx["em_active"] = True
        before = self._write_source()
        out = io.StringIO()
        with mock.patch.object(
            prepay, "load_tables", return_value=(self.model, [], [], [])
        ), mock.patch.object(
            prepay.confirm, "read_open_d", return_value=[]
        ), mock.patch.object(
            prepay.dashboard, "gather", return_value=self.ctx
        ), mock.patch(
            "builtins.input"
        ) as inp, mock.patch(
            "publication.publish", return_value=0
        ) as publish, contextlib.redirect_stdout(out):
            rc = prepay.run(self.root)
        self.assertEqual(rc, 1)
        inp.assert_not_called()
        publish.assert_not_called()
        self.assertEqual(self.src.read_bytes(), before)
        self.assertTrue(out.getvalue().strip())

    def test_two_facts_two_debt_rows_balance_chain_credits_stale(self):
        rc, out, unchanged, publish = self._run(["д", "6000", "2000", "д"])
        self.assertEqual(rc, 0)
        self.assertFalse(unchanged)
        publish.assert_called_once_with(self.root)

        text = self.src.read_text(encoding="utf-8")
        lines = text.splitlines()
        debt_rows = []
        credit_rows = {}
        freshness_val = None
        for line in lines:
            if not line.strip().startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells[0] == "DebtFreshness":
                freshness_val = cells[1]
            elif len(cells) >= 13 and cells[3] == "DEBT" and cells[1] == "2026-12-24":
                debt_rows.append(cells)
            elif cells[0] in ("1 в очереди", "2 в очереди") and len(cells) == 9:
                credit_rows[cells[0]] = cells[1]

        self.assertEqual(len(debt_rows), 2)
        self.assertNotEqual(debt_rows[0][0], debt_rows[1][0])
        self.assertEqual(debt_rows[0][6], "6000.00")
        self.assertEqual(debt_rows[0][9], "84000.00")
        self.assertEqual(debt_rows[1][6], "2000.00")
        self.assertEqual(debt_rows[1][9], "82000.00")
        self.assertIn("1 в очереди", debt_rows[0][12])
        self.assertIn("2 в очереди", debt_rows[1][12])
        self.assertNotIn("SYN-20261224-CONF", text)
        self.assertEqual(credit_rows["1 в очереди"], "4000.00")
        self.assertEqual(credit_rows["2 в очереди"], "3000.00")
        self.assertEqual(freshness_val, "STALE")
        self.assertIn("Досрочное погашение записано в журнал.", out)
        self.assertIn(
            "Обновите сведения о долгах по данным банка: меню Кредиты -> Обновить данные из банка.",
            out,
        )
        self.assertNotIn("досрочк", out.lower())

    def test_overpay_clamps_credit_to_zero_and_skips_second(self):
        rc, _out, _unchanged, publish = self._run(["д", "10500", "0", "д"])
        self.assertEqual(rc, 0)
        publish.assert_called_once_with(self.root)
        text = self.src.read_text(encoding="utf-8")
        found_c1 = False
        debt_count = 0
        for line in text.splitlines():
            if line.strip().startswith("|"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if cells[0] == "1 в очереди":
                    found_c1 = True
                    self.assertEqual(cells[1], "0.00")
                if len(cells) >= 13 and cells[3] == "DEBT" and cells[1] == "2026-12-24":
                    debt_count += 1
        self.assertTrue(found_c1)
        self.assertEqual(debt_count, 1)

    def test_no_done_message_when_publish_fails(self):
        rc, out, _unchanged, _publish = self._run(["д", "6000", "0", "д"], publish_rc=1)
        self.assertEqual(rc, 1)
        self.assertNotIn("Досрочное погашение записано в журнал.", out)


if __name__ == "__main__":
    unittest.main()


class WrapWordsTest(unittest.TestCase):
    """Перенос по словам: ширина с отступом, целые скобки и суммы, без меток."""

    def test_respects_width_including_indent(self):
        text = (
            "После внесения этой суммы в день с минимальной кассой подушка "
            "безопасности не опускается ниже целевой суммы"
        )
        lines = dashboard.wrap_words(text, width=50, indent="  ")
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertTrue(line.startswith("  "))
            self.assertLessEqual(len(line), 50)
        self.assertEqual(" ".join(" ".join(lines).split()), text)

    def test_keeps_brackets_and_thousands_intact_without_sentinel(self):
        text = (
            "Целевая подушка [62 598.79 ₽] в день [13.01.2027] и сумма 62 598.79 "
            "не должны разрываться при переносе строки на узком экране"
        )
        lines = dashboard.wrap_words(text, width=44, indent="  ")
        joined = "\n".join(lines)
        self.assertEqual(sum("[62 598.79 ₽]" in line for line in lines), 1)
        self.assertEqual(sum("[13.01.2027]" in line for line in lines), 1)
        self.assertIn("62 598.79", joined)
        self.assertFalse(any(line.rstrip().endswith("62") for line in lines))
        self.assertFalse(any(line.strip().startswith("598.79") for line in lines))
        self.assertNotIn(chr(0), joined)

    def test_no_long_word_or_hyphen_split(self):
        long_token = "сверхдлинный-термин-проверки-переноса"
        text = f"начало {long_token} конец и длинное_слово_без_дефисов_которое_не_рубится"
        lines = dashboard.wrap_words(text, width=34, indent="  ")
        self.assertEqual(sum(long_token in line for line in lines), 1)
        joined = " ".join(lines)
        self.assertIn(long_token, joined)
        self.assertFalse(any(line.rstrip().endswith("проверки-") for line in lines))

    def test_prepay_block_lines_fit_explicit_narrow_width(self):
        helper = BlockRenderTest("test_print_prepay_block_positive_partial_and_footer")
        ctx = helper._ctx()
        model = helper._model()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            dashboard.print_prepay_block(ctx, model, width=70)
        out = buf.getvalue()
        lines = out.splitlines()
        self.assertTrue(lines)
        for line in lines:
            self.assertLessEqual(len(line), 70, line)
        self.assertFalse(any(line.strip().startswith("₽") for line in lines))
        self.assertIn(
            "После внесения этой суммы в день с минимальной кассой [13.01.2027] "
            "подушка безопасности не опускается ниже целевой [60 000.00 ₽].",
            " ".join(out.split()),
        )
