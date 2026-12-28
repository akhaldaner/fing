"""Проверка быстрого дашборда spec:dashboard-brief на реальных данных."""

import csv
import json
from pathlib import Path

import confirm
import dashboard

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
with (DATA / "journal.csv").open(encoding="utf-8") as f:
    journal = list(csv.DictReader(f))
with (DATA / "calendar.csv").open(encoding="utf-8") as f:
    calendar_rows = list(csv.DictReader(f))
with (DATA / "credits.csv").open(encoding="utf-8") as f:
    credits_rows = list(csv.DictReader(f))

open_d = confirm.read_open_d(ROOT)
ctx = dashboard.gather(model, journal, calendar_rows, credits_rows, open_d)
dashboard.quick_dashboard(ctx, model)
dashboard.full_report(ctx, model)
