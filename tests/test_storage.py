"""Атомарная запись исходника [src/storage.py] и страж единого писаря.
Синтетика во временном каталоге: живые data/ не трогаются
[D-014 (песочница)]. Проверяется не только успешная запись, но и сбой
на каждом шаге ритуала [D-043 (запись файла)]: исходник обязан остаться целым.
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
import correct  # noqa: E402
import storage  # noqa: E402

SOURCE = """## 1. JOURNAL

| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|
| ---|---|---|---|---|---|---|---|---|---|---|---|---|
| A-20261120-01|2026-11-20|-|REG|synfood|Еда|100.00| | |1000.00| | | |

## 2. CREDITS

## 4. MODEL

### 4.1. Параметры
| Parameter|Value|
| ---|---|
| DebtFreshness|FRESH|

=== END USER DATA ===
"""


class WriteAtomicTest(unittest.TestCase):
    """Ритуал записи: текст, бэкап, неделимая замена."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.src = self.dir / "user_data.md"
        self.src.write_text(SOURCE, encoding="utf-8")

    def test_text_written_with_trailing_newline(self):
        storage.write_atomic(self.src, ["a", "b"])
        self.assertEqual(self.src.read_text(encoding="utf-8"), "a\nb\n")

    def test_backup_holds_previous_text(self):
        backup = storage.write_atomic(self.src, ["new"])
        self.assertEqual(backup.read_text(encoding="utf-8"), SOURCE)
        self.assertEqual(backup.parent, self.dir / "backups")

    def test_replace_failure_keeps_source_and_removes_tmp(self):
        before = self.src.read_bytes()
        with mock.patch.object(
            storage.os, "replace", side_effect=OSError("сбой замены")
        ):
            with self.assertRaises(OSError):
                storage.write_atomic(self.src, ["new"])
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    def test_fsync_failure_keeps_source_and_removes_tmp(self):
        before = self.src.read_bytes()
        with mock.patch.object(storage.os, "fsync", side_effect=OSError("сбой сброса")):
            with self.assertRaises(OSError):
                storage.write_atomic(self.src, ["new"])
        self.assertEqual(self.src.read_bytes(), before)
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    def test_missing_source_leaves_no_half_file(self):
        absent = self.dir / "absent.md"
        with self.assertRaises(FileNotFoundError):
            storage.write_atomic(absent, ["new"])
        self.assertFalse(absent.exists())
        self.assertEqual(list(self.dir.glob("*.tmp")), [])


class SingleWriterGuardTest(unittest.TestCase):
    """Изменяющие команды не пишут исходник напрямую: писарь один."""

    COMMAND_MODULES = (
        "budget_service.py",
        "closing.py",
        "confirm.py",
        "correct.py",
        "entry.py",
        "plan.py",
        "prepay.py",
        "problem_solver.py",
        "update.py",
    )

    def test_no_direct_write_text_in_commands(self):
        found = []
        for name in self.COMMAND_MODULES:
            text = (ROOT / "src" / name).read_text(encoding="utf-8")
            for line_no, line in enumerate(text.splitlines(), start=1):
                if "write_text" in line:
                    found.append(f"{name}:{line_no}")
        self.assertEqual(found, [])


class CommandWiringTest(unittest.TestCase):
    """Сбой замены файла в команде публикации оставляет исходник целым."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"
        self.src.write_text(SOURCE, encoding="utf-8")

    def test_publish_survives_replace_failure(self):
        lines = self.src.read_text(encoding="utf-8").splitlines()
        rows = confirm.journal_rows(lines)
        new_line = (
            "| A-20261128-01|2026-11-28|-|REG|synfood|Еда|50.00" "| | |950.00| | | |"
        )
        before = self.src.read_bytes()
        with mock.patch.object(
            confirm, "convert_and_validate", return_value=0
        ), mock.patch.object(
            storage.os, "replace", side_effect=OSError("сбой")
        ), contextlib.redirect_stdout(
            io.StringIO()
        ):
            with self.assertRaises(OSError):
                correct._publish(self.root, self.src, lines, rows, [new_line])
        self.assertEqual(self.src.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
