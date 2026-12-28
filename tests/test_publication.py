"""Тесты публикации после записи [spec:monthly-rollover шаг 12]: свежие данные и проверка прогноза."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import closing  # noqa: E402
import consumption  # noqa: E402
import messages  # noqa: E402


class ClosingUsesPublicationTest(unittest.TestCase):
    """Команда закрытия обязана опубликовать свежий прогноз после записи."""

    @mock.patch("closing.confirm.convert_and_validate", return_value=0)
    @mock.patch("closing.convert_user.parse_user_data")
    @mock.patch("closing.convert_user.build_model_json", return_value={})
    @mock.patch("closing.dates.data_as_of_date", return_value=date(2027, 1, 31))
    @mock.patch("closing.rollover.close_plan")
    @mock.patch("closing._norm_edits", return_value=[])
    @mock.patch("closing._show_plan")
    @mock.patch("closing.cli.choose", return_value=True)
    @mock.patch("closing.debt.apply_edits", side_effect=lambda lines, edits: lines)
    @mock.patch(
        "closing.confirm.add_decision",
        side_effect=lambda lines, record, notify=None: lines,
    )
    @mock.patch("closing.storage.write_atomic", return_value=Path("backup"))
    def test_close_month_publishes_after_write(
        self,
        write_atomic,
        add_decision,
        apply_edits,
        choose,
        show_plan,
        norm_edits,
        close_plan,
        as_of,
        build_model,
        parse_data,
        old_pipeline,
    ):
        publication = mock.Mock()
        publication.publish.return_value = 0
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "user_data.md").write_text("# test\n", encoding="utf-8")
            parse_data.return_value = ([], [], [], {}, {}, [])
            l_norm = {component: Decimal("0") for component in consumption.COMPONENTS}
            closure = SimpleNamespace(
                ym="2027-01",
                delta=l_norm,
                status="low-confidence",
            )
            close_plan.return_value = SimpleNamespace(
                closures=[closure],
                stop=[],
                months=["2027-01"],
                calibration=SimpleNamespace(
                    l_norm=l_norm,
                    status="low-confidence",
                ),
            )

            with mock.patch.object(closing, "publication", publication, create=True):
                result = closing.run_close_month(root)

        self.assertEqual(result, 0)
        write_atomic.assert_called_once()
        publication.publish.assert_called_once_with(root)
        old_pipeline.assert_not_called()


class PublishContractTest(unittest.TestCase):
    """Порядок и результат публикации."""

    @mock.patch("publication.dashboard.gather")
    @mock.patch("publication.confirm.read_open_d")
    @mock.patch("publication.load_published")
    @mock.patch("publication.confirm.convert_and_validate")
    def test_success_uses_fresh_data_and_gather(
        self, convert, load, read_open_d, gather
    ):
        import publication

        root = Path("/tmp/fing-publication")
        loaded = ({"model": True}, ["journal"], ["calendar"], ["credits"])
        calls = []
        convert.side_effect = lambda value: calls.append("convert") or 0
        load.side_effect = lambda value: calls.append("load") or loaded
        read_open_d.side_effect = lambda value: calls.append("open_d") or []
        gather.side_effect = lambda *args: calls.append("gather") or {
            "passed": True,
            "res_c": Decimal("0"),
            "res_w": Decimal("0"),
        }

        stream = io.StringIO()
        with redirect_stdout(stream):
            result = publication.publish(root)

        success_text = getattr(messages, "PUBLISH_OK", "публикация успешна")
        self.assertEqual(result, 0)
        self.assertEqual(calls, ["convert", "load", "open_d", "gather"])
        gather.assert_called_once_with(*loaded, [])
        self.assertIn(success_text, stream.getvalue())

    @mock.patch("publication.dashboard.gather")
    @mock.patch("publication.confirm.read_open_d")
    @mock.patch("publication.load_published")
    @mock.patch("publication.confirm.convert_and_validate")
    def test_failed_conversion_stops_before_gather(
        self, convert, load, read_open_d, gather
    ):
        import publication

        convert.return_value = 7
        stream = io.StringIO()
        with redirect_stdout(stream):
            result = publication.publish(Path("/tmp/fing-publication"))

        self.assertEqual(result, 7)
        load.assert_not_called()
        read_open_d.assert_not_called()
        gather.assert_not_called()

    @mock.patch("publication.dashboard.gather")
    @mock.patch("publication.confirm.read_open_d", return_value=[])
    @mock.patch("publication.load_published")
    @mock.patch("publication.confirm.convert_and_validate", return_value=0)
    def test_failed_arithmetic_returns_error_and_no_success(
        self, convert, load, read_open_d, gather
    ):
        import publication

        load.return_value = ({}, [], [], [])
        gather.return_value = {
            "passed": False,
            "res_c": Decimal("0.02"),
            "res_w": Decimal("0"),
        }

        stream = io.StringIO()
        with redirect_stdout(stream):
            result = publication.publish(Path("/tmp/fing-publication"))

        output = stream.getvalue()
        success_text = getattr(messages, "PUBLISH_OK", "публикация успешна")
        self.assertEqual(result, 1)
        self.assertIn(messages.ARITH_FAIL_AFTER_WRITE, output)
        self.assertNotIn(success_text, output)


if __name__ == "__main__":
    unittest.main()
