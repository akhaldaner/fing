"""Аварийный режим по spec:emergency-mode спецификации FING_CORE.

Сегменты и обязательные границы (spec:emergency-segments), детерминированные фазовые лимиты
(spec:emergency-phase-limits), solvency simulation (spec:emergency-solvency), SurvivalFloor (spec:survival-floor).

Допущения (зафиксированы в ЖУРНАЛЕ): CommittedCash = 0 → AvailableCash =
ReportedBalance; Current_Floor - минимум траектории без living_need до
ближайшего дохода. Деньги - только Decimal, округление только на выводе.
"""

from datetime import timedelta
from decimal import Decimal

from forecast import split_day


def available_cash(reported_balance):
    """R-DEF-06: AvailableCash = ReportedBalance − CommittedCash (CommittedCash = 0)."""
    return Decimal(reported_balance)


def days_range(start, end):
    """Все даты от start до end включительно - отдает по одной, не список.

    yield - генератор: цикл for получает даты лениво, по мере надобности.
    """
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def emergency_active(projected_pillow_worst, min_cash_after_scheduled, current_floor):
    """spec:emergency-mode: режим активен, если верно хотя бы одно из трех условий."""
    return (
        projected_pillow_worst < 0 or current_floor < 0 or min_cash_after_scheduled < 0
    )


def next_income_date(by_date, start_day, h_forecast):
    """R-DEF-07: первый официальный доход не раньше start_day; дохода
    в горизонте нет - конец H_forecast. Крышка обязательна: без нее
    поиск уходил в бесконечный цикл на календаре без доходов."""
    for day in days_range(start_day, h_forecast):
        early, _scheduled, regular, _deferred = split_day(
            by_date.get(day.isoformat(), [])
        )
        if early + regular > 0:
            return day
    return h_forecast


def current_floor(by_date, start_day, income_date, available):
    """R-DEF-10 (упрощение по ЖУРНАЛУ): минимум траектории без living_need
    от start_day до ближайшего дохода включительно, с учетом флагов spec:intraday-order."""
    cash = Decimal(available)
    floor = None
    for day in days_range(start_day, income_date):
        early, scheduled, regular, deferred = split_day(
            by_date.get(day.isoformat(), [])
        )
        cash_open = cash
        cash_after_scheduled = cash_open + early + scheduled
        cash_after_deferred = cash_after_scheduled + regular + deferred
        day_min = min(cash_after_scheduled, cash_after_deferred)
        floor = day_min if floor is None else min(floor, day_min)
        cash = cash_after_deferred
    return floor if floor is not None else Decimal(available)


def emergency_boundary_set(by_date, start_day, h_emergency):
    """spec:emergency-segments: даты с официальными событиями внутри [start_day, h_emergency]."""
    return [
        day
        for day in days_range(start_day, h_emergency)
        if by_date.get(day.isoformat())
    ]


def emergency_segments(by_date, start_day, h_emergency):
    """spec:emergency-segments: каждая дата границы - однодневный сегмент [d,d]; склейка запрещена."""
    segments = []
    cursor = start_day
    for d in emergency_boundary_set(by_date, start_day, h_emergency):
        if cursor < d:
            segments.append((cursor, d - timedelta(days=1)))
        segments.append((d, d))
        cursor = d + timedelta(days=1)
    if cursor <= h_emergency:
        segments.append((cursor, h_emergency))
    return segments


def _future_required(by_date, after_day, h_emergency):
    """spec:emergency-phase-limits: резерв под будущие обязательства - net и timing, строго до H_emergency."""
    future_incomes = Decimal("0")
    future_outflows = Decimal("0")
    timing_future_required = Decimal("0")
    running = Decimal("0")
    for day in days_range(after_day + timedelta(days=1), h_emergency):
        early, scheduled, regular, deferred = split_day(
            by_date.get(day.isoformat(), [])
        )
        future_incomes += early + regular
        future_outflows += -(
            scheduled + deferred
        )  # обязательства - положительной суммой
        # timing: обычный доход не закрывает обязательство до него того же дня
        running += early
        running += scheduled
        if running < 0:
            timing_future_required = max(timing_future_required, -running)
        running += regular
        running += deferred
    net_future_required = max(Decimal("0"), future_outflows - future_incomes)
    return (
        max(net_future_required, timing_future_required),
        net_future_required,
        timing_future_required,
    )


