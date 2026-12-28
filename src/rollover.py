"""Фаза В: факт месяца для L_fact (spec:l-fact-month, spec:provisional-periods, spec:prepaid-inventory).

month_fact собирает потребление календарного месяца по компонентам:
REG нетто по знаку (spec:error-corrections), prepaid помесячно, provisional с дефолтными
периодами (spec:provisional-periods, D-065 (provisional входит в L_fact)), RARE-service целиком в месяце покупки
(spec:rare-service-rule). Неопознанные категории молча исключаются - перед закрытием
страж обязан проверить consumption.unresolved_rows (spec:l-norm-alias, spec:lnorm-full-month).
"""

from collections import namedtuple
import re
from datetime import date, timedelta
from decimal import Decimal

import messages
from consumption import (
    COMPONENTS,
    active_prepaid,
    add_months,
    apply_reclass,
    correction_excluded_ids,
    days_in_month,
    is_provisional,
    is_rare_service,
    parse_period,
    reclass_overrides,
    resolve_component,
    unresolved_rows,
    full_months_list,
    l_norm_from_model,
)

# Дефолтные периоды provisional без периода (spec:provisional-periods, D-065 (provisional default period)): Еда - 21 день,
# прочие живые - 30; RARE без периода - 1 месяц (ветка RARE ниже).
PROVISIONAL_DEFAULT_DAYS = {
    "COMP_FOOD": 21,
    "COMP_HOUSEHOLD": 30,
    "COMP_HEALTH": 30,
    "COMP_CARE": 30,
}


def _month_share(item, year, month):
    """Доля prepaid-позиции в месяце (year, month).

    STOCK - amount x дни покрытия внутри месяца / period; RARE - ровно
    amount / period_months за каждый месяц покрытия. Одно деление за
    месяц, без суммирования ежедневных округлений (иначе 1000/31 x 31
    день не сошлось бы ровно в 1000).
    """
    if item["kind"] == "STOCK":
        first = date(year, month, 1)
        last = date(year, month, days_in_month(first))
        lo = max(item["cover_start"], first)
        hi = min(item["cover_end"], last)
        if lo > hi:
            return Decimal("0")
        days = (hi - lo).days + 1
        return item["amount"] * days / item["period"]
    ym = (year, month)
    if item["cover_start_month"] <= ym <= item["cover_end_month"]:
        return item["amount"] / item["period_months"]
    return Decimal("0")


def _provisional_items(journal_rows, model, excluded, overrides):
    """Позиции provisional с эффективным периодом (spec:provisional-periods, D-065 (provisional входит в L_fact)).

    Указанный период побеждает; без периода - дефолт по компоненту
    (Еда 21d, прочие 30d; RARE - 1 месяц).
    """
    items = []
    for row in journal_rows:
        raw_type = (row.get("type") or "").strip().upper()
        if raw_type not in ("STOCK", "RARE"):
            continue
        if is_rare_service(row, model):
            continue  # spec:rare-service-rule: услуга учитывается отдельно, в месяце оплаты.
        if not is_provisional(row) or (row.get("id") or "") in excluded:
            continue
        parsed = parse_period(row.get("period", ""))
        component = resolve_component(apply_reclass(row, overrides), model)
        if component is None:
            continue
        amount = Decimal((row.get("amount") or "0").strip())
        date_raw = (row.get("date") or "").strip()
        start_raw = (row.get("start") or "").strip()

        # Ветка - по типу записи (spec:l-fact-month), не по единице периода.
        if raw_type == "STOCK":
            if parsed is not None and parsed[0] == "d":
                n = parsed[1]
            else:
                n = PROVISIONAL_DEFAULT_DAYS[component]
            cover_start = (
                date.fromisoformat(start_raw)
                if start_raw
                else date.fromisoformat(date_raw)
            )
            items.append(
                {
                    "component": component,
                    "kind": "STOCK",
                    "amount": amount,
                    "period": n,
                    "cover_start": cover_start,
                    "cover_end": cover_start + timedelta(days=n - 1),
                }
            )
        else:  # RARE
            if parsed is not None and parsed[0] == "m":
                n = parsed[1]
            else:
                n = 1  # RARE без периода - 1 месяц (spec:provisional-periods, D-065 (RARE без периода))
            if start_raw:  # формат YYYY-MM
                sy, sm = (int(x) for x in start_raw.split("-"))
            else:  # месяц даты покупки, целиком
                d0 = date.fromisoformat(date_raw)
                sy, sm = d0.year, d0.month
            items.append(
                {
                    "component": component,
                    "kind": "RARE",
                    "amount": amount,
                    "period_months": n,
                    "cover_start_month": (sy, sm),
                    "cover_end_month": add_months(sy, sm, n - 1),
                }
            )
    return items


