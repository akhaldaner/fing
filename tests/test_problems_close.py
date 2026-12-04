"""Закрытие записи открытого слоя D через меню (§9.5): райтер правит
Status и Resolution, строка остается в файле, читатели открытого слоя
ее больше не видят. Синтетика во временном каталоге (D-014 (песочница)).
"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402

LINES = [
    "## 4. MODEL",
    "",
    "### 4.2. Слой D - открытые проблемы",
    "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
    "| ---|---|---|---|---|---|---|---|---|",
    "| D-001|2026-12-01|расхождение кассы|CASH|HIGH|OPEN|проверить|||",
    "| D-002|2026-12-02|мелочь|CASH|MEDIUM|IN_PROGRESS|в работе|||",
    "",
    "=== END USER DATA ===",
]


class ResolveRecordTest(unittest.TestCase):
    """Райтер: статус и основание, остальное цело, вход не меняется."""

    def test_status_and_resolution_written(self):
        got = confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "сверено с банком")
        row = next(l for l in got if l.startswith("| D-001"))
        cells = confirm.fields(row)
        self.assertEqual(cells[5], "RESOLVED")
        self.assertEqual(cells[8], "сверено с банком")
        self.assertEqual(cells[2], "расхождение кассы")

    def test_row_kept_and_open_layer_emptied(self):
        got = confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "сверено")
        self.assertTrue(any(l.startswith("| D-001") for l in got))
        self.assertEqual([r["ID"] for r in confirm.open_d_records(got)], ["D-002"])

    def test_input_unchanged(self):
        snapshot = LINES[:]
        confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "сверено")
        self.assertEqual(LINES, snapshot)

    def test_empty_resolution_refused(self):
        self.assertIsNone(confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "  "))

    def test_pipe_in_resolution_refused(self):
        self.assertIsNone(confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "а|б"))

    def test_unknown_status_refused(self):
        self.assertIsNone(confirm.resolve_d_record(LINES, "D-001", "OPEN", "текст"))

    def test_unknown_id_refused(self):
        self.assertIsNone(confirm.resolve_d_record(LINES, "D-003", "RESOLVED", "т"))

    def test_already_closed_refused(self):
        once = confirm.resolve_d_record(LINES, "D-001", "RESOLVED", "сверено")
        self.assertIsNone(confirm.resolve_d_record(once, "D-001", "RESOLVED", "еще"))


class RunProblemsTest(unittest.TestCase):
    """Диалог: закрытие через меню и честный отказ при пустом слое."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"

    def _run(self, lines, inputs):
        self.src.write_text("\n".join(lines) + "\n", encoding="utf-8")
        before = self.src.read_bytes()
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch.object(
            confirm, "convert_and_validate", return_value=0
        ), contextlib.redirect_stdout(out):
            code = confirm.run_problems(self.root)
        return code, out.getvalue(), self.src.read_bytes() == before

    def test_close_high_through_menu(self):
        code, out, unchanged = self._run(LINES, ["1", "1", "сверено с банком"])
        self.assertEqual(code, 0)
        self.assertFalse(unchanged)
        self.assertIn("D-001", out)
        got = self.src.read_text(encoding="utf-8").splitlines()
        self.assertEqual([r["ID"] for r in confirm.open_d_records(got)], ["D-002"])

    def test_empty_layer_no_write(self):
        empty = [l for l in LINES if not l.startswith("| D-")]
        code, out, unchanged = self._run(empty, [])
        self.assertEqual(code, 0)
        self.assertTrue(unchanged)
        self.assertIn("закрывать нечего", out)

    def test_empty_resolution_keeps_file(self):
        code, _out, unchanged = self._run(LINES, ["1", "1", ""])
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)


if __name__ == "__main__":
    unittest.main()
