"""Дашборд по §14 спецификации FING_CORE.

gather() - собирает все показатели из готовых модулей (один проход по данным);
quick_dashboard() - быстрый дашборд §14.1, выводится по умолчанию.
Все строки - из messages.py; деньги - Decimal, округление только на выводе.
"""

import re
import shutil
import textwrap
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
import confirm
import consumption
import debt
import dates
import emergency
import forecast
import messages
import monthly_budget

TWOPLACES = Decimal("0.01")


def money(value):
    """Округление на границах ввода/вывода: 2 знака, ROUND_HALF_UP (§6.9).

    Возвращает Decimal: сумма остается суммой и проверяется вычислениями.
    Для печати оборачивается в fmt()."""
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def fmt(value):
    """Строка для печати: 2 знака, тысячи пробелом (549 142.73).

    Чистое представление: не считает, только показывает. Контракт:
    вызывается только как fmt(money(x)) - округление делает money()."""
    return f"{value:,.2f}".replace(",", " ")


def _terminal_width():
    """Ширина вывода: потолок 88, подстройка под окно терминала, минимум 40."""
    return max(40, min(88, shutil.get_terminal_size(fallback=(88, 24)).columns))


def wrap_words(text, width=88, indent="  "):
    """Перенос по словам без разрыва скобок, сумм тысяч, знака валюты и дефисов."""
    sentinel = chr(0)
    protected = re.sub(r"\[[^\]]*\]", lambda m: m.group(0).replace(" ", sentinel), text)
    protected = re.sub(r"(?<=\d) (?=\d)", lambda _: sentinel, protected)
    protected = re.sub(r"(?<=\d) (?=₽)", lambda _: sentinel, protected)
    return [
        line.replace(sentinel, " ")
        for line in textwrap.wrap(
            protected,
            width=width,
            initial_indent=indent,
            subsequent_indent=indent,
            break_long_words=False,
            break_on_hyphens=False,
        )
    ]


def fmt_int(value):
    """Целые рубли для печати: тысячи пробелом, без копеек (лимиты)."""
    return f"{int(value):,}".replace(",", " ")


def fmt_int_round(value):
    """Целые рубли с округлением HALF_UP - для сумм и усреднений секции
    бюджета (D-002 (округление только на выводе))."""
    rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return f"{int(rounded):,}".replace(",", " ")


def _months_word(n):
    """Склонение слова 'месяц' для подписи базы нормы."""
    if n % 10 == 1 and n % 100 != 11:
        return "месяц"
    if 2 <= n % 10 <= 4 and (n % 100 < 10 or n % 100 >= 20):
        return "месяца"
    return "месяцев"


def norm_pace(spent_mtd, norm_total, as_of):
    """Весы бюджета: целые проценты потраченного от нормы и прошедших
    дней месяца. None - норма месяца не задана."""
    if norm_total <= 0:
        return None
    days = consumption.days_in_month(as_of)
    unit = Decimal("1")
    spent_pct = (spent_mtd / norm_total * 100).quantize(unit, rounding=ROUND_HALF_UP)
    elapsed_pct = (Decimal(as_of.day) / days * 100).quantize(
        unit, rounding=ROUND_HALF_UP
    )
    return spent_pct, elapsed_pct


def latest_cashback(journal):
    """Последний зафиксированный снимок бонусного счета (§9.2, DS-16).

    Пустая Cashback - 'не зафиксировано', а не ноль: такая строка не
    затирает предыдущий снимок (§17-30: пустой не наследуется
    принудительно). Возвращает (Decimal, дата-строка); если снимков
    нет - (0, "").
    """
    cashback, cashback_date = Decimal("0"), ""
    for row in journal:
        raw = (row.get("cashback") or "").strip()
        if raw:
            cashback, cashback_date = Decimal(raw), row["date"].strip()
    return cashback, cashback_date


# Типы календаря, резервирующие деньги (R-DEF-08; INCOME - нет)
MANDATORY_TYPES = {"ESSENT", "DEBT", "ONEOFF"}


def reserved_outflows(events, start_day, h_day):
    """Б.5 / R-DEF-08: сколько денег в окне прогноза уже зарезервировано
    живыми обязательствами. На вход - только активные события (активность
    отбирает forecast.active_events: PLANNED/CONFIRMED, TENTATIVE - нет).
    Суммы расходов в календаре отрицательные - берется модуль."""
    total = Decimal("0")
    for row in events:
        if row.get("type", "").strip() not in MANDATORY_TYPES:
            continue
        dt = date.fromisoformat(row["date"].strip())
        if start_day <= dt <= h_day:
            total += abs(Decimal(row["amount"].strip()))
    return total


def overdue_risks(events, worksheet):
    """Б.5: ESSENT/DEBT, чей день в worksheet уходит в минус по day_min -
    риск просрочки платежа. Возвращает список кортежей (событие, строка дня);
    пусто - рисков нет. Событие вне окна (нет строки дня) пропускается."""
    by_day = {row["date"]: row for row in worksheet}
    risks = []
    for row in events:
        if row.get("type", "").strip() not in {"ESSENT", "DEBT"}:
            continue
        day = by_day.get(row["date"].strip())
        if day is not None and day["day_min"] < 0:
            risks.append((row, day))
    return risks


def print_overdue_risks(risks):
    """Жесткое предупреждение по каждому платежу с риском просрочки (Б.5)."""
    if not risks:
        return
    print(messages.OVERDUE_RISK_HEADER)
    for row, day in risks:
        print(
            messages.OVERDUE_RISK_LINE.format(
                date=row["date"].strip(),
                event=row.get("event", "").strip(),
                amount=fmt(money(abs(Decimal(row["amount"].strip())))),
                day_min=fmt(money(day["day_min"])),
            )
        )


def money_until_income(available, by_date, need_fn, start_day, income_date):
    """Б.7: распределение денег до следующего дохода (чистая функция).

    Обязательства - активные ESSENT/DEBT/ONEOFF от start_day до дохода
    включительно плюс просроченные живые платежи до start_day: деньги до
    дохода обязаны покрывать и их. Жизнь - сумма living_need за те же дни;
    остаток = available − обязательства − жизнь (отрицательный - не хватает)."""
    obligations = Decimal("0")
    living = Decimal("0")
    for day_str, rows in by_date.items():
        if date.fromisoformat(day_str) >= start_day:
            continue
        for row in rows:
            if row.get("type", "").strip() in MANDATORY_TYPES:
                obligations += abs(Decimal(row["amount"].strip()))
    for day in emergency.days_range(start_day, income_date):
        rows = by_date.get(day.isoformat(), [])
        if day == income_date:
            # день дохода: только то, что платится ДО поступления;
            # события с флагом 'после дохода' (§10.3) не входят
            _early, scheduled, _regular, _deferred = forecast.split_day(rows)
            obligations += abs(scheduled)
        else:
            for row in rows:
                if row.get("type", "").strip() in MANDATORY_TYPES:
                    obligations += abs(Decimal(row["amount"].strip()))
        living += need_fn(day)
    return {
        "obligations": obligations,
        "living": living,
        "left": available - obligations - living,
    }


def pillow_status(pillow, minimum, optimal):
    """Б.7: статус подушки: 'not_formed' | 'formed' | 'optimal' + сумма
    (нехватка до минимума/оптимума либо избыток сверх оптимума)."""
    if pillow < minimum:
        return "not_formed", minimum - pillow
    if pillow < optimal:
        return "formed", optimal - pillow
    return "optimal", pillow - optimal