def month_fact(journal_rows, model, year, month):
    """Факт месяца (year, month) -> (facts, marks).

    facts: {компонент: Decimal}; marks: компоненты с provisional-вкладом
    (spec:provisional-periods, low-confidence). Цепочки корректировок учтены (spec:error-corrections, D-021 (цепочке корректировок)):
    отмененные и отменяющие строки не участвуют.
    """
    facts = {c: Decimal("0") for c in COMPONENTS}
    marked = set()

    excluded = correction_excluded_ids(
        journal_rows
    )  # spec:error-corrections, D-021 (цепочке корректировок)
    overrides = reclass_overrides(journal_rows)

    # 1. REG месяца: нетто по знаку, RECLASS (spec:error-corrections)
    for row in journal_rows:
        if (row.get("id") or "") in excluded:
            continue
        if (row.get("type") or "").strip().upper() != "REG":
            continue
        when = date.fromisoformat((row.get("date") or "").strip())
        if (when.year, when.month) != (year, month):
            continue
        component = resolve_component(apply_reclass(row, overrides), model)
        if component is None:
            continue
        amount = Decimal((row.get("amount") or "0").strip())
        if (row.get("sign") or "").strip() == "+":
            facts[component] -= amount
        else:
            facts[component] += amount

    # 2. Prepaid: подтвержденные + provisional, доля месяца (spec:prepaid-inventory)
    first = date(year, month, 1)
    last = date(year, month, days_in_month(first))
    for item in active_prepaid(journal_rows, model, first, last):
        facts[item["component"]] += _month_share(item, year, month)
    for item in _provisional_items(journal_rows, model, excluded, overrides):
        share = _month_share(item, year, month)
        if share == 0:
            continue
        facts[item["component"]] += share
        marked.add(item["component"])

    # 3. RARE-service: потреблена в день оплаты, целиком в месяце
    # покупки (spec:rare-service-rule, D-066 (RARE-service в L_fact))
    for row in journal_rows:
        if (row.get("id") or "") in excluded:
            continue
        if not is_rare_service(row, model):
            continue
        when = date.fromisoformat((row.get("date") or "").strip())
        if (when.year, when.month) != (year, month):
            continue
        component = resolve_component(apply_reclass(row, overrides), model)
        if component is None:
            continue
        facts[component] += Decimal((row.get("amount") or "0").strip())

    return facts, [c for c in COMPONENTS if c in marked]


def last_day_confirmed(journal_rows, year, month):
    """D-063 (закрытие периода): последний день месяца подтвержден - иначе месяц не
    закрывается. Две дороги: запись с непустым остатком ровно на
    последний день, или CONF, чей диапазон NO_TRANSACTIONS_FROM=..
    TO=.. накрывает его (писарь строки - confirm.py)."""
    last = date(year, month, days_in_month(date(year, month, 1)))
    for row in journal_rows:
        when = date.fromisoformat((row.get("date") or "").strip())
        if when == last and (row.get("balance") or "").strip():
            return True
    for row in journal_rows:
        if (row.get("type") or "").strip().upper() != "INFO":
            continue
        if (row.get("category") or "").strip() != "balance_confirmation":
            continue
        found = re.search(
            r"NO_TRANSACTIONS_FROM=(\d{4}-\d{2}-\d{2}) TO=(\d{4}-\d{2}-\d{2})",
            row.get("comment") or "",
        )
        if not found:
            continue
        start = date.fromisoformat(found.group(1))
        end = date.fromisoformat(found.group(2))
        if start <= last <= end:
            return True
    return False


