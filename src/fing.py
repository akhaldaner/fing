"""Единая точка входа FING (Шаг 7).

python3 src/fing.py прогноз   — быстрый дашборд §14.1
python3 src/fing.py доклад    — полный доклад §14.2
"""

import csv
import json
import sys
from pathlib import Path

import confirm
import correct
import dashboard
import entry
import messages

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_data():
    """Загрузить model.json и три CSV-таблицы из data/."""
    model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
    tables = {}
    for name in ("journal", "calendar", "credits"):
        with (DATA / f"{name}.csv").open(encoding="utf-8") as f:
            tables[name] = list(csv.DictReader(f))
    return model, tables["journal"], tables["calendar"], tables["credits"]


def main(argv):
    """Диспетчер команд: argv — список аргументов командной строки."""
    if len(argv) < 2:
        print(messages.USAGE)
        return 2
    command = argv[1].strip().lower()
    if command not in (
        "прогноз",
        "доклад",
        "подтверди",
        "запись",
        "исправь",
        "перекласс",
    ):
        print(messages.UNKNOWN_COMMAND.format(cmd=command))
        return 2
    if command == "подтверди":
        return confirm.run(ROOT)
    if command == "запись":
        return entry.run(ROOT)
    if command == "исправь":
        return correct.run_fix(ROOT)
    if command == "перекласс":
        return correct.run_reclass(ROOT)

    model, journal, calendar_rows, credits_rows = load_data()
    ctx = dashboard.gather(model, journal, calendar_rows, credits_rows)
    if command == "прогноз":
        dashboard.quick_dashboard(ctx, model)
    else:
        dashboard.full_report(ctx, model)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
