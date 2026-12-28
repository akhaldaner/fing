"""Публикация после записи: конвертация, валидация, свежий прогноз и контроль spec:forecast-self-check.

Команда пишет исходник сама; этот модуль приводит производные данные
в согласованное состояние после записи (spec:monthly-rollover шаг 12): конвертер обновляет
CSV и model.json, затем прогноз собирается заново по свежим данным.
"""

import csv
import json
from pathlib import Path

import confirm
import dashboard
import messages


def load_published(root):
    """Прочитать model.json и CSV-таблицы после конвертации (spec:monthly-rollover шаг 12)."""
    data_dir = Path(root) / "data"
    model = json.loads((data_dir / "model.json").read_text(encoding="utf-8"))
    tables = {}
    for name in ("journal", "calendar", "credits"):
        with (data_dir / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
            tables[name] = list(csv.DictReader(handle))
    return (
        model,
        tables["journal"],
        tables["calendar"],
        tables["credits"],
    )


def publish(root):
    """Опубликовать свежие данные и проверить арифметику прогноза."""
    root = Path(root)
    code = confirm.convert_and_validate(root)
    if code != 0:
        print(messages.PUBLISH_CHECK_FAIL_AFTER_WRITE)
        return code
    model, journal, calendar_rows, credits_rows = load_published(root)
    open_d = confirm.read_open_d(root)
    ctx = dashboard.gather(model, journal, calendar_rows, credits_rows, open_d)
    if not ctx["passed"]:
        print(messages.ARITH_FAIL_AFTER_WRITE)
        return 1
    print(messages.PUBLISH_OK)
    return 0
