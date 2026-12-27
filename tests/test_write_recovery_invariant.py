"""Инварианты допуска команд и публикации после записи: синтетика SYN-.

Проверяется единая политика prepare_data для CLI и меню, доступность команд
восстановления при ошибке валидатора, публикация счетчика сверки кассы и
итоговое сообщение при отказе публикации на проверке данных.
"""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import correct  # noqa: E402
import entry  # noqa: E402
import fing  # noqa: E402
import messages  # noqa: E402
import plan  # noqa: E402
import publication  # noqa: E402


def make_project(tag):
    root = Path(tempfile.mkdtemp(prefix=f"fing-wrec-{tag}-"))
    shutil.copytree(ROOT / "src", root / "src")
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


class PreflightPolicyTest(unittest.TestCase):
    """CLI и интерактивное меню применяют одну политику prepare_data."""

    def test_cli_repair_commands_reach_handlers_without_prepare_data(self):
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.object(confirm, "run", return_value=0) as conf_run, \
                mock.patch.object(correct, "run_fix", return_value=0) as fix_run:
            code_conf = fing.run_command("подтверди")
            code_fix = fing.run_command("исправь")
        self.assertEqual((code_conf, code_fix), (0, 0))
        self.assertEqual(conf_run.call_count, 1)
        self.assertEqual(fix_run.call_count, 1)

    def test_cli_new_entries_still_blocked_when_prepare_fails(self):
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.object(entry, "run", return_value=0) as entry_run, \
                mock.patch.object(plan, "run_plan", return_value=0) as plan_run:
            code_entry = fing.run_command("запись")
            code_plan = fing.run_command("запланируй")
        self.assertEqual((code_entry, code_plan), (1, 1))
        entry_run.assert_not_called()
        plan_run.assert_not_called()

    def test_journal_menu_readers_respect_prepare_failure(self):
        view_mock = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.JOURNAL_DISPATCH, {"просмотр": view_mock}), \
                mock.patch.object(fing.cli, "run_menu", return_value="просмотр"):
            code_view = fing.run_journal_menu()
        view_mock.assert_not_called()
        self.assertEqual(code_view, 1)

    def test_journal_menu_entry_respects_prepare_failure(self):
        entry_mock = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.JOURNAL_DISPATCH, {"запись": entry_mock}), \
                mock.patch.object(fing.cli, "run_menu", return_value="запись"):
            code_entry = fing.run_journal_menu()
        entry_mock.assert_not_called()
        self.assertEqual(code_entry, 1)

    def test_journal_menu_repair_items_work_without_prepare_data(self):
        conf_mock = mock.Mock(return_value=0)
        fix_mock = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.JOURNAL_DISPATCH, {
                    "подтверди": conf_mock,
                    "исправить": fix_mock,
                }):
            with mock.patch.object(fing.cli, "run_menu", return_value="подтверди"):
                code_conf = fing.run_journal_menu()
            with mock.patch.object(fing.cli, "run_menu", return_value="исправить"):
                code_fix = fing.run_journal_menu()
        self.assertEqual((code_conf, code_fix), (0, 0))
        conf_mock.assert_called_once()
        fix_mock.assert_called_once()

    def test_calendar_menu_respects_prepare_failure(self):
        plan_mock = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.CALENDAR_DISPATCH, {"запланируй": plan_mock}), \
                mock.patch.object(fing.cli, "run_menu", return_value="запланируй"):
            code_plan = fing.run_calendar_menu()
        self.assertEqual(code_plan, 1)
        plan_mock.assert_not_called()

    def test_credits_menu_update_blocked_and_poprav_repair_open(self):
        upd_mock = mock.Mock(return_value=0)
        fix_mock = mock.Mock(return_value=0)
        with mock.patch.object(fing, "prepare_data", return_value=False), \
                mock.patch.dict(fing.CREDITS_DISPATCH, {
                    "обнови": upd_mock,
                    "поправь": fix_mock,
                }):
            with mock.patch.object(fing.cli, "run_menu", return_value="обнови"):
                code_upd = fing.run_credits_menu()
            with mock.patch.object(fing.cli, "run_menu", return_value="поправь"):
                code_fix = fing.run_credits_menu()
        self.assertEqual((code_upd, code_fix), (1, 0))
        upd_mock.assert_not_called()
        fix_mock.assert_called_once_with(fing.ROOT)


