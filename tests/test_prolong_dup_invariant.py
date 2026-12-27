"""Инварианты анти-дублей команды продления календаря (синтетика SYN-)."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import plan  # noqa: E402


def make_root(tag):
    root = Path(tempfile.mkdtemp(prefix=f"fing-pd-{tag}-"))
    shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "data").mkdir()
    t = (ROOT / "user_data.example.md").read_text(encoding="utf-8")
    t = t.replace("2026-12-09", "2027-01-15")
    t = t.replace(
        "| DebtAsOfDate|2027-01-15|",
        "| DebtAsOfDate|2027-01-10|\n| DataAsOfDate|2027-01-15|",
    )
    (root / "data" / "user_data.md").write_text(t, encoding="utf-8")
    return root


def add_calendar_rows(text, rows):
    head = "| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|"
    ci = text.index(head)
    nl = text.index("\n", ci)
    sep_end = text.index("\n", nl + 1)
    return text[:sep_end] + "\n" + "\n".join(rows) + text[sep_end:]


def run_script(root, rel):
    return subprocess.run(
        [sys.executable, str(root / "src" / rel)],
        cwd=root, capture_output=True, text=True, timeout=60,
    )


def write_valid_base(root, rows):
    src = root / "data" / "user_data.md"
    t = add_calendar_rows(src.read_text(encoding="utf-8"), rows)
    src.write_text(t, encoding="utf-8")
    conv = run_script(root, "convert_user.py")
    assert conv.returncode == 0, conv.stdout + conv.stderr
    val = run_script(root, "validate.py")
    assert val.returncode == 0, val.stdout + val.stderr


class ProlongDupInvariantTest(unittest.TestCase):
    def test_clamp_collision_in_propose_next_month_skips_second(self):
        lines = [
            "## 3. CALENDAR",
            "| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|",
            "|---|---|---|---|---|---|---|---|",
            "| 2027-01-30 | SYN-Аренда | -500.00 | ESSENT | PLANNED | | | |",
            "| 2027-01-31 | SYN-Аренда | -500.00 | ESSENT | PLANNED | | | |",
            "## 4.",
        ]
        proposals, skipped = plan.propose_next_month(lines, 2027, 2)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(len(skipped), 1)
        cells = plan.confirm.fields(proposals[0])
        self.assertEqual(cells[0], "2027-02-28")

    def test_run_prolong_write_all_clamp_collision_publishes_clean(self):
        root = make_root("clampall")
        write_valid_base(root, [
            "| 2027-01-30 | SYN-Аренда | -500.00 | ESSENT | PLANNED | | | |",
            "| 2027-01-31 | SYN-Аренда | -500.00 | ESSENT | PLANNED | | | |",
        ])
        with mock.patch.object(plan.cli, "choose", return_value="write"):
            code = plan.run_prolong(root)
        val = run_script(root, "validate.py")
        self.assertEqual(code, 0, f"run_prolong rc={code}")
        self.assertEqual(val.returncode, 0, val.stdout)
        text = (root / "data" / "user_data.md").read_text(encoding="utf-8")
        rows = plan.calendar_rows(text.splitlines())
        feb_rows = [r for r in rows if plan.confirm.fields(r)[0].startswith("2027-02")]
        self.assertEqual(len(feb_rows), 1)

    def test_run_prolong_edit_to_existing_duplicate_skips_only_dup(self):
        root = make_root("editone")
        write_valid_base(root, [
            "| 2027-01-05 | SYN-ЖКХ | -300.00 | ESSENT | PLANNED | | | |",
            "| 2027-01-15 | SYN-Зарплата | 20000.00 | INCOME | CONFIRMED | | | |",
            "| 2027-02-10 | SYN-ЖКХ | -300.00 | ESSENT | PLANNED | | | |",
        ])
        choose_seq = iter(["edit", "date", "done", "write"])
        with mock.patch.object(plan.cli, "choose", side_effect=lambda *a, **k: next(choose_seq)), \
                mock.patch("builtins.input", side_effect=["2027-02-10"]):
            code = plan.run_prolong(root)
        val = run_script(root, "validate.py")
        self.assertEqual(code, 0, f"run_prolong rc={code}")
        self.assertEqual(val.returncode, 0, val.stdout)
        text = (root / "data" / "user_data.md").read_text(encoding="utf-8")
        feb_rows = [r for r in plan.calendar_rows(text.splitlines())
                    if plan.confirm.fields(r)[0].startswith("2027-02")]
        self.assertEqual(len(feb_rows), 2)
        names = sorted(plan.confirm.fields(r)[1] for r in feb_rows)
        self.assertEqual(names, ["SYN-ЖКХ", "SYN-Зарплата"])

    def test_run_prolong_all_become_duplicates_leaves_file_untouched(self):
        root = make_root("allbad")
        write_valid_base(root, [
            "| 2027-01-05 | SYN-ЖКХ | -300.00 | ESSENT | PLANNED | | | |",
            "| 2027-02-10 | SYN-ЖКХ | -300.00 | ESSENT | PLANNED | | | |",
        ])
        src = root / "data" / "user_data.md"
        before = src.read_bytes()
        choose_seq = iter(["edit", "date", "done"])
        with mock.patch.object(plan.cli, "choose", side_effect=lambda *a, **k: next(choose_seq)), \
                mock.patch("builtins.input", side_effect=["2027-02-10"]):
            code = plan.run_prolong(root)
        self.assertEqual(code, 1)
        self.assertEqual(src.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
