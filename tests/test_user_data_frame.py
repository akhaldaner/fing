from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import plan

JOURNAL_HEAD = "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|"
CREDITS_HEAD = (
    "| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|"
)
CALENDAR_HEAD = "| Date|Event|Amount|Type|Lifecycle|Flag|JournalRef|Comment|"
PARAMS_HEAD = "| Parameter|Value|"


def _table(head):
    cells = [cell for cell in head.strip("|").split("|")]
    return head + "\n|" + "|".join("---" for _ in cells) + "|\n"


def section_block(number):
    if number == 1:
        return (
            "## 1. JOURNAL\n\n"
            + _table(JOURNAL_HEAD)
            + "| A-20270110-01|2027-01-10|-|REG|food|Еда|100.00| | |1000.00| | | |\n\n"
        )
    if number == 2:
        return "## 2. CREDITS\n\n" + _table(CREDITS_HEAD) + "\n"
    if number == 3:
        return "## 3. CALENDAR\n\n" + _table(CALENDAR_HEAD) + "\n"
    if number == 4:
        return (
            "## 4. MODEL\n\n### 4.1. Параметры\n\n"
            + _table(PARAMS_HEAD)
            + "| Currency|RUB|\n| DebtAsOfDate|2027-01-10|\n"
            "| L_norm|300.00|\n| L_norm_food|150.00|\n| L_norm_household|80.00|\n"
            "| L_norm_health|40.00|\n| L_norm_care|30.00|\n\n"
        )
    return f"## {number}. EXTRA\n\n"


def make_frame(order=(1, 2, 3, 4)):
    body = "".join(section_block(number) for number in order)
    return "=== BEGIN USER DATA ===\n\n" + body + "=== END USER DATA ===\n"


def new_project():
    root = Path(tempfile.mkdtemp(prefix="fing-frame-test-"))
    shutil.copytree(ROOT / "src", root / "src")
    (root / "data").mkdir()
    return root


def run_script(root, script):
    return subprocess.run(
        [sys.executable, str(root / "src" / script)],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )


def run_fing(root, command):
    return subprocess.run(
        [sys.executable, str(root / "src" / "fing.py"), command],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=60,
    )


class UserDataFrameTest(unittest.TestCase):
    def test_public_template_full_scenario_and_idempotency(self):
        root = new_project()
        shutil.copy2(ROOT / "user_data.example.md", root / "data/user_data.md")
        self.assertEqual(run_script(root, "convert_user.py").returncode, 0)
        self.assertEqual(run_script(root, "validate.py").returncode, 0)
        first = run_fing(root, "прогноз")
        second = run_fing(root, "прогноз")
        report = run_fing(root, "доклад")
        self.assertEqual(
            (first.returncode, second.returncode, report.returncode), (0, 0, 0)
        )
        self.assertNotIn("Traceback", first.stdout + second.stdout + report.stdout)
        text = (root / "data/user_data.md").read_text(encoding="utf-8")
        self.assertEqual(sum("| BUDGET |" in line for line in text.splitlines()), 1)

    def test_each_missing_section_is_rejected_before_outputs(self):
        bad = []
        for missing in (1, 2, 3, 4):
            root = new_project()
            order = [n for n in (1, 2, 3, 4) if n != missing]
            (root / "data/user_data.md").write_text(make_frame(order), encoding="utf-8")
            result = run_script(root, "convert_user.py")
            if result.returncode == 0 or (root / "data/journal.csv").exists():
                bad.append((missing, result.returncode))
        self.assertEqual(bad, [])

    def test_duplicates_wrong_order_and_extra_section_rejected(self):
        cases = ((1, 1, 2, 3, 4), (1, 3, 2, 4), (1, 2, 3, 4, 5))
        bad = []
        for order in cases:
            root = new_project()
            (root / "data/user_data.md").write_text(make_frame(order), encoding="utf-8")
            result = run_script(root, "convert_user.py")
            if result.returncode == 0 or (root / "data/journal.csv").exists():
                bad.append((order, result.returncode))
        self.assertEqual(bad, [])

    def test_plan_on_public_template_stays_in_calendar(self):
        root = new_project()
        lines = (ROOT / "user_data.example.md").read_text(encoding="utf-8").splitlines()
        line = "| 2027-02-01 | SYN-платеж | -100.00 | ONEOFF | PLANNED | | | |"
        updated = plan.add_plan_line(lines, line)
        text = "\n".join(updated) + "\n"
        indexes = [i for i, row in enumerate(updated) if row == line]
        self.assertEqual(len(indexes), 1)
        positions = {
            marker: next(
                (i for i, row in enumerate(updated) if row.startswith(marker)), None
            )
            for marker in ("## 1.", "## 2.", "## 3.", "## 4.")
        }
        self.assertTrue(all(pos is not None for pos in positions.values()))
        self.assertLess(positions["## 3."], indexes[0])
        self.assertLess(indexes[0], positions["## 4."])
        (root / "data/user_data.md").write_text(text, encoding="utf-8")
        result = run_script(root, "convert_user.py")
        self.assertEqual(result.returncode, 0, result.stdout)
        import csv

        with (root / "data/journal.csv").open(encoding="utf-8") as stream:
            journal = list(csv.DictReader(stream))
        with (root / "data/calendar.csv").open(encoding="utf-8") as stream:
            calendar = list(csv.DictReader(stream))
        self.assertEqual(len(journal), 1)
        self.assertEqual(len(calendar), 1)


if __name__ == "__main__":
    unittest.main()
