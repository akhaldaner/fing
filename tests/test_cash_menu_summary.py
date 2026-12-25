"""Проверка показа расчета, банка и разницы перед меню причин."""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import problem_solver  # noqa: E402


class CauseMenuSummaryTest(unittest.TestCase):
    def test_menu_shows_values_and_signed_difference(self):
        rows = []
        context = problem_solver.cash_context(
            current="1000.00", bank="1200.00", rows=rows
        )
        out = io.StringIO()
        with mock.patch.object(
            problem_solver.cli, "choose", return_value=None
        ), contextlib.redirect_stdout(out):
            code = problem_solver._run_cash_dialog(ROOT, context)
        self.assertEqual(code, 1)
        text = out.getvalue()
        self.assertIn("1000.00", text)
        self.assertIn("1200.00", text)
        self.assertIn("200.00", text)
        self.assertIn("[банк - расчет]", text)


if __name__ == "__main__":
    unittest.main()