def envelope_split(available, obligations, living, pil_min, pil_opt):
    """Б.8: раскладка счета по конвертам - чистая функция.

    Водопад: обязательства → жизнь → подушка (до оптимума) → свободно.
    Возвращает: needed (обязательства + жизнь), left (остаток после нужд;
    отрицательный - не хватает), pillow (часть остатка под подушку),
    free (сверх подушки), status подушки ('none' - остатка нет)."""
    needed = obligations + living
    left = available - needed
    if left <= 0:
        return {
            "needed": needed,
            "left": left,
            "pillow": Decimal("0"),
            "free": Decimal("0"),
            "status": "none",
        }
    status, _amount = pillow_status(left, pil_min, pil_opt)
    pillow = min(left, pil_opt)
    return {
        "needed": needed,
        "left": left,
        "pillow": pillow,
        "free": left - pillow,
        "status": status,
    }


def living_daily_limit(available, by_date, start_day, income_date, norm_total, target):
    """Дневная сумма на жизнь: меньшая из нормы окна и денежного потолка подушки.

    Окно - от start_day до income_date включительно. Норма на день - norm_total
    на длину окна без промежуточного округления. Денежный потолок - максимальный
    равномерный расход наличных в день, при котором day_min каждого дня окна не
    ниже target: учитывает порядок шагов дня (§10.3) и просроченные обязательные
    платежи ранее start_day (вычитаются из стартового остатка расчета, как и в
    обязательствах конвертов). Итог округляется строго вниз до копеек. Чистая
    функция: вид результата limit, tight, structural или skip.
    """
    by_date = by_date or {}
    target = Decimal(str(target))
    available = Decimal(str(available))
    norm_total = Decimal(str(norm_total))
    n_days = (income_date - start_day).days + 1
    if n_days <= 0:
        return {"kind": "skip"}

    overdue_total = Decimal("0")
    for day_str, day_rows in by_date.items():
        if date.fromisoformat(day_str) < start_day:
            for row in day_rows:
                if row.get("type", "").strip() in MANDATORY_TYPES:
                    overdue_total += abs(Decimal(str(row["amount"]).strip()))

    ws0 = forecast.build_worksheet(
        start_day,
        income_date,
        by_date,
        available - overdue_total,
        living_need_fn=lambda day: Decimal("0"),
    )

    min0 = None
    min0_date = None
    upper = None
    pinch_base = None
    pinch_date = None
    for k, row in enumerate(ws0, start=1):
        s_val = row["cash_after_scheduled"]
        c_val = row["cash_after_deferred"]
        day_min0 = min(s_val, c_val)
        if min0 is None or day_min0 < min0:
            min0 = day_min0
            min0_date = row["date"]
        if k - 1 > 0 and s_val >= target:
            ub_s = (s_val - target) / Decimal(k - 1)
            if upper is None or ub_s < upper:
                upper = ub_s
                pinch_base = s_val
                pinch_date = row["date"]
        if c_val >= target:
            ub_c = (c_val - target) / Decimal(k)
            if upper is None or ub_c < upper:
                upper = ub_c
                pinch_base = c_val
                pinch_date = row["date"]

    if min0 is None or min0 < target:
        return {
            "kind": "structural",
            "date": min0_date,
            "min_amount": min0,
            "gap": target - min0,
        }
    if upper is None:
        return {"kind": "skip"}

    upper = max(Decimal("0"), upper)
    norm_daily = norm_total / Decimal(n_days)
    exact = min(norm_daily, upper)
    step = Decimal("0.01")
    daily_floor = exact.quantize(step, rounding=ROUND_FLOOR)
    norm_floor = norm_daily.quantize(step, rounding=ROUND_FLOOR)
    if daily_floor <= Decimal("0"):
        if upper <= norm_daily:
            return {
                "kind": "tight",
                "date": pinch_date,
                "min_amount": pinch_base,
            }
        return {"kind": "skip"}
    return {
        "kind": "limit",
        "amount": daily_floor,
        "below_norm": daily_floor < norm_floor,
    }


def blocker_advice(gate, h_emergency, horizon=None, open_d=None):
    """Б.7: блокер досрочки человеческим языком, с ближайшим шагом;
    None - блокеров нет. horizon (dates.Horizon) нужен для HG-04: отказ
    называет, до какой даты календарь заполнен и до какой обязан быть.
    open_d нужен для HG-03: отказ называет номера открытых проблем."""
    if gate == "HG-01":
        return messages.BLOCKER_ADVICE_HG01
    if gate == "HG-02":
        return messages.BLOCKER_ADVICE_HG02
    if gate == "HG-03":
        ids = confirm.open_high_ids(open_d or [])
        return messages.BLOCKER_ADVICE_HG03.format(ids=", ".join(ids) or "?")
    if gate == "HG-04":
        return messages.BLOCKER_ADVICE_HG04.format(
            have=f"{horizon.h_forecast:%d.%m.%Y}",
            need=f"{horizon.h_required:%d.%m.%Y}",
        )
    return None


