"""Домен закрытия периода: пункт в корне, подменю ведет в команду,
прямая команда проходит автоподготовку, неизвестная команда отвергается.
Синтетика: живые data/ не трогаются.
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import fing  # noqa: E402


class ClosingMenuTest(unittest.TestCase):
    def test_root_has_closing_domain(self):
        self.assertIn("закрытие", [item[2] for item in fing.ROOT_MENU])

    def test_close_menu_leads_to_command(self):
        self.assertEqual([item[2] for item in fing.CLOSE_MENU], ["закрой"])

    def test_direct_command_dispatches(self):
        with mock.patch.object(
            fing, "prepare_data", return_value=True
        ), mock.patch.object(fing.closing, "run_close_month", return_value=0) as run:
            code = fing.run_command("закрой")
        self.assertEqual(code, 0)
        run.assert_called_once()

    def test_domain_opens_submenu(self):
        with mock.patch.object(fing.cli, "run_menu", return_value=None):
            code = fing.run_command("закрытие")
        self.assertEqual(code, 0)

    def test_unknown_command_still_rejected(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = fing.run_command("нет-такой-команды")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