def _row_touches_month(row, model, year, month):
    """Якорь операции для стража полноты месяца.

    STOCK/RARE относятся ко всем месяцам покрытия (spec:prepaid-coverage), известная
    RARE-service - только к месяцу оплаты (spec:rare-service-rule). Без валидного
    периода отношение к будущему неизвестно: безопасная граница -
    месяц даты покупки.
    """
    raw_type = (row.get("type") or "").strip().upper()
    when = date.fromisoformat((row.get("date") or "").strip())
    if is_rare_service(row, model):
        return (when.year, when.month) == (year, month)
    if raw_type not in ("STOCK", "RARE"):
        return (when.year, when.month) == (year, month)
    parsed = parse_period(row.get("period", ""))
    start_raw = (row.get("start") or "").strip()
    if raw_type == "STOCK":
        if parsed is None or parsed[0] != "d":
            return (when.year, when.month) == (year, month)
        cover_start = date.fromisoformat(start_raw) if start_raw else when
        cover_end = cover_start + timedelta(days=parsed[1] - 1)
        first = date(year, month, 1)
        last = date(year, month, days_in_month(first))
        return cover_start <= last and cover_end >= first
    if parsed is None or parsed[0] != "m":
        return (when.year, when.month) == (year, month)
    if start_raw:
        cover_start_year, cover_start_month = (int(x) for x in start_raw.split("-"))
    else:
        cover_start_year, cover_start_month = when.year, when.month
    cover_end = add_months(cover_start_year, cover_start_month, parsed[1] - 1)
    return (cover_start_year, cover_start_month) <= (year, month) <= cover_end


def month_close_guard(journal_rows, open_layer_d, model, year, month, data_as_of):
    """Страж полноты месяца (spec:lnorm-full-month, D-063 (закрытие периода), D-068 (открытая HIGH блокирует полноту)) -> (ok, reasons).

    reasons - готовые строки отказа; пусто, когда ok. Ничего не читает
    с диска: журнал и открытые проблемы приходят из одного разбора
    файла, который делает вызывающая команда. Отказ до любой записи.
    """
    ym = f"{year:04d}-{month:02d}"
    reasons = []

    month_end = date(year, month, days_in_month(date(year, month, 1)))
    if month_end >= data_as_of:
        reasons.append(messages.GUARD_MONTH_NOT_ENDED.format(ym=ym, as_of=data_as_of))

    if not last_day_confirmed(journal_rows, year, month):
        reasons.append(
            messages.GUARD_LAST_DAY_UNCONFIRMED.format(ym=ym, last_day=month_end)
        )

    rows_by_id = {}
    for row in journal_rows:
        rows_by_id[(row.get("id") or "").strip()] = row
    unresolved = []
    for rid in unresolved_rows(journal_rows, model):
        row = rows_by_id.get(rid)
        if row is None:
            continue
        when = date.fromisoformat((row.get("date") or "").strip())
        if _row_touches_month(row, model, year, month):
            unresolved.append(f"{rid} ({when.isoformat()})")
    if unresolved:
        reasons.append(
            messages.GUARD_UNRESOLVED_CATEGORIES.format(
                ym=ym, rows="; ".join(unresolved)
            )
        )

    for item in open_layer_d:
        if (item.get("severity") or "").strip().upper() != "HIGH":
            continue
        reasons.append(
            messages.GUARD_OPEN_HIGH.format(
                ym=ym,
                rid=item.get("id") or "?",
                event=item.get("event") or "",
            )
        )

    return (not reasons), reasons


NormCalibration = namedtuple(
    "NormCalibration", ["l_norm", "status", "outliers", "warnings"]
)
NormDeviation = namedtuple("NormDeviation", ["month", "component", "fact", "norm"])


def _deviations(months, facts, baseline, threshold):
    """Отклонения факта месяца от нормы больше порога - по корзинам.
    Нулевая норма и ненулевой факт - отклонение без процента: запись
    попадает в список, деления на ноль нет. Порог строгий: больше, не равно.
    Возвращает NormDeviation на каждую отклонившуюся корзину: вызывающий
    слой объясняет расхождение словами
    (D-061 (объяснение пользователю словами)) и не считает сравнение заново.
    """
    found = []
    for ym, fact in zip(months, facts):
        for component in COMPONENTS:
            norm = baseline[component]
            value = fact[component]
            if norm == 0:
                if value != 0:
                    found.append(NormDeviation(ym, component, value, norm))
            elif abs(value - norm) / norm > threshold:
                found.append(NormDeviation(ym, component, value, norm))
    return found