def build_monthly_dashboard(
    journal, model, buffer, as_of, cash, by_date, pillow_target, need_fn, income_date,
    calendar_rows=None,
):
    """Месячные конверты жизни и обязательств, статус подушки и два потолка на одной ленте.

    При существующей записи BUDGET бюджет берется из нее и не пересчитывается.
    Отсутствие записи допускает только неперсистентный расчет для совместимости
    старых вызовов gather; запись на диск выполняет budget_service.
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
    spent = monthly_budget.life_spent(journal, month, model, as_of)
    obligations = monthly_budget.obligations_for_month(by_date, month_end)
    state = monthly_budget.budget_state(
        opening, spent, cash, obligations, pillow_target
    )

    if calendar_rows is not None:
        obl_plan = Decimal("0")
        for r in calendar_rows:
            if (r.get("type") or "").strip() not in {"ESSENT", "DEBT", "ONEOFF"}:
                continue
            if (r.get("lifecycle") or "").strip() not in {"PLANNED", "CONFIRMED", "CONSUMED"}:
                continue
            if str(r.get("date") or "")[:7] != month:
                continue
            obl_plan += abs(Decimal(str(r["amount"]).strip()))
    else:
        obl_plan = obligations
    paired = monthly_budget.obligation_plan_fact(
        journal, calendar_rows, month, as_of
    )
    obl_plan_done = paired["plan_done"]
    obl_paid = paired["obl_paid"]
    obl_overrun = max(Decimal("0"), obl_paid - obl_plan_done)

    pillow_d = Decimal(str(pillow_target))
    fact_pillow = Decimal(str(cash)) - obligations - state["remaining"]
    fact_pillow_gap = max(Decimal("0"), pillow_d - fact_pillow)
    fact_pillow_formed = fact_pillow >= pillow_d
    sources = monthly_budget.overrun_breakdown(
        cash, obligations, state["remaining"], pillow_target,
        state["overrun"], obl_overrun,
    )

    schedule = monthly_budget.life_outflow_schedule(
        state["remaining"], month_end, start, month_end, need_fn
    )

    def life_outflow(day):
        return schedule.get(day, need_fn(day))

    liquidity = monthly_budget.liquidity_plan(
        cash, by_date, start, income_date, life_outflow, pillow_target
    )
    combined = monthly_budget.combined_free(
        state["envelope_free"], liquidity["headroom"]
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
        "fact_pillow": fact_pillow,
        "fact_pillow_gap": fact_pillow_gap,
        "fact_pillow_formed": fact_pillow_formed,
        "life_from_extra": sources["life_from_extra"],
        "life_from_pillow": sources["life_from_pillow"],
        "obl_from_extra": sources["obl_from_extra"],
        "obl_from_pillow": sources["obl_from_pillow"],
        "envelope_free": state["envelope_free"],
        "liquidity_free": liquidity["headroom"],
        "liquidity_minimum": liquidity["minimum"],
        "liquidity_minimum_date": liquidity["minimum_date"],
        "available": combined["available"],
        "shortfall": combined["shortfall"],
        "source": combined["source"],
        "life_schedule": schedule,
        "life_outflow": life_outflow,
    }


def gather(model, journal, calendar_rows, credits_rows, open_d):
    """Собрать все показатели дашборда в один словарь-контекст."""
    as_of = dates.data_as_of_date(model, journal)
    start = dates.forecast_start_day(as_of)
    balance_row = dates.latest_balance_row(journal)
    effective = dates.effective_balance(journal)
    reported = str(effective) if effective is not None else balance_row["balance"]

    events = forecast.active_events(calendar_rows)
    by_date = forecast.group_by_date(events)
    # R-DEF-12/13: горизонт считает dates.horizon, не последняя дата событий.
    # Дата кредитной регулярки - из CREDITS: она тянет обязательный горизонт.
    horizon = dates.horizon(start, events, dates.next_debt_date(credits_rows))
    h_forecast = horizon.h_forecast

    l_norm = consumption.l_norm_from_model(model)
    full_months = consumption.full_months_count(model)
    buffer = consumption.confidence_buffer(full_months, confirm.has_open_high(open_d))
    prepaid_items = consumption.active_prepaid(journal, model, start, h_forecast)

    def need_fn(day):
        return consumption.living_need(l_norm, prepaid_items, day, buffer)[1]

    worksheet = forecast.build_worksheet(
        start, h_forecast, by_date, reported, living_need_fn=need_fn
    )
    tolerance = Decimal(model["arithmetic_residual_tolerance"])
    res_c, res_w, passed = forecast.arithmetic_check(worksheet, reported, tolerance)

    pillow_worst = min(r["day_min"] for r in worksheet)
    min_after_sched = min(r["cash_after_scheduled"] for r in worksheet)
    worst = forecast.worst_date(worksheet)
    h_emergency = date.fromisoformat(worst["date"])

    avail = emergency.available_cash(reported)
    income_date = emergency.next_income_date(by_date, start, h_forecast)
    cfloor = emergency.current_floor(by_date, start, income_date, avail)
    em_active = emergency.emergency_active(pillow_worst, min_after_sched, cfloor)
    caps = emergency.emergency_caps(
        by_date,
        start,
        h_emergency,
        avail,
        need_fn,
        Decimal(model.get("min_cash_required", "0")),
        Decimal(model["survival_floor"]),
        tolerance,
    )
    sim = emergency.solvency_simulation(
        by_date, start, h_emergency, caps, need_fn, tolerance
    )

    consumed, remaining, total_left = consumption.remaining_norm(journal, model, as_of)
    spent_mtd = sum(consumed.values(), Decimal("0"))

    # бонусный счет: последняя непустая Cashback в журнале (§9.2, DS-16)
    cashback, cashback_date = latest_cashback(journal)

    # нормы дня по месяцам горизонта (DS-15)
    month_norms = {}
    l_norm_total = sum(l_norm.values(), Decimal("0"))
    for row in worksheet:
        d = date.fromisoformat(row["date"])
        key = (d.year, d.month)
        if key not in month_norms:
            month_norms[key] = (
                l_norm_total / consumption.days_in_month(d) * (1 + buffer)
            )

    # кредиты: регулярка, сумма долга, очередь (порядок строк = приоритеты)
    active = [
        r for r in credits_rows if (r.get("status") or "").strip().upper() == "ACTIVE"
    ]
    next_regular = sum(
        (Decimal((r.get("payment") or "0").strip()) for r in active), Decimal("0")
    )
    debt_total = sum(
        (Decimal((r.get("balance") or "0").strip()) for r in active), Decimal("0")
    )
    target_floor = next_regular + l_norm_total / 2
    pillow_target_value = pillow_target(
        monthly_obligations(events, next_month(as_of.year, as_of.month)),
        l_norm_total,
    )
    # Б.5: бронь обязательств (R-DEF-08) и риски просрочки - чистые функции
    reserved = reserved_outflows(events, start, h_forecast)
    overdue = overdue_risks(events, worksheet)

    return {
        "as_of": as_of,
        "start": start,
        "reported": Decimal(reported),
        "available": avail,
        "h_forecast": h_forecast,
        "horizon": horizon,
        "open_d": open_d,
        "worksheet": worksheet,
        "worst_row": worst,
        "h_emergency": h_emergency,
        "pillow_worst": pillow_worst,
        "current_floor": cfloor,
        "income_date": income_date,
        "res_c": res_c,
        "res_w": res_w,
        "passed": passed,
        "em_active": em_active,
        "caps": caps,
        "sim": sim,
        "consumed": consumed,
        "remaining": remaining,
        "total_left": total_left,
        "spent_mtd": spent_mtd,
        "l_norm": l_norm,
        "full_months": full_months,
        "month_norms": month_norms,
        "month_norm_total": l_norm_total,
        "prepaid_items": prepaid_items,
        "buffer": buffer,
        "cashback": cashback,
        "cashback_date": cashback_date,
        "by_date": by_date,
        "need_fn": need_fn,
        "next_regular": next_regular,
        "debt_total": debt_total,
        "target_floor": target_floor,
        "credits": active,
        "pillow_target": pillow_target_value,
        "monthly": build_monthly_dashboard(
            journal, model, buffer, as_of, reported, by_date,
            pillow_target_value, need_fn, income_date,
            calendar_rows=calendar_rows,
        ),
        "has_debts": bool(active),
        "reserved": reserved,
        "overdue_risks": overdue,
    }


def first_failed_gate(model, em_active, incomplete, open_d):
    """§12.1: первый проваленный hard gate по приоритету.

    incomplete - признак [incomplete-calendar] из dates.horizon: горизонт
    короче обязательного замораживает P1 (R-DEF-12/13, §10.2, приоритет 4).
    open_d - открытый слой D, разобранный на краю: открытая HIGH
    замораживает P1 (приоритет 3, раньше календаря и аварийного режима).
    Допущения (ЖУРНАЛ): HG-00 - dashboard запускается только после PASS
    validate.py; HG-06 неприменим без запроса досрочки конкретного кредита.
    """
    if model.get("debt_freshness", "").upper() == "STALE":
        return "HG-01"
    if model.get("balance_scope", "").upper() == "UNKNOWN":
        return "HG-02"
    if confirm.has_open_high(open_d):
        return "HG-03"
    if incomplete:
        return "HG-04"
    if em_active:
        return "HG-05"
    return None


def max_prepay_possible(current_floor, next_regular, pillow_worst, pil_safe, gate):
    """§12.3: max(0, min(Current_Floor − Регулярка, Pillow − PIL_SAFE, payoff=0))."""
    if gate is not None or current_floor < 0:
        return Decimal("0")
    return max(Decimal("0"), min(current_floor - next_regular, pillow_worst - pil_safe))


def days_word(n):
    """Склонение слова день: 1 день, 2 дня, 5 дней, 11-14 дней, 21 день."""
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return "дней"
    last = n % 10
    if last == 1:
        return "день"
    if 2 <= last <= 4:
        return "дня"
    return "дней"


def next_month(year, month):
    """Кортеж (год, месяц) следующего календарного месяца."""
    return (year + 1, 1) if month == 12 else (year, month + 1)


def monthly_obligations(events, target_month):
    """Сумма модулей amount активных ESSENT и DEBT за месяц (year, month)."""
    total = Decimal("0")
    ym = tuple(target_month)
    for row in events or []:
        if row.get("type") not in ("ESSENT", "DEBT"):
            continue
        try:
            day = date.fromisoformat(str(row["date"])[:10])
            amount = Decimal(str(row["amount"]))
        except (KeyError, ValueError, InvalidOperation):
            continue
        if (day.year, day.month) == ym:
            total += abs(amount)
    return total


def pillow_target(monthly_oblig, l_norm_month):
    """Единая цель подушки: обязательства месяца + половина нормы жизни."""
    return Decimal(str(monthly_oblig)) + Decimal(str(l_norm_month)) / Decimal("2")


def _rows_from_target(worksheet, target_day):
    rows = []
    for row in worksheet or []:
        if row.get("day_min") is None:
            continue
        try:
            row_day = date.fromisoformat(str(row["date"])[:10])
        except (KeyError, ValueError):
            continue
        if row_day >= target_day:
            rows.append(row)
    return rows


def prepay_counter(worksheet, target_day, cushion_target):
    """Доступно сверх цели подушки по худшему day_min с даты внесения."""
    rows = _rows_from_target(worksheet, target_day)
    if not rows:
        return Decimal("0")
    lowest = min(Decimal(str(r["day_min"])) for r in rows)
    return max(Decimal("0"), lowest - Decimal(str(cushion_target)))


def pillow_formed(worksheet, target_day, cushion_target):
    """Подушка сформирована, если ни в один день от внесения не ниже цели."""
    rows = _rows_from_target(worksheet, target_day)
    if not rows:
        return False
    lowest = min(Decimal(str(r["day_min"])) for r in rows)
    return lowest >= Decimal(str(cushion_target))


def _queue_sort_key(item):
    idx, loan = item
    raw_no = str(loan.get("no") or "").strip()
    first = raw_no.split()[0] if raw_no else ""
    num = int(first) if first.isdigit() else 10**9
    return (num, idx)


def _ordered_active_loans(loans):
    active = [
        (i, loan)
        for i, loan in enumerate(loans or [])
        if str(loan.get("status") or "").strip().upper() == "ACTIVE"
    ]
    active.sort(key=_queue_sort_key)
    return [loan for _, loan in active]


def prepay_plan(counter, loans, target_day, debt_as_of_day):
    """Разлив доступного счетчика по очереди активных кредитов.

    Цена полного закрытия - тело плюс оценка процентов до даты внесения.
    Тег шага: полное закрытие по оценке или частичное погашение."""
    remaining = money(Decimal(str(counter)))
    if remaining <= 0:
        return []
    steps = []
    for loan in _ordered_active_loans(loans):
        if remaining <= 0:
            break
        try:
            body = Decimal(str(loan.get("balance") or "0").strip())
        except InvalidOperation:
            continue
        interest = debt.loan_interest_estimate(
            body, loan.get("rate"), debt_as_of_day, target_day
        )
        payoff_est = money(body + interest)
        tol = debt.payoff_tolerance(body)
        if payoff_est <= 0:
            continue
        full_close = remaining >= payoff_est
        amount = payoff_est if full_close else remaining
        amount = money(amount)
        if amount <= 0:
            continue
        steps.append(
            {
                "name": str(loan.get("no") or "").strip(),
                "amount": amount,
                "full_close": full_close,
                "body": body,
                "interest": interest,
                "tol": tol,
                "payoff_est": payoff_est,
            }
        )
        remaining = money(remaining - amount)
    return steps


def _default_pillow_target(ctx):
    as_of = ctx.get("as_of") or ctx.get("start")
    if not isinstance(as_of, date):
        as_of = date.fromisoformat(str(as_of)[:10])
    events = []
    for rows in (ctx.get("by_date") or {}).values():
        events.extend(rows)
    oblig = monthly_obligations(events, next_month(as_of.year, as_of.month))
    norm = ctx.get("month_norm_total")
    norm_dec = Decimal(str(norm)) if norm is not None else Decimal("0")
    return pillow_target(oblig, norm_dec)


def envelope_forecast_worksheet(ctx):
    """Worksheet с распределением остатка L в текущем месяце."""
    monthly = ctx.get("monthly")
    if not monthly:
        return ctx.get("worksheet") or []
    schedule = monthly.get("life_schedule") or {}
    need_fn = ctx.get("need_fn") or (lambda day: Decimal("0"))
    life_outflow = monthly.get("life_outflow") or (
        lambda day: schedule.get(day, need_fn(day))
    )
    return forecast.build_worksheet(
        ctx["start"],
        ctx["h_forecast"],
        ctx.get("by_date") or {},
        ctx["available"],
        living_need_fn=life_outflow,
    )


def resolve_prepay_view(ctx, model):
    """Единый расчет блока досрочного погашения для дашборда и команды."""
    target_day = ctx.get("as_of") or ctx.get("start")
    if not isinstance(target_day, date):
        target_day = date.fromisoformat(str(target_day)[:10])
    raw_target = ctx.get("pillow_target")
    target = (
        Decimal(str(raw_target))
        if raw_target is not None
        else _default_pillow_target(ctx)
    )
    monthly = ctx.get("monthly")
    worksheet = envelope_forecast_worksheet(ctx)
    counter = prepay_counter(worksheet, target_day, target)
    if monthly:
        counter = min(counter, Decimal(str(monthly["available"])))
    formed = pillow_formed(worksheet, target_day, target)
    raw_as_of = str(model.get("debt_as_of_date") or "").strip()
    try:
        debt_as_of = date.fromisoformat(raw_as_of) if raw_as_of else target_day
    except ValueError:
        debt_as_of = target_day
    steps = (
        prepay_plan(counter, ctx.get("credits") or [], target_day, debt_as_of)
        if counter > 0
        else []
    )
    rows = _rows_from_target(worksheet, target_day)
    if rows:
        worst_row = min(rows, key=lambda r: Decimal(str(r["day_min"])))
        worst_date_text = f"{date.fromisoformat(str(worst_row['date'])[:10]):%d.%m.%Y}"
    else:
        worst_date_text = f"{target_day:%d.%m.%Y}"
    return {
        "target": target,
        "formed": formed,
        "counter": counter,
        "target_day": target_day,
        "target_date_text": f"{target_day:%d.%m.%Y}",
        "worst_date_text": worst_date_text,
        "steps": steps,
    }


def print_prepay_block(ctx, model, view=None, width=None):
    """Печать счетчика и плана внесения с переносом строк по ширине."""
    w = width if width is not None else _terminal_width()
    view = view if view is not None else resolve_prepay_view(ctx, model)
    if view["counter"] <= 0 or not view["steps"]:
        m = ctx.get("monthly") or {}
        shortfall = Decimal(str(m.get("shortfall", Decimal("0"))))
        if shortfall > 0:
            text = messages.PREPAY_HOLD_PILLOW.format(gap=fmt(money(shortfall)))
            lines = wrap_words(text, width=w, indent="  ")
        elif m and Decimal(str(m.get("available", Decimal("1")))) == 0:
            lines = wrap_words(messages.PREPAY_HOLD_NO_EXTRA, width=w, indent="  ")
        else:
            lines = wrap_words(messages.PREPAY_UNAVAILABLE_LINE, width=w, indent="  ")
        for line in lines:
            print(line)
        return view
    available = messages.PREPAY_AVAILABLE_LINE.format(
        amount=fmt(money(view["counter"]))
    )
    for line in wrap_words(available, width=w, indent="  "):
        print(line)
    date_line = messages.PREPAY_DATE_LINE.format(date=view["target_date_text"])
    for line in wrap_words(date_line, width=w, indent="  "):
        print(line)
    for line in wrap_words(messages.PREPAY_PLAN_HEADER, width=w, indent="  "):
        print(line)
    for idx, step in enumerate(view["steps"], 1):
        tag = (
            messages.PREPAY_TAG_FULL
            if step["full_close"]
            else messages.PREPAY_TAG_PARTIAL
        )
        step_text = messages.PREPAY_PLAN_STEP.format(
            n=idx,
            name=step["name"],
            body=fmt(money(step["body"])),
            amount=fmt(money(step["amount"])),
            tag=tag,
        ).lstrip()
        for line in wrap_words(step_text, width=w, indent="    "):
            print(line)
    footer = messages.PREPAY_PLAN_FOOTER.format(
        worst_date=view["worst_date_text"],
        target=fmt(money(view["target"])),
    )
    for line in wrap_words(footer, width=w, indent="  "):
        print(line)
    return view


def format_queue_lines(credits_rows):
    """Очередь активных кредитов в столбик со стрелками -> между строками."""
    loans = _ordered_active_loans(credits_rows)
    lines = []
    for i, loan in enumerate(loans):
        arrow = " ->" if i < len(loans) - 1 else ""
        bal = money(Decimal(str(loan.get("balance") or "0")))
        name = str(loan.get("no") or "").strip()
        lines.append(f"  №{name} [{fmt(bal)} ₽]{arrow}")
    return lines


def print_living_daily_block(ctx, model, plan, width=None):
    """Строка дневной суммы на жизнь или объяснение сценария вместо нуля.

    Не печатается в аварийном режиме и при неподтвержденном составе остатка
    (balance_scope = UNKNOWN). Ноль после округления вниз не выводится - вместо
    него печатается конкретный сценарий через перенос wrap_words.
    """
    if ctx.get("em_active"):
        return
    if str(model.get("balance_scope", "")).strip().upper() == "UNKNOWN":
        return
    raw_target = ctx.get("pillow_target")
    if raw_target is None:
        raw_target = ctx.get("target_floor", Decimal("0"))
    target = Decimal(str(raw_target))
    by_date = ctx.get("by_date") or {}
    income_date = ctx["income_date"]
    res = living_daily_limit(
        ctx["available"],
        by_date,
        ctx["start"],
        income_date,
        plan["living"],
        target,
    )
    kind = res["kind"]
    if kind == "skip":
        return

    w = width if width is not None else _terminal_width()
    income_rows = by_date.get(income_date.isoformat(), [])
    names = [
        str(r.get("event") or r.get("name") or "").strip()
        for r in income_rows
        if r.get("type") == "INCOME"
        and str(r.get("event") or r.get("name") or "").strip()
    ]
    income_found = bool(names)

    if kind == "tight":
        text = messages.LIVING_DAILY_TIGHT.format(
            date=f"{date.fromisoformat(res['date']):%d.%m.%Y}",
            min_amount=fmt(money(res["min_amount"])),
            target=fmt(money(target)),
        )
        for line in wrap_words(text, width=w, indent="  "):
            print(line)
        if not income_found:
            step_text = messages.LIVING_DAILY_ADD_INCOME_STEP
            for line in wrap_words(step_text, width=w, indent="  "):
                print(line)
        return

    if kind == "structural":
        text = messages.LIVING_DAILY_STRUCTURAL.format(
            date=f"{date.fromisoformat(res['date']):%d.%m.%Y}",
            min_amount=fmt(money(res["min_amount"])),
            target=fmt(money(target)),
            gap=fmt(money(res["gap"])),
        )
        for line in wrap_words(text, width=w, indent="  "):
            print(line)
        for line in wrap_words(messages.LIVING_DAILY_CHECK_STEP, width=w, indent="  "):
            print(line)
        if not income_found:
            step_text = messages.LIVING_DAILY_ADD_INCOME_STEP
            for line in wrap_words(step_text, width=w, indent="  "):
                print(line)
        return

    label = messages.ENVELOPE_LIVING_DAILY
    print(f"  {label:32s} {fmt(money(res['amount']))} ₽")
    if res["below_norm"]:
        text = messages.LIVING_DAILY_BELOW_NORM.format(target=fmt(money(target)))
        for line in wrap_words(text, width=w, indent="  "):
            print(line)
    if not income_found:
        note = messages.LIVING_DAILY_NO_INCOME_NOTE.format(
            date=f"{income_date:%d.%m.%Y}"
        )
        for line in wrap_words(note, width=w, indent="  "):
            print(line)


def print_monthly_budget_block(ctx):
    """Печать конвертов жизни и обязательств, подушки и одного состояния денег."""
    p = ctx.get("monthly")
    pillow = Decimal(str(ctx.get("pillow_target", ctx.get("target_floor", Decimal("0")))))
    if p is None:
        p = {
            "opening_budget": Decimal("0"),
            "life_spent": Decimal("0"),
            "remaining": Decimal("0"),
            "overrun": Decimal("0"),
            "obligations": Decimal("0"),
            "obl_plan": Decimal("0"),
            "obl_paid": Decimal("0"),
            "obl_overrun": Decimal("0"),
            "available": ctx.get("available", Decimal("0")),
            "shortfall": Decimal("0"),
            "source": "envelope",
        }
    as_of = ctx["as_of"]
    income_date = ctx.get("income_date") or as_of
    income_text = f"{income_date:%d.%m.%Y}"
    width = _terminal_width()

    def emit_wrap(text):
        for line in wrap_words(text, width=width):
            print(line)

    def emit_row(label, amount):
        print(f"  {label:32s} {fmt(money(amount))} ₽")

    def emit_sources(total, fe, fp, key_extra, key_both, key_pillow):
        fe = Decimal(str(fe))
        fp = Decimal(str(fp))
        if fe > 0 and fp > 0:
            text = key_both.format(
                overrun=fmt(money(total)),
                from_extra=fmt(money(fe)),
                from_pillow=fmt(money(fp)),
            )
        elif fe > 0:
            text = key_extra.format(overrun=fmt(money(total)))
        else:
            text = key_pillow.format(overrun=fmt(money(total)))
        emit_wrap(text)

    title = messages.MONTHLY_TITLE.format(
        month_name=messages.MONTHS_ACC[as_of.month],
        year=as_of.year,
    )
    print(title)
    emit_row(messages.MONTHLY_ACCOUNT, ctx["available"])
    emit_row(messages.MONTHLY_OPENING, p["opening_budget"])

    if p["life_spent"] > 0:
        emit_row(messages.MONTHLY_SPENT, p["life_spent"])
    else:
        emit_wrap(messages.MONTHLY_SPENT_NONE)

    overrun = Decimal(str(p.get("overrun", Decimal("0"))))
    if p["remaining"] > 0:
        emit_row(messages.MONTHLY_REMAINING, p["remaining"])
    elif overrun > 0:
        emit_sources(
            overrun, p.get("life_from_extra", 0), p.get("life_from_pillow", 0),
            messages.MONTHLY_LIFE_OVER_EXTRA, messages.MONTHLY_LIFE_OVER_BOTH,
            messages.MONTHLY_LIFE_OVER_PILLOW,
        )
    else:
        emit_wrap(messages.MONTHLY_ENV_EMPTY)

    emit_row(messages.MONTHLY_OBL_PLAN, p.get("obl_plan", p["obligations"]))
    obl_paid = Decimal(str(p.get("obl_paid", Decimal("0"))))
    if obl_paid > 0:
        emit_row(messages.MONTHLY_OBL_PAID, obl_paid)
    else:
        emit_wrap(messages.MONTHLY_OBL_PAID_NONE)
    if p["obligations"] > 0:
        emit_row(messages.MONTHLY_OBL_LEFT, p["obligations"])
    else:
        emit_wrap(messages.MONTHLY_OBL_NONE)

    obl_over = Decimal(str(p.get("obl_overrun", Decimal("0"))))
    if obl_over > 0:
        emit_sources(
            obl_over, p.get("obl_from_extra", 0), p.get("obl_from_pillow", 0),
            messages.MONTHLY_OBL_OVER_EXTRA, messages.MONTHLY_OBL_OVER_BOTH,
            messages.MONTHLY_OBL_OVER_PILLOW,
        )

    shortfall = Decimal(str(p.get("shortfall", Decimal("0"))))
    fact_formed = p.get("fact_pillow_formed")
    if fact_formed is None:
        fact_formed = shortfall <= 0
    fact_pillow = p.get("fact_pillow")
    fact_gap = Decimal(str(p.get("fact_pillow_gap", Decimal("0"))))

    if fact_formed:
        emit_row(messages.MONTHLY_PILLOW_FORMED, pillow)
    elif fact_pillow is not None and Decimal(str(fact_pillow)) > 0:
        emit_row(messages.MONTHLY_PILLOW_UNFORMED, Decimal(str(fact_pillow)))
    else:
        emit_wrap(messages.MONTHLY_PILLOW_UNFORMED)

    def emit_pillow_steps(gap_amount):
        emit_wrap(messages.PILLOW_STEP1.format(
            gap=fmt(money(gap_amount)), income=income_text
        ))
        emit_wrap(messages.PILLOW_STEP2)
        emit_wrap(messages.PILLOW_STEP3)

    if not fact_formed:
        if fact_gap > 0:
            emit_wrap(messages.MONTHLY_FACT_PILLOW_GAP.format(
                target=fmt(money(pillow)), gap=fmt(money(fact_gap))
            ))
        emit_wrap(messages.PILLOW_UNFORMED_PLAN_TITLE)
        emit_pillow_steps(max(fact_gap, shortfall))
    elif shortfall > 0:
        min_date = p.get("liquidity_minimum_date") or income_date
        emit_wrap(messages.PILLOW_RISK_NOTE.format(
            date=f"{min_date:%d.%m.%Y}", gap=fmt(money(shortfall))
        ))
        emit_wrap(messages.PILLOW_RISK_PLAN_TITLE)
        emit_pillow_steps(shortfall)
    elif Decimal(str(p["available"])) > 0:
        emit_row(messages.MONTHLY_AVAILABLE, p["available"])
        if p.get("source") == "liquidity":
            min_date = p.get("liquidity_minimum_date") or income_date
            emit_wrap(messages.MONTHLY_AVAIL_WHY_LIQ.format(
                date=f"{min_date:%d.%m.%Y}",
                minimum=fmt(money(p.get("liquidity_minimum", pillow))),
                target=fmt(money(pillow)),
                amount=fmt(money(p["available"])),
            ))
        else:
            emit_wrap(messages.MONTHLY_AVAIL_WHY_ENV)
    else:
        emit_wrap(messages.MONTHLY_NO_EXTRA_TITLE)
        if p.get("source") == "liquidity":
            min_date = p.get("liquidity_minimum_date") or income_date
            emit_wrap(messages.MONTHLY_NO_EXTRA_LIQ.format(
                date=f"{min_date:%d.%m.%Y}",
                target=fmt(money(pillow)),
                income=income_text,
            ))
        else:
            emit_wrap(messages.MONTHLY_NO_EXTRA_ENV)


def print_envelope_block(ctx, model, plan, prepay_day=None):
    """Конверты до ближайшего дохода и единая цель подушки безопасности.

    prepay_day оставлен в сигнатуре для старых вызовов и не используется."""
    split = envelope_split(
        ctx["available"],
        plan["obligations"],
        plan["living"],
        Decimal(model.get("pil_critical", "0")),
        ctx["target_floor"],
    )
    n_days = (ctx["income_date"] - ctx["start"]).days + 1
    day_word = days_word(n_days)
    income_rows = (ctx.get("by_date") or {}).get(ctx["income_date"].isoformat(), [])
    names = [
        str(r.get("event") or r.get("name") or "").strip()
        for r in income_rows
        if r.get("type") == "INCOME"
        and str(r.get("event") or r.get("name") or "").strip()
    ]
    if names:
        title = messages.ENVELOPE_TITLE.format(
            income_name=", ".join(names),
            date=f"{ctx['income_date']:%d.%m.%Y}",
            n=n_days,
            day_word=day_word,
        )
    else:
        title = messages.ENVELOPE_TITLE_NO_INCOME.format(
            date=f"{ctx['income_date']:%d.%m.%Y}",
            n=n_days,
            day_word=day_word,
        )
    print(title)
    living_label = (
        messages.ENVELOPE_LIVING if names else messages.ENVELOPE_LIVING_NO_INCOME
    )
    rows = [
        (messages.ENVELOPE_MANDATORY, plan["obligations"]),
        (living_label, plan["living"]),
        (messages.ENVELOPE_NEEDED, split["needed"]),
        (messages.ENVELOPE_ACCOUNT, ctx["available"]),
    ]
    if split["left"] < 0:
        rows.append((messages.ENVELOPE_SHORT, -split["left"]))
    for label, amount in rows:
        print(f"  {label:32s} {fmt(money(amount))} ₽")
    print_living_daily_block(ctx, model, plan)
    if ctx["em_active"] and ctx["sim"]["passed"]:
        daily = even_daily_cap(ctx["caps"], ctx["start"], ctx["income_date"])
        if daily > 0:
            days = (ctx["income_date"] - ctx["start"]).days + 1
            total = daily * days
            print(
                f"  {messages.EMERGENCY_TOTAL.format(total=fmt_int(total), days=days)}"
            )
    if split["left"] < 0:
        return
    print()
    print(messages.PILLOW_BLOCK_TITLE)
    view = resolve_prepay_view(ctx, model)
    print(f"  {messages.PILLOW_TARGET_LABEL:32s} {fmt(money(view['target']))} ₽")
    status = (
        messages.PILLOW_STATUS_FORMED
        if view["formed"]
        else messages.PILLOW_STATUS_NOT_FORMED
    )
    print(f"  {messages.PILLOW_STATUS_LABEL:32s} {status}")
    print(f"  {messages.ENVELOPE_SURPLUS:32s} {fmt(money(view['counter']))} ₽")


def monthly_rollout(worksheet, target_floor):
    """Б.9: 'Что дальше' - помесячная раскладка по конвертам (чистая функция).

    Агрегирует daily worksheet: доходы (early+regular), обязательные
    платежи (|scheduled|+|deferred| - ESSENT/DEBT/ONEOFF, как в конвертах),
    жизнь (living_need), остаток на последний день месяца в горизонте,
    избыток сверх подушки (target_floor, только положительный).
    truncated - месяц обрезан концом прогноза (последнее событие календаря).
    """
    months = {}
    order = []
    for row in worksheet:
        d = date.fromisoformat(row["date"])
        key = (d.year, d.month)
        if key not in months:
            months[key] = {
                "income": Decimal("0"),
                "obligations": Decimal("0"),
                "living": Decimal("0"),
                "closing": None,
                "last_day": d,
            }
            order.append(key)
        m = months[key]
        m["income"] += row["early_income"] + row["regular_income"]
        m["obligations"] += abs(row["scheduled_outflows"])
        m["obligations"] += abs(row["deferred_outflows"])
        m["living"] += row["living_need"]
        m["closing"] = row["cash_close"]
        m["last_day"] = d
    result = []
    for key in order:
        m = months[key]
        over = m["closing"] - target_floor
        result.append(
            {
                **m,
                "year": key[0],
                "month": key[1],
                "over": over if over > 0 else Decimal("0"),
                "truncated": m["last_day"].day
                != consumption.days_in_month(m["last_day"]),
            }
        )
    return result


def print_month_gap(ctx, m, days_in_month, days_left, norm_total, width=None):
    """Разрыв до единой цели подушки месяца и дневной лимит с переносом строк."""
    w = width if width is not None else _terminal_width()
    target = Decimal(str(ctx["pillow_target"]))
    gap = target - m["closing"]
    texts = [messages.PILLOW_GAP_FACT.format(gap=fmt(money(gap)))]
    headroom = m["closing"] + m["living"] - target
    if headroom <= 0:
        texts.append(messages.PILLOW_GAP_NO_LIFE)
    else:
        per_day_raw = headroom / days_left if days_left > 0 else Decimal("0")
        texts.append(
            messages.PILLOW_GAP_TIGHTEN.format(per_day=fmt(money(per_day_raw)))
        )
        norm_day_raw = norm_total / days_in_month
        if days_left <= 0 or per_day_raw * 2 < norm_day_raw:
            texts.append(messages.PILLOW_GAP_STRUCTURAL)
    for text in texts:
        for line in wrap_words(text, width=w, indent="    "):
            print(line)


def print_next_section(ctx, width=None):
    """Прогноз по месяцам от единой цели подушки с пояснением в конце."""
    w = width if width is not None else _terminal_width()
    as_of = ctx["as_of"]
    target = Decimal(str(ctx["pillow_target"]))
    days_in_month = consumption.days_in_month(as_of)
    days_left = days_in_month - as_of.day
    norm_total = ctx["month_norm_total"]
    worksheet = envelope_forecast_worksheet(ctx)
    for line in wrap_words(messages.MONTH_FORECAST_NOTE, width=w):
        print(line)
    first = date.fromisoformat(worksheet[0]["date"])
    for m in monthly_rollout(worksheet, target):
        if m["truncated"]:
            end = messages.MONTH_TRUNCATED.format(day=f"{m['last_day']:%d.%m.}")
        else:
            end = f"{m['last_day']:%d.%m.}"
        if (m["year"], m["month"]) == (first.year, first.month):
            start = first
        else:
            start = date(m["year"], m["month"], 1)
        title = messages.MONTH_RESULT.format(
            month=messages.MONTHS_GEN[m["month"]],
            start=f"{start:%d.%m.}",
            end=end,
        )
        for line in wrap_words(title, width=w, indent="  "):
            print(line)
        closing = messages.MONTH_CLOSING_LINE.format(amount=fmt(money(m["closing"])))
        for line in wrap_words(closing, width=w, indent="    "):
            print(line)
        if m["closing"] > target:
            over = messages.MONTH_OVER_LINE.format(
                amount=fmt(money(m["closing"] - target))
            )
            for line in wrap_words(over, width=w, indent="    "):
                print(line)
        elif m["closing"] < target:
            floor = messages.MONTH_FLOOR_LINE.format(amount=fmt(money(target)))
            for line in wrap_words(floor, width=w, indent="    "):
                print(line)
            text = messages.MONTH_FORECAST_UNFORMED.format(
                gap=fmt(money(target - m["closing"]))
            )
            for line in wrap_words(text, width=w, indent="    "):
                print(line)
            if not ctx["horizon"].incomplete:
                if m["year"] == as_of.year and m["month"] == as_of.month:
                    m_days, m_left = days_in_month, days_left
                else:
                    m_days = consumption.days_in_month(date(m["year"], m["month"], 1))
                    m_left = m_days
                print_month_gap(ctx, m, m_days, m_left, norm_total, width=w)
        else:
            for line in wrap_words(messages.MONTH_FORECAST_EXACT, width=w, indent="    "):
                print(line)
    note = f"[{messages.NEXT_NOTE}]"
    for line in wrap_words(note, width=w, indent="    "):
        print(line)


def even_daily_cap(caps, start_day, income_date):
    """Усредненный дневной лимит до дохода: сумма бюджетов сегментов,
    поделенная на дни окна, вниз до целого рубля
    (D-002 (округление только на выводе)). Сегменты §11.2 остаются
    машинными; пользователю выходит одно число.
    Окно бюджетов и окно усреднения - одно: дни сегмента позже дня дохода
    в бюджет не входят, иначе деньги после дохода выдавались бы за деньги
    до него. Честный floor: при бюджете меньше рубля в день возвращается 0,
    нулевую формулировку печатает вызывающий (D-025 (конверты)).
    Известное упрощение: когда H_emergency раньше дня дохода, бюджеты
    покрывают меньше дней, чем окно усреднения - число занижено
    (безопасное направление); формулировки вывода не меняются.
    """
    total_days = (income_date - start_day).days + 1
    if total_days <= 0:
        return Decimal("0")
    spendable = Decimal("0")
    for seg in caps:
        last = min(seg["end"], income_date)
        days = (last - seg["start"]).days + 1
        if days > 0:
            spendable += Decimal(seg["daily_cap_floor"]) * days
    if spendable <= 0:
        return Decimal("0")
    return (spendable / total_days).to_integral_value(rounding=ROUND_FLOOR)


def print_worst_day_advice(ctx):
    """Б.7: минус по кассе при норме трат; норма зашита в строку (16.12).
    Лимит печатается здесь, только если аварийный режим не активен -
    иначе его печатает блок режима, чтобы число не дублировалось."""
    d_str = f"{ctx['h_emergency']:%d.%m.%Y}"
    key = (ctx["h_emergency"].year, ctx["h_emergency"].month)
    norm = ctx["month_norms"].get(key, Decimal("0"))
    print(
        messages.WORST_DAY_MINUS.format(
            date=d_str,
            amount=fmt(money(-ctx["pillow_worst"])),
            norm=fmt(money(norm)),
        )
    )
    if ctx["em_active"]:
        return
    daily = even_daily_cap(ctx["caps"], ctx["start"], ctx["income_date"])
    if daily > 0:
        print(
            messages.WORST_DAY_CAP.format(
                n=daily, date=f"{ctx['income_date']:%d.%m.%Y}"
            )
        )
    else:
        # свободного бюджета нет вовсе - минус делает жизнь, не обязательства
        print(
            messages.EMERGENCY_ZERO_BUDGET.format(
                date=d_str, income=f"{ctx['income_date']:%d.%m.%Y}"
            )
        )


def print_emergency_instructions(ctx):
    """Б.7: аварийный режим - пользовательский слой: разъясняющие тексты
    (24.11): вводный абзац и одно усредненное число до дня дохода,
    закрепление. Сумма окна выводится в блоке конвертов выше. Лимит не публикуется
    при структурном провале solvency (D-013 (caps при solvency
    FAIL)) - печатается честный выход без дат (D-055 (заголовок аварийного
    режима) п.3)."""
    if not ctx["sim"]["passed"]:
        # лимиты построены, но траектория все равно в минус -
        # причина структурная (обязательства vs доход), не в данных
        print(messages.EMERGENCY_STRUCTURAL_EXIT)
        return
    print(messages.EMERGENCY_MODE_INTRO)
    daily = even_daily_cap(ctx["caps"], ctx["start"], ctx["income_date"])
    income_date = f"{ctx['income_date']:%d.%m.%Y}"
    if daily > 0:
        print(messages.EMERGENCY_DAILY_LIMIT.format(n=fmt_int(daily), date=income_date))
    else:
        print(messages.EMERGENCY_DAILY_ZERO.format(date=income_date))
    print(messages.EMERGENCY_MODE_NOTE)


def print_debt_block(ctx, model, gate, max_prepay=None, width=None):
    """Долговой блок: заморозка по гейту, иначе счетчик и план внесения."""
    w = width if width is not None else _terminal_width()
    if not ctx.get("has_debts"):
        return
    print()
    if gate == "HG-05":
        for line in wrap_words(messages.PREPAY_FROZEN_LINE, width=w, indent="  "):
            print(line)
        return
    if gate is not None:
        advice = blocker_advice(gate, ctx["h_emergency"], ctx["horizon"], ctx["open_d"])
        frozen = messages.PREPAY_FROZEN_REASON.format(reason=advice)
        for line in wrap_words(frozen, width=w, indent="  "):
            print(line)
        return
    print_prepay_block(ctx, model, width=w)


def print_footer(ctx):
    """Футер пользовательского слоя: только бонусный счет при наличии даты.

    Норма дня и дни до конца месяца из футера убраны (условность слоя вывода);
    без даты бонуса футер ничего не печатает."""
    if ctx["cashback_date"]:
        print(f"{messages.BONUS_LINE} {fmt(money(ctx['cashback']))}")


def quick_dashboard(ctx, model):
    """Быстрый дашборд §14.1 - пользовательский слой (Б.7): без кодов и
    шифровок; каждое предупреждение - с ближайшим шагом.
    Порядок: конверты -> долговой блок -> худший день -> аварийный режим;
    статус, причина, действие читаются связным текстом (16.12)."""
    gate = first_failed_gate(
        model, ctx["em_active"], ctx["horizon"].incomplete, ctx["open_d"]
    )
    print(f"{messages.DATA_AS_OF}: {ctx['as_of']:%d.%m.%Y}")
    print_monthly_budget_block(ctx)
    print_debt_block(ctx, model, gate)
    if ctx["pillow_worst"] < 0:
        print_worst_day_advice(ctx)
    if ctx["em_active"]:
        print_emergency_instructions(ctx)
    print_overdue_risks(ctx["overdue_risks"])
    print_footer(ctx)
    if not ctx["passed"]:
        print(messages.ARITH_FAIL)


def prepaid_inventory_now(prepaid_items, start_day):
    """§10.4: остаточная стоимость = Σ будущих таяний от ForecastStartDay до cover_end.

    STOCK: amount/period × оставшиеся дни покрытия.
    RARE: amount/period_months × оставшиеся целые месяцы покрытия.
    Известный дефект: целые месяцы для RARE при ForecastStartDay внутри
    месяца запрещены (§16 VAL-PREPAID-05: "Для RARE нельзя использовать
    целые remaining_future_months, если ForecastStartDay внутри месяца.
    Нарушение -> INV-PREPAID-05"; R-PREPAID-02: дневное таяние =
    amount / period_months / days_in_month). Формула целых месяцев здесь
    - не норма. Адрес починки: Фаза Е.
    """
    total = Decimal("0")
    for it in prepaid_items:
        if it["kind"] == "STOCK":
            first = max(start_day, it["cover_start"])
            if first <= it["cover_end"]:
                days_left = (it["cover_end"] - first).days + 1
                total += it["amount"] / it["period"] * days_left
        else:
            y, m = max(it["cover_start_month"], (start_day.year, start_day.month))
            ey, em = it["cover_end_month"]
            months_left = (ey - y) * 12 + (em - m) + 1
            total += it["amount"] / it["period_months"] * months_left
    return total


def full_report(ctx, model, problems=None):
    """Полный дашборд §14.2 - доклад (Б.9).

    Структура: конверты, подушка и предупреждения, прогноз по месяцам,
    долги, проблемы, футер (норма дня, бонус)."""
    gate = first_failed_gate(
        model, ctx["em_active"], ctx["horizon"].incomplete, ctx["open_d"]
    )
    print(f"\n=== {messages.REPORT_TITLE.format(date=f'{ctx['as_of']:%d.%m.%Y}')} ===")
    print_monthly_budget_block(ctx)
    if ctx["pillow_worst"] < 0:
        print_worst_day_advice(ctx)
    if ctx["em_active"]:
        print_emergency_instructions(ctx)
    print_overdue_risks(ctx["overdue_risks"])

    print(f"\n=== {messages.MONTH_FORECAST_TITLE} ===")
    print_next_section(ctx)

    if ctx["has_debts"]:
        print(f"\n=== {messages.SECTION_DEBT} ===")
        print(f"  {messages.DEBT_TOTAL}: {fmt(money(ctx['debt_total']))} ₽")
        print(f"  {messages.NEXT_REGULAR_R}: {fmt(money(ctx['next_regular']))} ₽")
        q_lines = format_queue_lines(ctx.get("credits") or [])
        if q_lines:
            print(f"  {messages.PAYOFF_QUEUE}:")
            for q_line in q_lines:
                print(q_line)
        print_debt_block(ctx, model, gate)

    # наполнение из слоя D (### 4.2): открытые записи по срочности;
    # структурный дефицит - первой строкой срочных (трофей 19.11)
    high = [
        p for p in problems or [] if p.get("Severity", "").strip().upper() == "HIGH"
    ]
    medium = [
        p for p in problems or [] if p.get("Severity", "").strip().upper() != "HIGH"
    ]
    if not ctx["sim"]["passed"]:
        high.append({"ID": "", "Event": messages.PROBLEM_STRUCTURAL, "Action": ""})

    def show_problems(label, items):
        if not items:
            print(f"  {label}: {messages.NO_PROBLEMS}")
            return
        print(f"  {label}:")
        for p in items:
            pid = p.get("ID", "").strip()
            head = f"{pid}: " if pid else ""
            action = p.get("Action", "").strip()
            tail = f" - {action}" if action else ""
            print(f"    {head}{p.get('Event', '').strip()}{tail}")

    if high or medium:
        print(f"\n=== {messages.SECTION_PROBLEMS} ===")
        show_problems(messages.HIGH_PROBLEMS, high)
        show_problems(messages.MEDIUM_PROBLEMS, medium)

    print_footer(ctx)
    if not ctx["passed"]:
        print(messages.ARITH_FAIL)
