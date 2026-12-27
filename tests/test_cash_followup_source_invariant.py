"""Инвариант единого разбора кассы: вход из записи не подменяет выбор строки.

Проверяет, что после 'записи' при разборе расхождения кассы по причине неверной
суммы открывается выбор строки, как в остальных входах разбора. Синтетика SYN-.
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import correct  # noqa: E402
import entry  # noqa: E402
import problem_solver  # noqa: E402


class FollowupSourceInvariantTest(unittest.TestCase):
    def test_entry_followup_amount_cause_opens_row_picker(self):
        root = Path(tempfile.mkdtemp(prefix="fing-fsrc-"))
        shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
        (root / "data").mkdir()
        shutil.copy2(ROOT / "user_data.example.md", root / "data" / "user_data.md")
        conv = subprocess.run(
            [sys.executable, str(root / "src" / "convert_user.py")],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(conv.returncode, 0, conv.stdout + conv.stderr)
        src = root / "data" / "user_data.md"
        base_lines = src.read_text(encoding="utf-8").splitlines()
        old_row = next(
            r for r in confirm.journal_rows(base_lines)
            if confirm.fields(r)[0] == "A-20261209-01"
        )
        old_cells = confirm.fields(old_row)

        def fake_append(r_path, s_path, lines, rows, new_line):
            updated = list(lines)
            updated.insert(updated.index(rows[-1]) + 1, new_line)
            s_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
            return 0

        def fake_run_plan(r_path, plan):
            captured_plan["plan"] = plan
            return 0

        finding = {"_cash_facts": {"current": "800.00", "bank": "1000.00"}, "Class": "CASH"}
        captured_plan = {}

        with mock.patch.object(entry, "ask_type", return_value="ESSENT"), \
                mock.patch.object(entry, "ask_operation_date", return_value=date.today()), \
                mock.patch.object(entry, "ask_amount", return_value=Decimal("100.00")), \
                mock.patch.object(entry, "ask_comment", return_value="SYN"), \
                mock.patch("builtins.input", return_value="синт-категория"), \
                mock.patch.object(entry, "append_and_publish", side_effect=fake_append), \
                mock.patch.object(entry.confirm, "ask_cash_check", return_value=(finding, None)), \
                mock.patch.object(problem_solver, "_consent_now", return_value=True), \
                mock.patch.object(problem_solver.cli, "choose", return_value="amount"), \
                mock.patch.object(problem_solver, "_ask_decimal", return_value=Decimal("150.00")), \
                mock.patch.object(correct, "choose_fix_row", return_value=old_cells) as pick_mock, \
                mock.patch.object(problem_solver, "run_plan", side_effect=fake_run_plan):
            code = entry.run(root)

        self.assertEqual(code, 0)
        pick_mock.assert_called_once()
        plan = captured_plan["plan"]
        refs = {confirm.fields(l)[11] for l in plan["journal"]}
        self.assertEqual(refs, {"A-20261209-01"})


if __name__ == "__main__":
    unittest.main()
