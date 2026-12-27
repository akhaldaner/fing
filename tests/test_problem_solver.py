"""Единый разбор кассовых расхождений по D-086 (единая архитектура).

Только синтетика: живые data/ не используются.
"""

import contextlib
from datetime import date, timedelta
from decimal import Decimal
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import correct  # noqa: E402
import convert_user  # noqa: E402
import entry  # noqa: E402
import fing  # noqa: E402
import problem_solver  # noqa: E402

DAY = date.today().isoformat()


def make_row(rid, amount="1200.00", sign="-", typ="STOCK", balance="1000.00", ref=""):
    return entry.build_line(
        row_id=rid,
        day=DAY,
        sign=sign,
        op_type=typ,
        category="продукты" if sign == "-" else "возврат",
        eff_category="Еда" if sign == "-" else "-",
        amount=amount,
        period="10d" if typ == "STOCK" else "",
        start=DAY if typ == "STOCK" else "",
        balance=balance,
        ref=ref,
        comment="синтетика",
    )


def source_lines(with_problem=True):
    lines = [
        "## 1. JOURNAL",
        "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        make_row("A-20261225-01"),
        "",
        "## 4. MODEL",
        "",
        "### 4.1. Параметры",
        "| Parameter | Value |",
        "| --- | --- |",
        "| Currency | RUB |",
        "",
        "### 4.2. Слой D - открытые проблемы",
        "| ID | Opened | Event | Class | Severity | Status | Action | Due | Resolution |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    if with_problem:
        lines.append(
            f"| D-001 | {DAY} | расхождение кассы | CASH | HIGH | OPEN | проверить | | |"
        )
    lines.extend(["", "=== END USER DATA ===", ""])
    return lines


def context(current="1000.00", bank="1200.00", with_problem=True, rows=None):
    lines = source_lines(with_problem=with_problem)
    source_rows = list(rows) if rows is not None else confirm.journal_rows(lines)
    return problem_solver.cash_context(
        current=Decimal(current),
        bank=Decimal(bank),
        rows=source_rows,
        model={},
        source=None,
        d_id="D-001" if with_problem else None,
    )


def journal_types(lines):
    return [confirm.fields(line)[3] for line in lines]


class CauseMenuTest(unittest.TestCase):
    def test_positive_and_negative_causes_are_specific_without_direct_recon(self):
        positive_keys = [key for key, _label in problem_solver.cash_options(context())]
        negative_keys = [
            key
            for key, _label in problem_solver.cash_options(
                context(current="1000.00", bank="800.00")
            )
        ]

        self.assertIn("amount", positive_keys)
        self.assertIn("bonus", positive_keys)
        self.assertIn("income", positive_keys)
        self.assertIn("expense", negative_keys)
        self.assertNotIn("bonus", negative_keys)
        self.assertNotIn("income", negative_keys)
        for keys in (positive_keys, negative_keys):
            self.assertEqual(keys[-1], "unknown")
            self.assertNotIn("accept", keys)
            self.assertNotIn("recon", keys)


class BonusPlanTest(unittest.TestCase):
    def test_bonus_covers_difference_and_recon_is_only_anchor_not_expense(self):
        plan = problem_solver.plan_bonus_reconciliation(context(), Decimal("500.00"))
        self.assertIsNotNone(plan)
        self.assertEqual(plan["outcome"], "resolved")
        self.assertEqual(journal_types(plan["journal"]), ["INFO", "RECON"])

        info = confirm.fields(plan["journal"][0])
        recon = confirm.fields(plan["journal"][1])
        self.assertEqual(Decimal(info[6]), Decimal("0.00"))
        self.assertEqual(Decimal(info[10]), Decimal("300.00"))
        self.assertEqual(recon[2], "+")
        self.assertEqual(Decimal(recon[6]), Decimal("200.00"))
        self.assertEqual(Decimal(recon[9]), Decimal("1200.00"))

        got = problem_solver.apply_plan(
            source_lines(), confirm.journal_rows(source_lines()), plan
        )
        self.assertEqual(confirm.open_d_records(got), [])
        self.assertEqual(len(confirm.journal_rows(got)), 3)

    def test_insufficient_bonus_is_refused_without_partial_plan(self):
        self.assertIsNone(
            problem_solver.plan_bonus_reconciliation(context(), Decimal("199.99"))
        )


class AmountCorrectionPlanTest(unittest.TestCase):
    def setUp(self):
        self.orig = confirm.fields(make_row("A-20261225-01"))

    def test_full_correction_resolves_without_recon(self):
        plan = problem_solver.plan_amount_correction(
            context(), self.orig, Decimal("1000.00")
        )
        self.assertEqual(plan["outcome"], "resolved")
        self.assertEqual(len(plan["journal"]), 2)
        self.assertEqual(journal_types(plan["journal"]), ["STOCK", "STOCK"])
        self.assertNotIn("RECON", journal_types(plan["journal"]))

        got = problem_solver.apply_plan(
            source_lines(), confirm.journal_rows(source_lines()), plan
        )
        self.assertEqual(confirm.open_d_records(got), [])

    def test_residual_difference_is_not_hidden_by_recon(self):
        lines = source_lines(with_problem=False)
        ctx = context(with_problem=False)
        plan = problem_solver.plan_amount_correction(ctx, self.orig, Decimal("1100.00"))
        self.assertEqual(plan["outcome"], "deferred")
        self.assertNotIn("RECON", journal_types(plan["journal"]))

        got = problem_solver.apply_plan(lines, confirm.journal_rows(lines), plan)
        open_records = confirm.open_d_records(got)
        self.assertEqual(len(open_records), 1)
        self.assertTrue(open_records[0]["Action"])


    def test_provisional_period_tag_survives_amount_fix(self):
        orig = confirm.fields(make_row("A-20261225-01", amount="1200.00", typ="STOCK"))
        orig[7] = ""
        orig[12] = "закупка [provisional-period]"
        plan = problem_solver.plan_amount_correction(
            context(), orig, Decimal("1000.00")
        )
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan["journal"]), 2)
        for line in plan["journal"]:
            self.assertIn("[provisional-period]", confirm.fields(line)[12])
            self.assertEqual(confirm.fields(line)[7], "")


