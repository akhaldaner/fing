"""Проверка модуля forecast.py на реальных данных (spec:intraday-order + spec:forecast-self-check)."""

import csv
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import dates
import confirm
import consumption
import forecast
import messages

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
DATA = ROOT / "data"

model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
tolerance = Decimal(model["arithmetic_residual_tolerance"])

with (DATA / "journal.csv").open(encoding="utf-8") as f:
    journal = list(csv.DictReader(f))
with (DATA / "calendar.csv").open(encoding="utf-8") as f:
    calendar = list(csv.DictReader(f))
with (DATA / "credits.csv").open(encoding="utf-8") as f:
    credits_rows = list(csv.DictReader(f))

as_of = dates.data_as_of_date(model, journal)
start = dates.forecast_start_day(as_of)
balance_row = dates.latest_balance_row(journal)
opening_balance = str(dates.effective_balance(journal))

# H_forecast по R-DEF-12/13 - общий расчет с дашбордом (dates.horizon)
events = forecast.active_events(calendar)
horizon = dates.horizon(start, events, dates.next_debt_date(credits_rows))
h_forecast = horizon.h_forecast

l_norm = consumption.l_norm_from_model(model)
open_d = confirm.read_open_d(ROOT)
buffer = consumption.confidence_buffer(
    consumption.full_months_count(model), confirm.has_open_high(open_d)
)
prepaid_items = consumption.active_prepaid(journal, model, start, h_forecast)


def need_fn(day):
    return consumption.living_need(l_norm, prepaid_items, day, buffer)[1]


worksheet = forecast.build_worksheet(
    start,
    h_forecast,
    forecast.group_by_date(events),
    opening_balance,
    living_need_fn=need_fn,
)

TWOPLACES = Decimal("0.01")


def money(value):
    """Округление ТОЛЬКО для вывода: 2 знака, ROUND_HALF_UP (spec:money-rounding)."""
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


print(f"{messages.DATA_AS_OF}: {as_of}")
print(f"{messages.FORECAST_START}: {start}")
print(f"{messages.HORIZON}: по {h_forecast} ({len(worksheet)} дней)")
print()
print(f"{messages.DAYS_WITH_EVENTS}:")
for row in worksheet:
    has_events = (
        row["early_income"]
        or row["scheduled_outflows"]
        or row["regular_income"]
        or row["deferred_outflows"]
    )
    in_overdraft = row["day_min"] < 0
    if has_events or in_overdraft:
        print(
            f"  {row['date']}: {messages.DAY_OPEN} {money(row['cash_open'])}, "
            f"{messages.DAY_AFTER_SCHEDULED} {money(row['cash_after_scheduled'])}, "
            f"{messages.DAY_CLOSE} {money(row['cash_close'])}, "
            f"{messages.DAY_MIN} {money(row['day_min'])}"
        )

worst = forecast.worst_date(worksheet)
res_c, res_w, passed = forecast.arithmetic_check(worksheet, opening_balance, tolerance)

print()
print(
    f"{messages.WORST_DATE}: {worst['date']} "
    f"({messages.DAY_MIN} = {money(worst['day_min'])} ₽)"
)
print(
    f"{messages.CLOSING_BALANCE} ({h_forecast}): "
    f"{money(worksheet[-1]['cash_close'])} ₽"
)
print(f"{messages.RESIDUAL_CLOSING}: {money(res_c)} ₽")
print(f"{messages.RESIDUAL_WORST}: {money(res_w)} ₽")
status = messages.PASS if passed else messages.FAIL
print(f"{messages.SELF_CHECK}: {status}")  # spec:forecast-self-check

consumed, remaining, total_left = consumption.remaining_norm(journal, model, as_of)
days_left = consumption.days_in_month(as_of) - as_of.day
print()
print(f"{messages.REMAINING_NORM_TITLE} ({as_of}):")
for c in consumption.COMPONENTS:
    print(
        f"  {consumption.LABELS[c]}: {messages.CONSUMED} {money(consumed[c])}, "
        f"{messages.REMAINING} {money(remaining[c])}"
    )
print(
    f"{messages.REMAINING_TOTAL}: {money(total_left)} ₽ "
    f"(≈ {int(total_left / days_left)} ₽ {messages.DAILY_EQUIVALENT})"
)