def calibrated_norm(journal_rows, model):
    """Калибровка нормы по spec:lnorm-update (чистая функция).
    FullMonthsCount >= 3: L_norm[c] = mean(L_fact последних 3 полных
    месяцев), статус calibrated; месяцы с отклонением факта от этой
    нормы больше 25% помечаются outliers и входят в среднее.
    FullMonthsCount < 3: норма остается текущей калибровкой MODEL,
    статус low-confidence; полноценная outlier-детекция отключена,
    но последний закрытый месяц с отклонением больше 40% дает warning.
    Автоматически месяц не исключается. Возвращает NormCalibration;
    MODEL не пишет - запись делает команда закрытия месяца.
    """
    months, _garbage = full_months_list(model)
    current = l_norm_from_model(model)
    if len(months) < 3:
        warnings = []
        if months:
            ym = months[-1]
            year, month = (int(part) for part in ym.split("-"))
            fact, _marks = month_fact(journal_rows, model, year, month)
            warnings = _deviations([ym], [fact], current, Decimal("0.40"))
        return NormCalibration(current, "low-confidence", [], warnings)

    window = months[-3:]
    facts = []
    for ym in window:
        year, month = (int(part) for part in ym.split("-"))
        fact, _marks = month_fact(journal_rows, model, year, month)
        facts.append(fact)
    mean = {
        component: sum((fact[component] for fact in facts), Decimal("0"))
        / Decimal(len(window))
        for component in COMPONENTS
    }
    outliers = _deviations(window, facts, mean, Decimal("0.25"))
    return NormCalibration(mean, "calibrated", outliers, [])


MonthClosure = namedtuple(
    "MonthClosure", ["ym", "fact", "delta", "status", "deviations", "marks"]
)
ClosePlan = namedtuple("ClosePlan", ["closures", "stop", "months", "calibration"])


def _missing_month(months):
    """Пропуск в ряду закрытых месяцев: каждый следующий обязан быть
    ровно на месяц позже. Пустой и одиночный ряд непрерывны.
    Возвращает 'YYYY-MM' пропущенного месяца или None.
    """
    for prev, nxt in zip(months, months[1:]):
        py, pm = (int(part) for part in prev.split("-"))
        ey, em = add_months(py, pm, 1)
        expected = f"{ey:04d}-{em:02d}"
        if nxt != expected:
            return expected
    return None


def close_plan(journal_rows, open_layer_d, model, data_as_of):
    """План закрытия месяцев (spec:monthly-rollover) - чистая функция, ничего не пишет.

    Очередь идет от месяца, следующего за последним закрытым; при пустом
    списке - от первого месяца журнала. Первый неполный месяц
    останавливает очередь, поздние полные ждут своей очереди.
    Закрытые месяца не перепроверяются и повторно не закрываются.
    Дельта = норма, действовавшая до закрытия, минус факт месяца;
    после каждого месяца норма пересчитывается заново, поэтому статус
    может перейти в calibrated посреди очереди.
    В журнал не пишет ничего: открытие нового месяца выводится из
    цепочки остатков. Возвращает ClosePlan; запись MODEL и решений
    делает команда закрытия.
    """
    months, garbage = full_months_list(model)
    calibration = calibrated_norm(journal_rows, model)
    if garbage:
        reason = messages.GUARD_COMPLETED_MONTHS_GARBAGE.format(
            items=", ".join(garbage)
        )
        return ClosePlan([], [reason], months, calibration)
    gap = _missing_month(months)
    if gap is not None:
        return ClosePlan(
            [], [messages.GUARD_MONTHS_GAP.format(ym=gap)], months, calibration
        )

    if months:
        y, m = (int(part) for part in months[-1].split("-"))
        y, m = add_months(y, m, 1)
    else:
        starts = []
        for row in journal_rows:
            try:
                starts.append(date.fromisoformat((row.get("date") or "").strip()))
            except ValueError:
                continue
        if not starts:
            return ClosePlan([], [], months, calibration)
        first = min(starts)
        y, m = first.year, first.month

    closed = list(months)
    closures = []
    stop = []
    norm = l_norm_from_model(model)
    working = dict(model)
    while True:
        month_end = date(y, m, days_in_month(date(y, m, 1)))
        if month_end >= data_as_of:
            break
        ok, reasons = month_close_guard(
            journal_rows, open_layer_d, model, y, m, data_as_of
        )
        if not ok:
            stop = reasons
            break
        ym = f"{y:04d}-{m:02d}"
        fact, marks = month_fact(journal_rows, model, y, m)
        delta = {c: norm[c] - fact[c] for c in COMPONENTS}
        closed.append(ym)
        working["lnorm_completed_full_months"] = ",".join(closed)
        calibration = calibrated_norm(journal_rows, working)
        deviations = calibration.outliers + calibration.warnings
        closures.append(
            MonthClosure(ym, fact, delta, calibration.status, deviations, marks)
        )
        norm = calibration.l_norm
        y, m = add_months(y, m, 1)
    return ClosePlan(closures, stop, closed, calibration)
