"""Проверка модуля dates.py на реальных данных."""

import csv
import json
from pathlib import Path

import dates
import messages

ROOT = Path(__file__).resolve().parents[1]   # корень проекта (папка fing)
DATA = ROOT / "data"

model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))

with (DATA / "journal.csv").open(encoding="utf-8") as f:
    journal = list(csv.DictReader(f))        # каждая строка csv -> словарь

as_of = dates.data_as_of_date(model, journal)
start = dates.forecast_start_day(as_of)
row = dates.latest_balance_row(journal)

print(f"{messages.DATA_AS_OF}: {as_of}")
print(f"{messages.FORECAST_START}: {start}")
print(f"{messages.LATEST_BALANCE}: {row['id']} {row['date']} = {row['balance']} ₽")
