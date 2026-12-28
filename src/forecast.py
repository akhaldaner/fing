"""Ежедневная таблица прогноза ликвидности по spec:intraday-order спецификации FING_CORE.

Шаг 3 - упрощенная модель: только события календаря
INCOME / ESSENT / DEBT / ONEOFF. living_need = 0 (подключим на шаге 4).
Деньги - только Decimal (spec:money-rounding), округление - только на выводе.
"""

from datetime import date, timedelta
from decimal import Decimal

# События с этими Lifecycle участвуют в официальном прогнозе (spec:forecast-self-check)
ACTIVE_LIFECYCLES = {"CONFIRMED", "PLANNED"}

# Типы календаря, влияющие на денежный поток
FLOW_TYPES = {"INCOME", "ESSENT", "DEBT", "ONEOFF"}


def active_events(calendar_rows):
    """Оставить только официальные события, влияющие на наличные."""
    result = []
    for row in calendar_rows:
        if row.get("lifecycle", "").strip() not in ACTIVE_LIFECYCLES:
            continue
        if row.get("type", "").strip() not in FLOW_TYPES:
            continue
        result.append(row)
    return result


def group_by_date(events):
    """Словарь: дата -> список событий этого дня."""
    by_date = {}
    for row in events:
        by_date.setdefault(row["date"].strip(), []).append(row)
    return by_date


def is_early_income(row):
    """Доход с income_timing=EARLY_CONFIRMED идет ДО обязательств (spec:intraday-order)."""
    return "income_timing=EARLY_CONFIRMED" in row.get("flag", "")


def is_deferred(row):
    """Обязательство с pay_after_income=true идет ПОСЛЕ доходов (spec:intraday-order)."""
    return "pay_after_income=true" in row.get("flag", "")


def split_day(events):
    """Разложить события одного дня на 4 корзины по spec:intraday-order.

    Расходы в календаре хранятся со знаком плюс - приводим к минусу,
    доходы складываем как есть.
    Возвращает (early_income, scheduled, regular_income, deferred).
    """
    early = Decimal("0")
    scheduled = Decimal("0")
    regular = Decimal("0")
    deferred = Decimal("0")
    for row in events:
        amount = Decimal(row["amount"].strip())
        if row.get("type", "").strip() == "INCOME":
            if is_early_income(row):
                early += amount
            else:
                regular += amount
        else:
            amount = -abs(amount)  # расход: минус независимо от знака в данных
            if is_deferred(row):
                deferred += amount
            else:
                scheduled += amount
    return early, scheduled, regular, deferred


def build_worksheet(
    start_day, h_forecast, by_date, opening_balance, living_need_fn=None
):
    """Построить daily worksheet: одна строка-словарь на каждый день (spec:forecast-worksheet).

    living_need_fn - функция day -> Decimal (живая потребность дня).
    None - упрощенная модель без потребления (шаг 3).
    """
    rows = []
    cash = Decimal(opening_balance)  # cash_open первого дня
    day = start_day
    while day <= h_forecast:
        day_str = day.isoformat()
        early, scheduled, regular, deferred = split_day(by_date.get(day_str, []))
        if living_need_fn is None:
            living_need = Decimal("0")  # упрощенная модель (шаг 3)
        else:
            living_need = living_need_fn(day)  # spec:daily-living-need

        # Intra-day порядок spec:intraday-order - строго по шагам
        cash_open = cash
        cash_after_early_income = cash_open + early
        cash_after_scheduled = cash_after_early_income + scheduled
        cash_after_regular_income = cash_after_scheduled + regular
        cash_after_deferred = cash_after_regular_income + deferred
        cash_close = cash_after_deferred - living_need
        day_min = min(cash_after_scheduled, cash_after_deferred, cash_close)
        rows.append(
            {
                "date": day_str,
                "cash_open": cash_open,
                "early_income": early,
                "scheduled_outflows": scheduled,
                "cash_after_early_income": cash_after_early_income,
                "cash_after_scheduled": cash_after_scheduled,
                "regular_income": regular,
                "cash_after_regular_income": cash_after_regular_income,
                "deferred_outflows": deferred,
                "cash_after_deferred": cash_after_deferred,
                "living_need": living_need,
                "cash_close": cash_close,
                "day_min": day_min,
            }
        )
        cash = cash_close  # перенос дня: открытие завтра = закрытие сегодня
        day += timedelta(days=1)
    return rows


def worst_date(rows):
    """WorstDate = argmin(day_min); при равенстве - самая ранняя дата."""
    best = None
    for row in rows:
        if best is None or row["day_min"] < best["day_min"]:
            best = row
    return best


def arithmetic_check(rows, reported_balance, tolerance):
    """Самопроверка spec:forecast-self-check: residual_closing и residual_worst.

    Возвращает (residual_closing, residual_worst, passed).
    """
    expected_close = Decimal(reported_balance)
    for row in rows:
        expected_close += (
            row["early_income"]
            + row["regular_income"]
            + row["scheduled_outflows"]
            + row["deferred_outflows"]
        )
        expected_close -= row["living_need"]
    actual_close = rows[-1]["cash_close"]

    expected_worst = min(row["day_min"] for row in rows)
    actual_worst = worst_date(rows)["day_min"]

    residual_closing = abs(expected_close - actual_close)
    residual_worst = abs(expected_worst - actual_worst)
    passed = residual_closing <= tolerance and residual_worst <= tolerance
    return residual_closing, residual_worst, passed
