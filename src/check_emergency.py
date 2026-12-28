"""Проверка модуля emergency.py на реальных данных (spec:emergency-mode)."""

import csv
import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import confirm
import consumption
import dates
import emergency
import forecast
import messages

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
tolerance = Decimal(model["arithmetic_residual_tolerance"])
survival_floor = Decimal(model["survival_floor"])
min_cash_required = Decimal(model.get("min_cash_required", "0"))

with (DATA / "journal.csv").open(encoding="utf-8") as f:
    journal = list(csv.DictReader(f))
with (DATA / "calendar.csv").open(encoding="utf-8") as f:
    calendar_rows = list(csv.DictReader(f))
with (DATA / "credits.csv").open(encoding="utf-8") as f:
    credits_rows = list(csv.DictReader(f))

as_of = dates.data_as_of_date(model, journal)
start = dates.forecast_start_day(as_of)
balance_row = dates.latest_balance_row(journal)
balance_row = dict(balance_row, balance=str(dates.effective_balance(journal)))

# H_forecast по R-DEF-12/13 - общий расчет с дашбордом (dates.horizon)
events = forecast.active_events(calendar_rows)
by_date = forecast.group_by_date(events)
horizon = dates.horizon(start, events, dates.next_debt_date(credits_rows))
h_forecast = horizon.h_forecast

# living_need - как в check_forecast.py
l_norm = consumption.l_norm_from_model(model)
open_d = confirm.read_open_d(ROOT)
buffer = consumption.confidence_buffer(
    consumption.full_months_count(model), confirm.has_open_high(open_d)
)
prepaid_items = consumption.active_prepaid(journal, model, start, h_forecast)


def need_fn(day):
    return consumption.living_need(l_norm, prepaid_items, day, buffer)[1]


# Базовый прогноз spec:intraday-order с living_need
worksheet = forecast.build_worksheet(
    start, h_forecast, by_date, balance_row["balance"], living_need_fn=need_fn
)

pillow_worst = min(row["day_min"] for row in worksheet)
min_after_sched = min(row["cash_after_scheduled"] for row in worksheet)
worst = forecast.worst_date(worksheet)
h_emergency = date.fromisoformat(worst["date"])

avail = emergency.available_cash(balance_row["balance"])
income_date = emergency.next_income_date(by_date, start, h_forecast)
cfloor = emergency.current_floor(by_date, start, income_date, avail)
active = emergency.emergency_active(pillow_worst, min_after_sched, cfloor)

TWOPLACES = Decimal("0.01")


def money(value):
    """Округление ТОЛЬКО для вывода: 2 знака, ROUND_HALF_UP (spec:money-rounding)."""
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


print(
    f"{messages.EMERGENCY}: "
    f"{messages.EMERGENCY_ACTIVE if active else messages.EMERGENCY_INACTIVE}"
)
print(f"{messages.AVAILABLE_CASH}: {money(avail)} ₽")
print(f"{messages.CURRENT_FLOOR}: {money(cfloor)} ₽")
print(f"{messages.NEXT_INCOME}: {income_date}")
print(f"{messages.H_EMERGENCY}: {h_emergency}")
print()

caps = emergency.emergency_caps(
    by_date,
    start,
    h_emergency,
    avail,
    need_fn,
    min_cash_required,
    survival_floor,
    tolerance,
)
print(f"{messages.SEGMENTS_TITLE} ({len(caps)}):")
for rec in caps:
    print(
        f"  [{rec['segment_id']}] {rec['start']} … {rec['end']} "
        f"({rec['days']} {messages.SEG_DAYS})"
    )
    print(
        f"      {messages.SEG_CAP_FLOOR}: {rec['daily_cap_floor']} ₽ "
        f"({messages.SEG_CAP_EXACT} {money(rec['daily_cap_exact'])})"
    )
    print(
        f"      {messages.SEG_BUDGET}: {money(rec['budget'])} ₽, "
        f"{messages.SEG_BASELINE}: {money(rec['baseline_total'])} ₽, "
        f"{messages.SEG_CASH_AFTER}: {money(rec['cash_after_segment'])} ₽"
    )
    print(
        f"      {messages.SEG_BASIS}: {rec['reserve_basis']}, "
        f"{messages.SEG_STATUS}: {rec['status']}"
    )
print()

sim = emergency.solvency_simulation(
    by_date, start, h_emergency, caps, need_fn, tolerance
)
print(f"{messages.SIM_TITLE}:")
print(
    f"  {messages.SIM_MIN_SCHED}: {money(sim['min_cash_after_scheduled_under_caps'])} ₽"
)
print(f"  {messages.SIM_MIN_DAY}: {money(sim['min_day_min_under_caps'])} ₽")
result = messages.SIM_PASSED if sim["passed"] else messages.SIM_FAILED
print(f"  {messages.SELF_CHECK}: {result}")
