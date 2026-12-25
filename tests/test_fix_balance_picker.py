"""Тесты выбора записи номером и работы с остатком банка в команде исправь."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import correct  # noqa: E402
import entry  # noqa: E402
import messages  # noqa: E402
import problem_solver  # noqa: E402
import validate  # noqa: E402


def make_row(
    rid,
    day="2026-12-23",
    sign="-",
    typ="REG",
    amount="100.00",
    category="продукты",
    eff="Еда",
    period="",
    balance="",
    ref="",
):
    return entry.build_line(
        row_id=rid,
        day=day,
        sign=sign,
        op_type=typ,
        category=category,
        eff_category=eff,
        amount=amount,
        period=period,
        balance=balance,
        ref=ref,
    )


class ResolveFixTargetTest(unittest.TestCase):
    def test_letters_words_and_digits(self):
        for raw in ("з", "З", " запись ", "запись операции", "операция", "1"):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_fix_target(raw), "operation")
        for raw in ("о", "О", " остаток ", "остаток на счете", "баланс", "2"):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_fix_target(raw), "balance")

    def test_unknown_or_empty_is_none(self):
        for raw in ("", "   ", "abc", None):
            self.assertIsNone(correct.resolve_fix_target(raw))


class ReconLineTest(unittest.TestCase):
    def setUp(self):
        validate.ERRORS[:] = []
        validate.WARNINGS[:] = []
        validate.INFO[:] = []

    def tearDown(self):
        validate.ERRORS[:] = []
        validate.WARNINGS[:] = []
        validate.INFO[:] = []

    def test_positive_delta(self):
        cells = confirm.fields(
            correct.recon_line("A-1", "2026-12-24", Decimal("2798.78"), "2802.78")
        )
        self.assertEqual(cells[3], "RECON")
        self.assertEqual(cells[2], "+")
        self.assertEqual(cells[6], "4.00")
        self.assertEqual(cells[9], "2802.78")
        self.assertEqual(cells[11], "")
        self.assertNotIn("[provisional-period]", cells[12])

    def test_negative_delta_amount_is_magnitude(self):
        cells = confirm.fields(
            correct.recon_line("A-1", "2026-12-24", Decimal("5000.00"), "3000")
        )
        self.assertEqual(cells[2], "-")
        self.assertEqual(cells[6], "2000.00")
        self.assertEqual(cells[9], "3000.00")

    def test_zero_delta_allowed(self):
        cells = confirm.fields(
            correct.recon_line("A-1", "2026-12-24", Decimal("1000.00"), "1000.00")
        )
        self.assertEqual(cells[2], "+")
        self.assertEqual(cells[6], "0.00")
        self.assertEqual(cells[9], "1000.00")

    def test_recon_passes_validator_for_all_signs(self):
        cases = [
            (Decimal("2798.78"), "2802.78", "2800.78"),
            (Decimal("5000.00"), "3000.00", "5000.00"),
            (Decimal("1000.00"), "1000.00", "1000.00"),
        ]
        keys = [
            "id", "date", "sign", "type", "category", "eff_category", "amount",
            "period", "start", "balance", "cashback", "ref", "comment",
        ]
        for current, bank, anchor in cases:
            lines = [
                make_row(
                    "A-1", sign="+", typ="INCOME", amount=anchor, balance=anchor, eff="-"
                )
            ]
            tail_delta = current - Decimal(anchor)
            if tail_delta != 0:
                lines.append(
                    make_row(
                        "A-3",
                        sign="-" if tail_delta < 0 else "+",
                        typ="INCOME",
                        amount=str(abs(tail_delta)),
                        eff="-",
                        ref="A-1",
                    )
                )
            lines.append(correct.recon_line("A-2", "2026-12-24", current, bank))
            dicts = [dict(zip(keys, confirm.fields(l))) for l in lines]
            validate.validate_journal(dicts, {})
            self.assertEqual(validate.ERRORS, [], msg=str(validate.ERRORS))


class FixCandidatesTest(unittest.TestCase):
    def test_only_editable_rows_newest_first(self):
        rows = [
            make_row("A-1", day="2026-12-20", amount="10.00"),
            make_row("A-2", day="2026-12-21", amount="20.00"),
            make_row("A-3", day="2026-12-22", amount="30.00"),
            make_row(
                "I-1", day="2026-12-23", typ="INFO", sign="+", amount="0.00", eff="-"
            ),
            make_row("R-1", day="2026-12-20", sign="+", amount="10.00", ref="A-1"),
        ]
        got = correct.fix_candidates(rows, limit=15)
        self.assertEqual([c[0] for c in got], ["A-3", "A-2"])

    def test_limit_and_date_range_filter(self):
        rows = [
            make_row(f"A-{i}", day=f"2026-12-{19 + i}", amount="10.00")
            for i in range(1, 6)
        ]
        top2 = correct.fix_candidates(rows, limit=2)
        self.assertEqual([c[0] for c in top2], ["A-5", "A-4"])
        ranged = correct.fix_candidates(
            rows,
            limit=None,
            date_from=date(2026, 12, 21),
            date_to=date(2026, 12, 23),
        )
        self.assertEqual([c[0] for c in ranged], ["A-4", "A-3", "A-2"])


class ChooseFixRowTest(unittest.TestCase):
    def test_digit_picks_from_newest_first_list(self):
        rows = [
            make_row("A-1", day="2026-12-20"),
            make_row("A-2", day="2026-12-21"),
            make_row("A-3", day="2026-12-22"),
        ]
        with mock.patch("builtins.input", side_effect=["2"]), redirect_stdout(
            io.StringIO()
        ):
            picked = correct.choose_fix_row(rows, date(2026, 12, 23))
        self.assertEqual(picked[0], "A-2")

    def test_bad_number_reprompts(self):
        rows = [make_row("A-1")]
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=["99", "1"]), redirect_stdout(
            out
        ):
            picked = correct.choose_fix_row(rows, date(2026, 12, 23))
        self.assertEqual(picked[0], "A-1")
        self.assertIn(messages.FIX_PICK_BAD, out.getvalue())

    def test_period_range_filter_shows_new_list(self):
        rows = [
            make_row("A-1", day="2026-12-20"),
            make_row("A-2", day="2026-12-21"),
            make_row("A-3", day="2026-12-22"),
        ]
        inputs = ["п", "2026-12-20", "2026-12-21", "2"]
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(
            io.StringIO()
        ):
            picked = correct.choose_fix_row(rows, date(2026, 12, 23))
        self.assertEqual(picked[0], "A-1")

    def test_exit_word_cancels(self):
        with mock.patch("builtins.input", return_value="выход"), redirect_stdout(
            io.StringIO()
        ):
            self.assertIsNone(
                correct.choose_fix_row([make_row("A-1")], date(2026, 12, 23))
            )


class FixTargetAndOperationFlowTest(unittest.TestCase):
    def test_ask_fix_target_reprompts_bad_input(self):
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=["", "О"]), redirect_stdout(out):
            self.assertEqual(correct.ask_fix_target(), "balance")
        self.assertIn(messages.FIX_TARGET_BAD, out.getvalue())
        with mock.patch("builtins.input", return_value="выход"), redirect_stdout(
            io.StringIO()
        ):
            self.assertIsNone(correct.ask_fix_target())

    def test_run_fix_operation_by_number_uses_selected_row(self):
        line = make_row("A-1", typ="STOCK", period="30d")
        rows = [line]
        with mock.patch.object(
            correct, "_load", return_value=(MagicMock(), (rows, rows))
        ), mock.patch.object(correct.cli, "choose", return_value=1), mock.patch.object(
            correct, "_fix_period", return_value=0
        ) as fix_mock, mock.patch(
            "builtins.input", side_effect=["з", "1"]
        ), redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)
        self.assertEqual(code, 0)
        self.assertTrue(fix_mock.called)
        orig_arg = fix_mock.call_args[0][4]
        self.assertEqual(orig_arg[0], "A-1")


class RunFixBalanceFlowTest(unittest.TestCase):
    def _rows_with_tail(self):
        return [
            make_row(
                "A-1", day="2026-12-23", sign="-", amount="1000.00", balance="1000.00"
            ),
            make_row(
                "A-2",
                day="2026-12-23",
                sign="+",
                typ="INCOME",
                amount="2800.78",
                balance="2800.78",
                eff="-",
            ),
            make_row(
                "A-3",
                day="2026-12-23",
                sign="-",
                typ="INCOME",
                amount="55.24",
                ref="A-2",
                eff="-",
            ),
            make_row(
                "A-4",
                day="2026-12-23",
                sign="+",
                typ="INCOME",
                amount="53.24",
                ref="A-2",
                eff="-",
            ),
        ]

    def test_accept_bank_positive_delta_writes_recon(self):
        rows = self._rows_with_tail()
        plan_box = {}

        def capture(root, plan):
            plan_box["plan"] = plan
            return 0

        with mock.patch.object(
            correct, "_load", return_value=(MagicMock(), (rows, rows))
        ), mock.patch.object(
            correct, "ask_fix_target", return_value="balance"
        ), mock.patch.object(
            correct, "_publish"
        ) as old_publish, mock.patch.object(
            correct, "record_open_balance_gap"
        ) as gap_mock, mock.patch.object(
            problem_solver, "_load_model", return_value={}
        ), mock.patch.object(
            problem_solver, "run_plan", side_effect=capture
        ), mock.patch(
            "builtins.input", side_effect=["2802.78", "5", "2", "да"]
        ), redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)

        self.assertEqual(code, 0)
        self.assertIn("plan", plan_box)
        plan = plan_box["plan"]
        self.assertEqual(plan["outcome"], "accepted_unknown")
        self.assertEqual(len(plan["journal"]), 1)
        cells = confirm.fields(plan["journal"][0])
        self.assertEqual(cells[3], "RECON")
        self.assertEqual(cells[2], "+")
        self.assertEqual(cells[6], "4.00")
        self.assertEqual(cells[9], "2802.78")
        self.assertEqual(plan["d_add"], [])
        self.assertEqual(plan["d_update"], [])
        old_publish.assert_not_called()
        gap_mock.assert_not_called()

    def test_accept_bank_negative_delta_and_zero_pad(self):
        rows = self._rows_with_tail()
        plan_box = {}

        def capture(root, plan):
            plan_box["plan"] = plan
            return 0

        with mock.patch.object(
            correct, "_load", return_value=(MagicMock(), (rows, rows))
        ), mock.patch.object(
            correct, "ask_fix_target", return_value="balance"
        ), mock.patch.object(
            problem_solver, "_load_model", return_value={}
        ), mock.patch.object(
            problem_solver, "run_plan", side_effect=capture
        ), mock.patch(
            "builtins.input", side_effect=["2600", "4", "2", "да"]
        ), redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)

        self.assertEqual(code, 0)
        self.assertEqual(plan_box["plan"]["outcome"], "accepted_unknown")
        cells = confirm.fields(plan_box["plan"]["journal"][0])
        self.assertEqual(cells[3], "RECON")
        self.assertEqual(cells[2], "-")
        self.assertEqual(cells[6], "198.78")
        self.assertEqual(cells[9], "2600.00")
        self.assertEqual(len(plan_box["plan"]["journal"]), 1)

    def test_decline_acceptance_records_problem_without_changing_cash(self):
        rows = self._rows_with_tail()
        plan_box = {}

        def capture(root, plan):
            plan_box["plan"] = plan
            return 0

        with mock.patch.object(
            correct, "_load", return_value=(MagicMock(), (rows, rows))
        ), mock.patch.object(
            correct, "ask_fix_target", return_value="balance"
        ), mock.patch.object(
            correct, "_publish"
        ) as old_publish, mock.patch.object(
            correct, "record_open_balance_gap"
        ) as gap_mock, mock.patch.object(
            problem_solver, "_load_model", return_value={}
        ), mock.patch.object(
            problem_solver, "run_plan", side_effect=capture
        ), mock.patch(
            "builtins.input", side_effect=["3000", "5", "1", "да"]
        ), redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)

        self.assertEqual(code, 0)
        plan = plan_box["plan"]
        self.assertEqual(plan["outcome"], "deferred")
        self.assertEqual(plan["journal"], [])
        self.assertEqual(len(plan["d_add"]), 1)
        self.assertEqual(plan["d_add"][0]["Severity"], "MEDIUM")
        self.assertIn("Проблемы", plan["d_add"][0]["Action"])
        old_publish.assert_not_called()
        gap_mock.assert_not_called()

    def test_real_record_open_balance_gap_writes_medium_without_journal_change(self):
        model_text = (
            "## 4. MODEL\n\n### 4.1. Параметры\n\n"
            "| Parameter | Value |\n| --- | --- |\n| DebtFreshness | FRESH |\n\n"
            "=== END USER DATA ==="
        )
        journal_lines = list(self._rows_with_tail())
        lines = journal_lines + ["", model_text]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            src = root / "data" / "user_data.md"
            src.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with mock.patch.object(
                correct.publication, "publish", return_value=0
            ) as pub_real, redirect_stdout(io.StringIO()):
                code = correct.record_open_balance_gap(
                    root, src, lines, journal_lines, Decimal("2798.78"), Decimal("3000")
                )
            written = src.read_text(encoding="utf-8")

        self.assertEqual(code, 0)
        self.assertTrue(pub_real.called)
        self.assertIn("### 4.2", written)
        self.assertIn("| MEDIUM | OPEN |", written)
        self.assertIn("CASH", written)
        self.assertNotIn("RECON", written)
        file_lines = written.splitlines()
        for row_line in journal_lines:
            self.assertIn(row_line, file_lines)


if __name__ == "__main__":
    unittest.main()
