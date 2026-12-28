"""Проверка модуля consumption.py на реальных данных (spec:consumption-norm, spec:prepaid-inventory, spec:daily-living-need)."""

import csv
import json
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import confirm
import consumption
import dates
import forecast
import messages

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
with (DATA / "journal.csv").open(encoding="utf-8") as f:
    journal = list(csv.DictReader(f))
with (DATA / "calendar.csv").open(encoding="utf-8") as f:
    calendar_rows = list(csv.DictReader(f))
with (DATA / "credits.csv").open(encoding="utf-8") as f:
    credits_rows = list(csv.DictReader(f))

as_of = dates.data_as_of_date(model, journal)
start = dates.forecast_start_day(as_of)
events = forecast.active_events(calendar_rows)
horizon = dates.horizon(start, events, dates.next_debt_date(credits_rows))
h_forecast = horizon.h_forecast

l_norm = consumption.l_norm_from_model(model)
open_d = confirm.read_open_d(ROOT)
buffer = consumption.confidence_buffer(
    consumption.full_months_count(model), confirm.has_open_high(open_d)
)
items = consumption.active_prepaid(journal, model, start, h_forecast)

print(f"{messages.DATA_AS_OF}: {as_of}")
print(f"{messages.FORECAST_WINDOW}: {start} ... {h_forecast}")
print(f"{messages.CONFIDENCE_BUFFER}: {buffer * 100}%")
print()
print(f"{messages.ACTIVE_PREPAID} ({len(items)}):")
for it in items:
    if it["kind"] == "STOCK":
        print(
            f"  {it['kind']} {consumption.LABELS[it['component']]}: "
            f"{it['amount']} / {it['period']} дн, покрытие "
            f"{it['cover_start']} … {it['cover_end']}"
        )
    else:
        print(
            f"  {it['kind']} {consumption.LABELS[it['component']]}: "
            f"{it['amount']} / {it['period_months']} мес, покрытие "
            f"{it['cover_start_month'][0]}-{it['cover_start_month'][1]:02d} … "
            f"{it['cover_end_month'][0]}-{it['cover_end_month'][1]:02d}"
        )

TWOPLACES = Decimal("0.01")


def money(value):
    """Округление ТОЛЬКО для вывода: 2 знака, ROUND_HALF_UP (spec:money-rounding)."""
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


print()
for sample in (date(2026, 11, 10), date(2026, 11, 17), date(2026, 12, 5)):
    per, total = consumption.living_need(l_norm, items, sample, buffer)
    parts = ", ".join(
        f"{consumption.LABELS[c]} {money(per[c])}" for c in consumption.COMPONENTS
    )
    print(f"{sample}: {parts} → итого {money(total)}")

total_need = Decimal("0")
day = start
while day <= h_forecast:
    _, total = consumption.living_need(l_norm, items, day, buffer)
    total_need += total
    day += timedelta(days=1)
print(f"{messages.TOTAL_LIVING_NEED}: {money(total_need)} ₽")