class RealOperationPlanTest(unittest.TestCase):
    def test_forgotten_expense_is_real_expense_not_recon(self):
        ctx = context(current="1000.00", bank="900.00", with_problem=False)
        plan = problem_solver.plan_missing_operation(
            ctx, "expense", Decimal("100.00"), "комиссия банка"
        )
        self.assertEqual(plan["outcome"], "resolved")
        self.assertEqual(len(plan["journal"]), 1)
        cells = confirm.fields(plan["journal"][0])
        self.assertEqual(cells[2], "-")
        self.assertEqual(cells[3], "ONEOFF")
        self.assertEqual(Decimal(cells[6]), Decimal("100.00"))
        self.assertEqual(cells[9], "900.00")
        self.assertNotEqual(cells[3], "RECON")

    def test_confirmed_income_is_real_income_not_recon(self):
        ctx = context(current="1000.00", bank="1200.00", with_problem=False)
        plan = problem_solver.plan_missing_operation(
            ctx, "income", Decimal("200.00"), "возврат"
        )
        self.assertEqual(plan["outcome"], "resolved")
        cells = confirm.fields(plan["journal"][0])
        self.assertEqual(cells[2], "+")
        self.assertEqual(cells[3], "INCOME")
        self.assertEqual(Decimal(cells[6]), Decimal("200.00"))
        self.assertEqual(journal_types(plan["journal"]), ["INCOME"])