def emergency_caps(
    by_date,
    start_day,
    h_emergency,
    available,
    need_fn,
    min_cash_required,
    survival_floor,
    tolerance,
):
    """spec:emergency-phase-limits: детерминированные фазовые лимиты по каноническим сегментам.

    need_fn(day) -> Decimal - живая потребность дня (из consumption).
    Возвращает список объектов сегментов (EmergencySegmentObject, spec:emergency-segment-object).
    """
    records = []
    cash = Decimal(available)
    for segment_id, (s, e) in enumerate(
        emergency_segments(by_date, start_day, h_emergency), start=1
    ):
        cash_before_segment = cash
        # apply_events(cash, s): intra-day порядок без living_need
        early, scheduled, regular, deferred = split_day(by_date.get(s.isoformat(), []))
        cash += early + scheduled + regular + deferred

        future_required, net_required, timing_required = _future_required(
            by_date, e, h_emergency
        )
        budget = cash - future_required - Decimal(min_cash_required)
        days = (e - s).days + 1
        baseline_total = sum((need_fn(day) for day in days_range(s, e)), Decimal("0"))
        baseline_avg = baseline_total / days

        structural_gap = budget < 0
        if structural_gap:
            status = "STRUCTURAL_GAP"
            daily_cap_exact = Decimal("0")
            assumed_spend = Decimal("0")
            reserve_basis = "ZERO_BUDGET"
        else:
            daily_cap_exact = min(baseline_avg, max(Decimal("0"), budget / days))
            assumed_spend = min(baseline_total, max(Decimal("0"), budget))
            if abs(daily_cap_exact - baseline_avg) <= tolerance / days:
                reserve_basis = "BASELINE"
            elif timing_required > net_required:
                reserve_basis = "TIMING"
            else:
                reserve_basis = "NET"
            status = (
                "SURVIVAL_FLOOR_BREACH" if daily_cap_exact < survival_floor else "OK"
            )

        cash -= assumed_spend
        records.append(
            {
                "segment_id": segment_id,
                "start": s,
                "end": e,
                "days": days,
                "cash_before_segment": cash_before_segment,
                "future_required": future_required,
                "budget": budget,
                "baseline_total": baseline_total,
                "baseline_avg": baseline_avg,
                "daily_cap_exact": daily_cap_exact,
                "daily_cap_floor": int(daily_cap_exact),
                "assumed_spend": assumed_spend,
                "cash_after_segment": cash,
                "structural_gap": structural_gap,
                "reserve_basis": reserve_basis,
                "status": status,
            }
        )
    return records


def solvency_simulation(by_date, start_day, h_emergency, records, need_fn, tolerance):
    """spec:emergency-solvency: внутренняя проверка - траты min(living_need, cap) не уводят в минус.

    Публикуем caps нельзя, если min_cash_after_scheduled или min_day_min
    ниже -tolerance: остаток Decimal от деления (до 10^-25) - не деньги,
    допустимая погрешность - arithmetic_residual_tolerance из model.json.
    """
    cash = records[0]["cash_before_segment"]  # AvailableCash
    min_after_scheduled = None
    min_day_min = None
    for record in records:
        cap = record["daily_cap_exact"]
        for day in days_range(record["start"], record["end"]):
            early, scheduled, regular, deferred = split_day(
                by_date.get(day.isoformat(), [])
            )
            cash_open = cash
            cash_after_scheduled = cash_open + early + scheduled
            cash_after_deferred = cash_after_scheduled + regular + deferred
            cash_close = cash_after_deferred - min(need_fn(day), cap)
            day_min = min(cash_after_scheduled, cash_after_deferred, cash_close)
            min_after_scheduled = (
                cash_after_scheduled
                if min_after_scheduled is None
                else min(min_after_scheduled, cash_after_scheduled)
            )
            min_day_min = day_min if min_day_min is None else min(min_day_min, day_min)
            cash = cash_close
    return {
        "min_cash_after_scheduled_under_caps": min_after_scheduled,
        "min_day_min_under_caps": min_day_min,
        "binding_timing_segments": [
            r["segment_id"] for r in records if r["reserve_basis"] == "TIMING"
        ],
        "passed": min_after_scheduled >= -tolerance and min_day_min >= -tolerance,
    }
