"""Доменные команды починки календаря/кредитов и дата последней операции в run_consume.

Синтетика SYN- и круглые суммы; живые data/ не используются.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import dates  # noqa: E402
import fing  # noqa: E402
import plan  # noqa: E402


def make_root(tag):
    root = Path(tempfile.mkdtemp(prefix=f"fing-lcrep-{tag}-"))
    shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "data").mkdir()
    shutil.copy2(ROOT / "user_data.example.md", root / "data" / "user_data.md")
    return root


def run_script(root, args, stdin=""):
    return subprocess.run(
        [sys.executable] + [str(a) for a in args],
        cwd=root,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=60,
    )


def add_calendar_row(text, row):
    head = "| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|"
    ci = text.index(head)
    nl = text.index("\n", ci)
    sep_end = text.index("\n", nl + 1)
    return text[:sep_end] + "\n" + row + text[sep_end:]


class DomainRepairPolicyTest(unittest.TestCase):
    """Команды починки раздела читают исходник и не ждут общего prepare_data."""

    def test_cli_calendar_repair_commands_skip_prepare_data(self):
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.object(plan, "run_edit", return_value=0) as edit_m, \
                mock.patch.object(plan, "run_delete", return_value=0) as del_m:
            code_edit = fing.run_command("редактируй")
            code_del = fing.run_command("удали")
        self.assertEqual((code_edit, code_del), (0, 0))
        self.assertEqual(edit_m.call_count, 1)
        self.assertEqual(del_m.call_count, 1)

    def test_menu_calendar_repair_items_skip_prepare_data(self):
        edit_m = mock.Mock(return_value=0)
        del_m = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.CALENDAR_DISPATCH, {
                    "редактируй": edit_m,
                    "удали": del_m,
                }):
            with mock.patch.object(fing.cli, "run_menu", return_value="редактируй"):
                code_edit = fing.run_calendar_menu()
            with mock.patch.object(fing.cli, "run_menu", return_value="удали"):
                code_del = fing.run_calendar_menu()
        self.assertEqual((code_edit, code_del), (0, 0))
        edit_m.assert_called_once()
        del_m.assert_called_once()

    def test_menu_calendar_delete_heals_duplicate_calendar(self):
        root = make_root("dup")
        src = root / "data" / "user_data.md"
        t = (ROOT / "user_data.example.md").read_text(encoding="utf-8")
        dup1 = "| 2027-01-10 | SYN-Аренда | 500.00 | ESSENT | PLANNED | | | |"
        dup2 = "| 2027-01-10 | SYN-Аренда | 500.00 | ESSENT | PLANNED | | | |"
        t = add_calendar_row(t, dup1)
        t = add_calendar_row(t, dup2)
        src.write_text(t, encoding="utf-8")

        run_script(root, [root / "src" / "convert_user.py"])
        val_before = run_script(root, [root / "src" / "validate.py"])
        self.assertNotEqual(val_before.returncode, 0)

        with mock.patch.object(fing, "ROOT", root), \
                mock.patch.object(plan, "choose_calendar_row", return_value=dup2), \
                mock.patch.object(plan.cli, "choose", return_value="yes"), \
                mock.patch.object(fing.cli, "run_menu", return_value="удали"):
            code = fing.run_calendar_menu()

        val_after = run_script(root, [root / "src" / "validate.py"])
        self.assertEqual(code, 0)
        self.assertEqual(val_after.returncode, 0, val_after.stdout + val_after.stderr)

    def test_menu_credit_fix_balance_heals_aggregate_error(self):
        root = make_root("cred")
        t = (ROOT / "user_data.example.md").read_text(encoding="utf-8")
        cr_good = "| SYN-CR1|1000.00|200.00|0.10|2027-01-20|2028-01-20|KEEP|ACTIVE| |"
        cr_bad = cr_good.replace("|1000.00|", "|1500.00|")
        cred_head = "| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|"
        cidx = t.index(cred_head)
        cnl = t.index("\n", cidx)
        sep_end = t.index("\n", cnl + 1)
        t = t[:sep_end] + "\n" + cr_bad + t[sep_end:]
        t = t.replace("| DebtAsOfDate|", "| DebtFreshness|FRESH|\n| DebtAggregateMonthlyPayment|200.00|\n| DebtAsOfDate|")
        src = root / "data" / "user_data.md"
        src.write_text(t, encoding="utf-8")

        run_script(root, [root / "src" / "convert_user.py"])
        val_before = run_script(root, [root / "src" / "validate.py"])
        self.assertNotEqual(val_before.returncode, 0)

        with mock.patch.object(fing, "ROOT", root), \
                mock.patch("builtins.input", side_effect=["1", "1000.00"]), \
                mock.patch.object(fing.cli, "run_menu", return_value="поправь"):
            code = fing.run_credits_menu()

        val_after = run_script(root, [root / "src" / "validate.py"])
        self.assertEqual(code, 0)
        self.assertEqual(val_after.returncode, 0, val_after.stdout + val_after.stderr)


class ConsumeDateFloorTest(unittest.TestCase):
    """run_consume отсекает дату раньше максимальной даты журнала."""

    def test_consume_rejects_date_earlier_than_max_journal_date(self):
        root = make_root("consdate")
        today = date.today()
        d1 = (today - timedelta(days=6)).isoformat()
        d2 = (today - timedelta(days=4)).isoformat()
        t = (ROOT / "user_data.example.md").read_text(encoding="utf-8").replace("2026-12-09", d1)
        t = t.replace("| A-20261209-01|", f"| A-{d1.replace('-', '')}-01|")
        anchor = f"| A-{d1.replace('-', '')}-01|{d1}|-|REG|food|Еда|100.00| | |1000.00| | | |"
        row_b = f"| A-{d2.replace('-', '')}-01|{d2}|-|REG|food|Еда|50.00| | |950.00| | | |"
        rev_r = f"| A-SYN-R|{d1}|+|REG|food|Еда|100.00| | | | | A-{d1.replace('-', '')}-01| |"
        rev_n = f"| A-SYN-N|{d1}|-|REG|food|Еда|120.00| | | | | A-{d1.replace('-', '')}-01| |"
        t = t.replace(anchor, anchor + "\n" + row_b + "\n" + rev_r + "\n" + rev_n)
        plan_row = f"| {today.isoformat()} | SYN-Счет | -80.00 | ESSENT | PLANNED | | | |"
        t = add_calendar_row(t, plan_row)
        src = root / "data" / "user_data.md"
        src.write_text(t, encoding="utf-8")

        run_script(root, [root / "src" / "convert_user.py"])
        val_before = run_script(root, [root / "src" / "validate.py"])
        self.assertEqual(val_before.returncode, 0, val_before.stdout)

        answers = iter([d1, d2])
        with mock.patch.object(plan, "choose_calendar_row", return_value=plan_row), \
                mock.patch.object(plan, "resolve_fact_menu", return_value="plan"), \
                mock.patch.object(plan, "ask_consume_comment", return_value=""), \
                mock.patch("builtins.input", side_effect=lambda prompt="": next(answers, d2)):
            code = plan.run_consume(root)

        self.assertEqual(code, 0)
        lines = src.read_text(encoding="utf-8").splitlines()
        jrows = confirm.journal_rows(lines)
        last_cells = confirm.fields(jrows[-1])
        self.assertEqual(last_cells[1], d2)

        model_j = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))
        import csv
        with (root / "data" / "journal.csv").open(encoding="utf-8") as f:
            jr = list(csv.DictReader(f))
        bal_rows = [{"id": x["id"], "date": x["date"], "balance": x["balance"]} for x in jr]
        latest = dates.latest_balance_row(bal_rows)
        self.assertEqual(latest["date"], d2)


if __name__ == "__main__":
    unittest.main()