class UnknownCausePlanTest(unittest.TestCase):
    def test_positive_deferral_is_medium_and_has_concrete_next_step(self):
        ctx = context(current="1000.00", bank="1200.00", with_problem=False)
        plan = problem_solver.plan_defer(ctx)
        self.assertEqual(plan["outcome"], "deferred")
        self.assertEqual(plan["journal"], [])
        self.assertEqual(len(plan["d_add"]), 1)
        record = plan["d_add"][0]
        self.assertEqual(record["Severity"], "MEDIUM")
        self.assertNotEqual(record["Severity"], "HIGH")
        self.assertTrue(record["Action"])
        self.assertIn("Проблемы", record["Action"])

    def test_negative_large_deferral_keeps_high_severity(self):
        ctx = context(current="1000.00", bank="800.00", with_problem=False)
        plan = problem_solver.plan_defer(ctx)
        self.assertEqual(plan["d_add"][0]["Severity"], "HIGH")

    def test_accept_bank_is_last_resort_and_not_named_resolved(self):
        plan = problem_solver.plan_accept_bank(context())
        self.assertEqual(plan["outcome"], "accepted_unknown")
        self.assertEqual(journal_types(plan["journal"]), ["RECON"])
        self.assertTrue(plan["d_update"])
        values = plan["d_update"][0]["values"]
        self.assertNotEqual(values["Status"], "RESOLVED")
        self.assertIn("не установлена", values["Resolution"].lower())
        self.assertNotIn("Проблема решена", " ".join(plan["summary"]))

        lines = source_lines()
        got = problem_solver.apply_plan(lines, confirm.journal_rows(lines), plan)
        self.assertEqual(confirm.open_d_records(got), [])


class PlanExecutionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"
        self.src.write_text("\n".join(source_lines()), encoding="utf-8")

    def test_plan_without_confirmation_does_not_write_or_publish(self):
        plan = problem_solver.plan_accept_bank(context())
        before = self.src.read_bytes()
        with mock.patch("builtins.input", return_value=""), mock.patch.object(
            problem_solver.publication, "publish"
        ) as publish_mock, contextlib.redirect_stdout(io.StringIO()):
            code = problem_solver.run_plan(self.root, plan)
        self.assertNotEqual(code, 0)
        self.assertEqual(self.src.read_bytes(), before)
        publish_mock.assert_not_called()

    def test_confirmed_plan_writes_and_publishes_once_for_whole_chain(self):
        plan = problem_solver.plan_bonus_reconciliation(context(), Decimal("500.00"))
        with mock.patch("builtins.input", return_value="да"), mock.patch.object(
            problem_solver.storage,
            "write_atomic",
            wraps=problem_solver.storage.write_atomic,
        ) as write_mock, mock.patch.object(
            problem_solver.publication, "publish", return_value=0
        ) as publish_mock, contextlib.redirect_stdout(
            io.StringIO()
        ):
            code = problem_solver.run_plan(self.root, plan)

        self.assertEqual(code, 0)
        self.assertEqual(write_mock.call_count, 1)
        self.assertEqual(publish_mock.call_count, 1)
        written_lines = self.src.read_text(encoding="utf-8").splitlines()
        self.assertIn("RECON", journal_types(confirm.journal_rows(written_lines)))
        self.assertEqual(confirm.open_d_records(written_lines), [])

    def test_failed_write_is_not_published_and_file_stays_unchanged(self):
        plan = problem_solver.plan_accept_bank(context())
        before = self.src.read_bytes()
        with mock.patch("builtins.input", return_value="да"), mock.patch.object(
            problem_solver.storage, "write_atomic", side_effect=OSError("disk full")
        ), mock.patch.object(
            problem_solver.publication, "publish"
        ) as publish_mock, contextlib.redirect_stdout(
            io.StringIO()
        ):
            with self.assertRaises(OSError):
                problem_solver.run_plan(self.root, plan)
        self.assertEqual(self.src.read_bytes(), before)
        publish_mock.assert_not_called()


class SingleProblemDomainTest(unittest.TestCase):
    def test_journal_menu_has_no_second_problem_entry(self):
        commands = [item[2] for item in fing.JOURNAL_MENU]
        self.assertEqual(
            commands,
            [
                "запись",
                "подтверди",
                "исправить",
                "перекласс",
                "проблемы",
                "период",
                "просмотр",
            ],
        )
        labels = [item[1] for item in fing.JOURNAL_MENU]
        self.assertEqual(
            len([label for label in labels if "проблем" in label.lower()]), 1
        )

    def test_problems_menu_uses_shared_solver(self):
        self.assertIs(fing.JOURNAL_DISPATCH["проблемы"], problem_solver.run_problems)