class RepairHealsJournalTest(unittest.TestCase):
    """Отказ валидатора не запирает команду, которая этот отказ лечит."""

    def test_cli_confirm_heals_unanchored_row_after_as_of(self):
        root = make_project("heal")
        today = date.today()
        anchor_day = (today - timedelta(days=2)).isoformat()
        mid_day = (today - timedelta(days=1)).isoformat()
        src = root / "data" / "user_data.md"
        text = (ROOT / "user_data.example.md").read_text(encoding="utf-8")
        text = text.replace("2026-12-09", anchor_day)
        anchor = f"| A-20261209-01|{anchor_day}|-|REG|food|Еда|100.00| | |1000.00| | | |"
        extra = f"| A-SYN-MID|{mid_day}|-|REG|food|Еда|50.00| | | | | | |"
        self.assertIn(anchor, text)
        src.write_text(text.replace(anchor, anchor + "\n" + extra), encoding="utf-8")

        conv = run_script(root, [root / "src" / "convert_user.py"])
        self.assertEqual(conv.returncode, 0, conv.stdout + conv.stderr)
        val_before = run_script(root, [root / "src" / "validate.py"])
        self.assertNotEqual(val_before.returncode, 0)

        healed = run_script(root, [root / "src" / "fing.py", "подтверди"], stdin="\n")
        self.assertEqual(healed.returncode, 0, healed.stdout + healed.stderr)
        val_after = run_script(root, [root / "src" / "validate.py"])
        self.assertEqual(val_after.returncode, 0, val_after.stdout + val_after.stderr)


class FollowupPublicationTest(unittest.TestCase):
    """Второй write_atomic после сверки кассы завершается публикацией."""

    def test_followup_with_soft_delta_publishes_and_syncs_model_json(self):
        root = make_project("soft")
        prep = run_script(root, [root / "src" / "convert_user.py"])
        self.assertEqual(prep.returncode, 0, prep.stdout + prep.stderr)
        val = run_script(root, [root / "src" / "validate.py"])
        self.assertEqual(val.returncode, 0, val.stdout + val.stderr)
        src = root / "data" / "user_data.md"
        lines = src.read_text(encoding="utf-8").splitlines()
        model = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))

        buf = io.StringIO()
        with mock.patch.object(
            confirm, "ask_cash_check", return_value=(None, Decimal("5.00"))
        ), redirect_stdout(buf):
            code = entry.run_cash_followup(root, "995.00", model, [], lines)

        self.assertEqual(code, 0)
        model_after = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))
        self.assertEqual(model_after.get("discrepancy_soft_accumulated"), "5.00")

    def test_followup_without_finding_writes_nothing_and_keeps_zero(self):
        root = make_project("clean")
        src = root / "data" / "user_data.md"
        lines = src.read_text(encoding="utf-8").splitlines()
        model = {"discrepancy_soft_accumulated": "0.00"}
        with mock.patch.object(
            confirm, "ask_cash_check", return_value=(None, None)
        ), mock.patch.object(entry.storage, "write_atomic") as writer:
            code = entry.run_cash_followup(root, "1000.00", model, [], lines)
        self.assertEqual(code, 0)
        writer.assert_not_called()


class PublishFailureMessageTest(unittest.TestCase):
    """Публикация при провале валидации сообщает исход записи."""

    @mock.patch("publication.dashboard.gather")
    @mock.patch("publication.load_published")
    @mock.patch("publication.confirm.convert_and_validate", return_value=7)
    def test_validation_failure_after_write_prints_kept_record_notice(
        self, convert, load, gather
    ):
        expected = getattr(
            messages, "PUBLISH_CHECK_FAIL_AFTER_WRITE", "NO_MESSAGE_DEFINED"
        )
        stream = io.StringIO()
        with redirect_stdout(stream):
            result = publication.publish(Path("/tmp/fing-wrec-synthetic"))
        output = stream.getvalue()
        self.assertEqual(result, 7)
        self.assertIn(expected, output)
        self.assertNotIn(messages.PUBLISH_OK, output)
        load.assert_not_called()
        gather.assert_not_called()


if __name__ == "__main__":
    unittest.main()
