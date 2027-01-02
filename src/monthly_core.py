"""Чистое ядро месячного расчета: конверт жизни, обязательства, подушка и потолки.

Единая сборка месячной модели без ввода, вывода и работы с файлами. Атомарные
формулы бюджета живут в monthly_budget; этот модуль задает один явный порядок
этапов и контракт результата. Поведение и набор ключей совпадают с прежним
сборщиком dashboard.build_monthly_dashboard (spec:money-budget).
"""

from decimal import Decimal

import consumption
import dates
import monthly_budget

CALENDAR_TYPES = frozenset({"ESSENT", "DEBT", "ONEOFF"})
MONTH_PLAN_LIFECYCLES = frozenset({"PLANNED", "CONFIRMED", "CONSUMED"})
OPEN_PLAN_LIFECYCLES = frozenset({"PLANNED", "CONFIRMED"})


def assemble_monthly(
    journal,
    model,
    buffer,
    as_of,
    cash,
    by_date,
    pillow_target,
    need_fn,
    income_date,
    calendar_rows=None,
):
    """Собрать словарь месячного расчета по одному входному срезу.

    Этапы: начальный бюджет (запись BUDGET или норма с буфером), факт жизни и
    активные обязательства, парный факт закрытых позиций и карантин, бронь
    обязательств и статус подушки по факту, водопад источников перерасхода,
    потолок ликвидности и объединенный доступный минимум.
    """
    month = monthly_budget.month_key(as_of)
    month_end = as_of.replace(day=consumption.days_in_month(as_of))
    start = dates.forecast_start_day(as_of)

    record = monthly_budget.find_budget(journal, month)
    if record is not None:
        opening = Decimal(str(record["amount"]))
    else:
        opening = monthly_budget.monthly_opening_budget(
            consumption.l_norm_from_model(model), buffer
        )

    spent = monthly_budget.life_spent(
        journal, month, model, as_of, calendar_rows=calendar_rows
    )
    obligations = monthly_budget.obligations_for_month(by_date, month_end)

    obl_plan = obligations if calendar_rows is None else Decimal("0")
    open_current = []
    for row in (calendar_rows or []):
        if (row.get("type") or "").strip() not in CALENDAR_TYPES:
            continue
        if (row.get("lifecycle") or "").strip() not in MONTH_PLAN_LIFECYCLES:
            continue
        if str(row.get("date") or "")[:7] != month:
            continue
        obl_plan += abs(Decimal(str(row["amount"]).strip()))
        if (row.get("lifecycle") or "").strip() in OPEN_PLAN_LIFECYCLES:
            open_current.append(row)

    paired = monthly_budget.obligation_plan_fact(journal, calendar_rows, month, as_of)
    obl_plan_done = paired["plan_done"]
    obl_paid = paired["obl_paid"]
    obl_overrun = max(Decimal("0"), obl_paid - obl_plan_done)

    unverified = monthly_budget.unverified_consumed_reserve(journal, calendar_rows, as_of)
    obl_unverified = unverified["total"]
    savings = max(Decimal("0"), obl_plan_done - obl_paid)
    settled = (
        calendar_rows is not None
        and not open_current
        and unverified["by_month"].get(month, Decimal("0")) == 0
    )
    obl_hold = Decimal("0") if settled else savings
    extra_obl_reserve = obl_hold + obl_unverified
    obl_protected = obligations + extra_obl_reserve

    state = monthly_budget.budget_state(
        opening, spent, cash, obligations, pillow_target, extra_obl_reserve
    )

    pillow_d = Decimal(str(pillow_target))
    fact_pillow = Decimal(str(cash)) - extra_obl_reserve
    fact_pillow_gap = max(Decimal("0"), pillow_d - fact_pillow)
    fact_pillow_formed = fact_pillow >= pillow_d
    sources = monthly_budget.overrun_breakdown(
        cash, obl_protected, state["remaining"], pillow_target,
        state["overrun"], obl_overrun,
    )

    liquidity = monthly_budget.liquidity_plan(
        cash, by_date, start, income_date, need_fn, pillow_target
    )
    liquidity_free = liquidity["headroom"] - extra_obl_reserve
    combined = monthly_budget.combined_free(
        state["envelope_free"], liquidity_free
    )

    return {
        "month": month,
        "opening_budget": state["opening_budget"],
        "life_spent": state["life_spent"],
        "remaining": state["remaining"],
        "overrun": state["overrun"],
        "obligations": obligations,
        "obl_plan": obl_plan,
        "obl_plan_done": obl_plan_done,
        "obl_paid": obl_paid,
        "obl_overrun": obl_overrun,
        "obl_savings_hold": obl_hold,
        "obl_unverified_reserve": obl_unverified,
        "obl_protected": obl_protected,
        "fact_pillow": fact_pillow,
        "fact_pillow_gap": fact_pillow_gap,
        "fact_pillow_formed": fact_pillow_formed,
        "life_from_extra": sources["life_from_extra"],
        "life_from_pillow": sources["life_from_pillow"],
        "obl_from_extra": sources["obl_from_extra"],
        "obl_from_pillow": sources["obl_from_pillow"],
        "envelope_free": state["envelope_free"],
        "liquidity_free": liquidity_free,
        "liquidity_minimum": liquidity["minimum"],
        "liquidity_minimum_date": liquidity["minimum_date"],
        "available": combined["available"],
        "shortfall": combined["shortfall"],
        "source": combined["source"],
    }