class FindingFactsTest(unittest.TestCase):
    def test_finding_carries_structured_cash_facts(self):
        out = io.StringIO()
        with mock.patch(
            "builtins.input", return_value="1200.00"
        ), contextlib.redirect_stdout(out):
            finding, _delta = confirm.ask_cash_check("1000.00")
        self.assertNotIn("записано в проблемы", out.getvalue())
        self.assertEqual(
            finding["_cash_facts"],
            {"current": "1000.00", "bank": "1200.00"},
        )


class EntryFollowupRoutingTest(unittest.TestCase):
    def test_significant_finding_goes_to_solver_without_layer_d_write(self):
        finding = {
            "_cash_facts": {"current": "1000.00", "bank": "1200.00"},
            "Class": "CASH",
        }
        with mock.patch.object(
            entry.confirm, "ask_cash_check", return_value=(finding, None)
        ), mock.patch.object(
            problem_solver, "resolve_new_finding", return_value=0
        ) as solve_mock, mock.patch.object(
            entry.confirm, "apply_cash_result"
        ) as apply_mock, mock.patch.object(
            entry.storage, "write_atomic"
        ) as write_mock:
            code = entry.run_cash_followup(ROOT, "1000.00", {}, ["A-1"], ["row"])
        self.assertEqual(code, 0)
        self.assertEqual(solve_mock.call_count, 1)
        apply_mock.assert_not_called()
        write_mock.assert_not_called()

    def test_soft_result_keeps_counter_path(self):
        with mock.patch.object(
            entry.confirm, "ask_cash_check", return_value=(None, Decimal("5.00"))
        ), mock.patch.object(
            entry.confirm, "apply_cash_result", return_value=["updated"]
        ) as apply_mock, mock.patch.object(
            entry.storage, "write_atomic"
        ) as write_mock, mock.patch.object(
            entry.publication, "publish", return_value=0
        ) as pub_mock:
            code = entry.run_cash_followup(ROOT, "1000.00", {}, ["A-1"], ["row"])
        self.assertEqual(code, 0)
        self.assertEqual(apply_mock.call_count, 1)
        self.assertEqual(write_mock.call_count, 1)
        pub_mock.assert_called_once_with(ROOT)


class NewFindingConsentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "user_data.md").write_text(
            "\n".join(source_lines()), encoding="utf-8"
        )
        self.finding = {
            "_cash_facts": {"current": "1000.00", "bank": "1200.00"},
            "Class": "CASH",
        }

    def test_decline_immediate_resolution_creates_deferral_plan(self):
        with mock.patch("builtins.input", return_value="н"), mock.patch.object(
            problem_solver, "run_plan", return_value=0
        ) as run_mock, mock.patch.object(
            problem_solver, "_run_cash_dialog", return_value=0
        ) as dialog_mock:
            code = problem_solver.resolve_new_finding(
                self.root, self.finding, model={}, source=None
            )
        self.assertEqual(code, 0)
        self.assertEqual(run_mock.call_args[0][1]["outcome"], "deferred")
        dialog_mock.assert_not_called()

    def test_consent_enters_cash_dialog_with_signed_difference(self):
        with mock.patch("builtins.input", return_value="да"), mock.patch.object(
            problem_solver, "_run_cash_dialog", return_value=0
        ) as dialog_mock:
            code = problem_solver.resolve_new_finding(
                self.root, self.finding, model={}, source=["A-1"]
            )
        self.assertEqual(code, 0)
        ctx = dialog_mock.call_args[0][1]
        self.assertEqual(ctx["diff"], Decimal("200.00"))
        self.assertIsNone(ctx["d_id"])


class BalanceFixRoutingTest(unittest.TestCase):
    def test_balance_fix_uses_shared_cash_dialog(self):
        row = make_row("A-20261225-01")
        with mock.patch.object(
            correct, "_load", return_value=(Path("unused"), ([row], [row]))
        ), mock.patch.object(
            correct, "ask_fix_target", return_value="balance"
        ), mock.patch.object(
            correct, "_ask_bank_amount", return_value=Decimal("1200.00")
        ), mock.patch.object(
            correct, "record_open_balance_gap", return_value=0
        ), mock.patch.object(
            problem_solver, "_load_model", return_value={}
        ), mock.patch.object(
            problem_solver, "_ask_decimal", return_value=Decimal("1200.00")
        ), mock.patch.object(
            problem_solver, "_run_cash_dialog", return_value=0
        ) as dialog_mock, mock.patch(
            "builtins.input", return_value="н"
        ), contextlib.redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)
        self.assertEqual(code, 0)
        self.assertEqual(dialog_mock.call_count, 1)


class ConfirmRunRoutingTest(unittest.TestCase):
    def test_significant_confirm_finding_runs_after_conf_without_overwrite(self):
        today = date.today()
        prev = (today - timedelta(days=2)).isoformat()
        text = "\n".join([
            "## 1. JOURNAL",
            "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
            "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
            f"| A-{prev.replace('-', '')}-01|{prev}|-|REG|food|Еда|100.00| | |1000.00| | | |",
            "", "## 4. MODEL", "", "### 4.1. Параметры",
            "| Parameter|Value|", "| ---|---|", "| Currency|RUB|",
            f"| DebtAsOfDate|{prev}|", "| L_norm|300.00|",
            "| L_norm_food|150.00|", "| L_norm_household|80.00|",
            "| L_norm_health|40.00|", "| L_norm_care|30.00|",
            "", "=== END USER DATA ===", "",
        ])
        finding = {
            "Class": "CASH", "Severity": "MEDIUM", "Status": "OPEN",
            "_cash_facts": {"current": "1000", "bank": "1040.00"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            src = root / "data" / "user_data.md"
            src.write_text(text, encoding="utf-8")
            with mock.patch.object(
                confirm, "ask_cash_check", return_value=(finding, None)
            ), mock.patch.object(
                confirm, "_publish", return_value=0
            ), mock.patch.object(
                problem_solver, "resolve_new_finding", return_value=0
            ) as solve_mock, contextlib.redirect_stdout(io.StringIO()):
                code = confirm.run(root)
            result = src.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(solve_mock.call_count, 1)
        self.assertIn("balance_confirmation", result)
        self.assertNotIn("cash-check", result)
        self.assertEqual(result.count("balance_confirmation"), 1)


class ConvertNoticeTest(unittest.TestCase):
    def test_notice_is_short_and_has_real_path_without_raw_fields(self):
        items = [
            {"id": "D-001", "event": "cash-check; computed=1000; bank=1200"},
            {"id": "D-002", "event": "cash-check; computed=1000; bank=1200"},
        ]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            convert_user.print_open_d_notice(items)
        text = out.getvalue()
        self.assertIn("2", text)
        self.assertIn("Журнал -> Проблемы", text)
        self.assertNotIn("cash-check", text)
        self.assertNotIn("computed=", text)

    def test_notice_without_problems_is_empty(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            convert_user.print_open_d_notice([])
        self.assertEqual(out.getvalue(), "")


class NonCashFallbackTest(unittest.TestCase):
    def test_non_cash_record_keeps_legacy_dialog_until_adapter_exists(self):
        records = [
            {
                "ID": "D-001",
                "Class": "DEBT",
                "Severity": "MEDIUM",
                "Opened": DAY,
                "Status": "OPEN",
                "Event": "тест",
            }
        ]
        with mock.patch.object(confirm, "read_open_d", return_value=records), mock.patch.object(
            confirm, "run_problems", return_value=0
        ) as legacy, mock.patch("builtins.input", side_effect=["1"]):
            code = problem_solver.run_problems(ROOT)
        self.assertEqual(code, 0)
        self.assertEqual(legacy.call_count, 1)


if __name__ == "__main__":
    unittest.main()
