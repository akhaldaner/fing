"""Чистая модель месячного бюджета конверта жизни."""

from datetime import date, timedelta
from decimal import Decimal

import consumption
import forecast
import schema


def month_key(day):
    """Ключ календарного месяца в формате YYYY-MM."""
    return f"{day.year:04d}-{day.month:02d}"


def monthly_opening_budget(l_norm, buffer):
    """Начальный бюджет из нормы по компонентам и одного буфера.

    Сумма возвращается без промежуточного округления и далее фиксируется
    вызывающим слоем на весь календарный месяц.
    """
    total = sum(
        (Decimal(str(value)) for value in l_norm.values()),
        Decimal("0"),
    )
    return total * (Decimal("1") + Decimal(str(buffer)))


def budget_state(opening_budget, life_spent, cash, obligations, pillow_target, extra_reserve=0):
    """Остаток конверта, перерасход, свободный остаток и его дефицит.

    opening_budget - зафиксированный бюджет месяца; life_spent - полная
    фактическая сумма эффективных расходов жизни месяца, без амортизации.
    Отрицательный life_spent не может поднять остаток выше начального
    бюджета. Результат бюджета envelope_free может быть отрицательным:
    это честный дефицит, а не отдельный доступный минус.
    """
    opening = Decimal(str(opening_budget))
    spent = Decimal(str(life_spent))
    remaining = max(Decimal("0"), min(opening, opening - spent))
    envelope_free = (
        Decimal(str(cash))
        - Decimal(str(obligations))
        - Decimal(str(extra_reserve))
        - remaining
        - Decimal(str(pillow_target))
    )
    return {
        "opening_budget": opening,
        "life_spent": spent,
        "remaining": remaining,
        "overrun": max(Decimal("0"), spent - opening),
        "envelope_free": envelope_free,
        "available": max(Decimal("0"), envelope_free),
        "shortfall": max(Decimal("0"), -envelope_free),
    }


def life_spent(journal, month, model, as_of, calendar_rows=None):
    """Скалярный расход конверта жизни за month до as_of (spec:monthly-budget-fields).

    REG, STOCK и RARE входят нетто по знаку, STOCK и RARE по полной сумме без
    амортизации; RARE-service не входит. Из ONEOFF входят только расходные строки
    со знаком "-", не оплачивающие исполненный план ONEOFF календаря (он учтен в
    контуре обязательств). Приход ONEOFF "+" не уменьшает расход конверта.
    """
    year, mon = (int(part) for part in month.split("-"))
    month_start = date(year, mon, 1)
    as_of = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of))
    upto = [
        row
        for row in journal
        if date.fromisoformat((row.get("date") or "").strip()) <= as_of
    ]
    excluded = consumption.correction_excluded_ids(upto)
    by_id = {(r.get("id") or "").strip(): r for r in upto if (r.get("id") or "").strip()}
    paid_oneoff_refs = set()
    for cal_row in calendar_rows or []:
        if (
            (cal_row.get("type") or "").strip() == "ONEOFF"
            and (cal_row.get("lifecycle") or "").strip() == "CONSUMED"
        ):
            ref = (cal_row.get("journal_ref") or "").strip()
            if ref:
                paid_oneoff_refs.add(ref)
    total = Decimal("0")
    for row in upto:
        rid = (row.get("id") or "").strip()
        if rid in excluded:
            continue
        kind = (row.get("type") or "").strip().upper()
        if kind in {"REG", "STOCK", "RARE"}:
            if consumption.is_rare_service(row, model):
                continue
        elif kind == "ONEOFF":
            if (row.get("sign") or "").strip() != "-":
                continue
            root_id = consumption.chain_root_id(row, by_id) if rid else ""
            if rid in paid_oneoff_refs or (root_id and root_id in paid_oneoff_refs):
                continue
        else:
            continue
        day = date.fromisoformat((row.get("date") or "").strip())
        if day < month_start or day > as_of:
            continue
        raw = (row.get("amount") or "").strip()
        if not raw:
            continue
        amount = Decimal(raw)
        if (row.get("sign") or "").strip() == "+":
            total -= amount
        else:
            total += amount
    return total


def obligation_plan_fact(journal, calendar_rows, month, as_of):
    """План и факт оплат по парным CONSUMED-строкам месяца с непустым journal_ref."""
    as_of = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of))
    types3 = {"ESSENT", "DEBT", "ONEOFF"}
    pairs = [
        r for r in (calendar_rows or [])
        if (r.get("type") or "").strip() in types3
        and (r.get("lifecycle") or "").strip() == "CONSUMED"
        and str(r.get("date") or "")[:7] == month
        and (r.get("journal_ref") or "").strip()
    ]
    linked_ids = {(r.get("journal_ref") or "").strip() for r in pairs}
    upto = [
        row
        for row in journal
        if date.fromisoformat((row.get("date") or "").strip()) <= as_of
    ]
    excluded = consumption.correction_excluded_ids(upto)
    by_id = {(r.get("id") or "").strip(): r for r in upto if (r.get("id") or "").strip()}

    paid_by_link = {}
    for row in upto:
        rid = (row.get("id") or "").strip()
        if rid in excluded:
            continue
        if (row.get("type") or "").strip().upper() not in types3:
            continue
        raw = (row.get("amount") or "").strip()
        if not raw:
            continue
        link = ""
        if rid in linked_ids:
            link = rid
        else:
            root_id = consumption.chain_root_id(row, by_id)
            if root_id in linked_ids:
                link = root_id
        if not link:
            continue
        amount = Decimal(raw)
        if (row.get("sign") or "").strip() == "+":
            amount = -amount
        paid_by_link.setdefault(link, []).append(amount)

    plan_done = Decimal("0")
    obl_paid = Decimal("0")
    for link in linked_ids:
        found = paid_by_link.get(link)
        if not found:
            continue
        group_plan = sum(
            (abs(Decimal(r["amount"].strip())) for r in pairs
             if (r.get("journal_ref") or "").strip() == link),
            Decimal("0"),
        )
        plan_done += group_plan
        obl_paid += sum(found, Decimal("0"))
    return {"plan_done": plan_done, "obl_paid": obl_paid}


def unverified_consumed_reserve(journal, calendar_rows, as_of):
    """Возвращает план CONSUMED-позиций без найденной оплаты: всего и по месяцам."""
    as_of = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of))
    types3 = {"ESSENT", "DEBT", "ONEOFF"}
    rows = [
        r for r in (calendar_rows or [])
        if (r.get("type") or "").strip() in types3
        and (r.get("lifecycle") or "").strip() == "CONSUMED"
    ]
    groups = {}
    direct = []
    for row in rows:
        link = (row.get("journal_ref") or "").strip()
        if link:
            groups.setdefault(link, []).append(row)
        else:
            direct.append(row)
    upto = [
        row for row in journal
        if date.fromisoformat((row.get("date") or "").strip()) <= as_of
    ]
    excluded = consumption.correction_excluded_ids(upto)
    by_id = {(r.get("id") or "").strip(): r for r in upto if (r.get("id") or "").strip()}
    found = set()
    for row in upto:
        rid = (row.get("id") or "").strip()
        if rid in excluded or (row.get("type") or "").strip().upper() not in types3:
            continue
        if not (row.get("amount") or "").strip():
            continue
        if rid in groups:
            found.add(rid)
        else:
            root_id = consumption.chain_root_id(row, by_id)
            if root_id in groups:
                found.add(root_id)
    missing = list(direct)
    for link, group in groups.items():
        if link not in found:
            missing.extend(group)
    by_month = {}
    total = Decimal("0")
    for row in missing:
        amount = abs(Decimal(str(row["amount"]).strip()))
        key = str(row.get("date") or "")[:7]
        by_month[key] = by_month.get(key, Decimal("0")) + amount
        total += amount
    return {"total": total, "by_month": by_month}


def overrun_breakdown(cash, obligations_left, life_remaining, pillow_target, life_overrun, obl_overrun):
    """Водопад источника перерасхода: сначала обязательства, потом жизнь, из дополнительных или подушки."""
    free = (
        Decimal(str(cash))
        - Decimal(str(obligations_left))
        - Decimal(str(life_remaining))
        - Decimal(str(pillow_target))
    )
    o_life = Decimal(str(life_overrun))
    o_obl = Decimal(str(obl_overrun))
    extra_before = max(Decimal("0"), free + o_life + o_obl)
    obl_extra = min(o_obl, extra_before)
    obl_pillow = o_obl - obl_extra
    extra_before -= obl_extra
    life_extra = min(o_life, extra_before)
    life_pillow = o_life - life_extra
    return {
        "envelope_free": free,
        "life_from_extra": life_extra,
        "life_from_pillow": life_pillow,
        "obl_from_extra": obl_extra,
        "obl_from_pillow": obl_pillow,
    }


def budget_record(row_id, month, opening_budget, buffer, record_date=None):
    """Неденежная запись фиксированного бюджета календарного месяца.

    Start хранит ключ YYYY-MM, Amount - фиксированный бюджет. Sign и
    Balance пустые, поэтому запись не влияет на банковскую цепочку.
    """
    return {
        "id": row_id,
        "date": str(record_date or f"{month}-01"),
        "sign": "",
        "type": "BUDGET",
        "category": "LIFE",
        "eff_category": "",
        "amount": str(Decimal(str(opening_budget))),
        "period": "",
        "start": month,
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": f"[monthly-budget] buffer={Decimal(str(buffer))}",
    }


def find_budget(journal, month):
    """Единственная запись бюджета month или None; дубль запрещен."""
    found = [
        row
        for row in journal
        if (row.get("type") or "").strip().upper() == "BUDGET"
        and (row.get("start") or "").strip() == month
    ]
    if len(found) > 1:
        raise ValueError(f"Несколько бюджетов за {month}")
    return found[0] if found else None


def ensure_budget_rows(journal, month, l_norm, buffer, row_id):
    """Добавить бюджет month, не пересчитывая уже существующий.

    Возвращает (строки, признак создания). При повторном вызове для
    существующего месяца норма и buffer не применяются заново.
    """
    existing = find_budget(journal, month)
    if existing is not None:
        return list(journal), False
    opening = monthly_opening_budget(l_norm, buffer)
    row = budget_record(row_id, month, opening, buffer)
    return [*journal, row], True


def _row_from_line(line):
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return dict(zip(schema.JOURNAL_COLUMNS, cells))


def budget_line(row):
    values = [str(row.get(column, "")) for column in schema.JOURNAL_COLUMNS]
    return "| " + " | ".join(values) + " |"


def ensure_budget_lines(lines, month, l_norm, buffer, row_id, record_date=None):
    """Добавить markdown-строку бюджета в секцию JOURNAL исходника.

    Если бюджет за month уже существует, строки возвращаются без изменений.
    Новая строка вставляется до секции ## 2, то есть внутрь JOURNAL.
    """
    journal_dicts = [
        _row_from_line(line)
        for line in lines
        if line.lstrip().startswith("| A-")
    ]
    existing = find_budget(journal_dicts, month)
    if existing is not None:
        return list(lines), False
    opening = monthly_opening_budget(l_norm, buffer)
    new_line = budget_line(
        budget_record(row_id, month, opening, buffer, record_date)
    )
    section_end = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("## 2.")
    )
    updated = list(lines)
    updated.insert(section_end, new_line)
    return updated, True


def _days(start_day, end_day):
    days = []
    day = start_day
    while day <= end_day:
        days.append(day)
        day += timedelta(days=1)
    return days


def liquidity_plan(
    cash, by_date, start_day, end_day, life_need_fn, pillow_target
):
    """Минимум кассы по каноническому day_min единой ленты на окне [start_day, end_day].

    Жизнь в окне считается потребностью life_need_fn без расписания остатка L.
    Временное резервирование будущих трат life_need_fn уже учитывается в
    worksheet. Поэтому это значение нельзя вычитать еще раз из minimum.
    """
    cash = Decimal(str(cash))
    pillow_target = Decimal(str(pillow_target))
    worksheet = forecast.build_worksheet(
        start_day,
        end_day,
        by_date or {},
        cash,
        living_need_fn=life_need_fn,
    )
    candidates = [(cash, start_day)] + [
        (Decimal(str(row["day_min"])), date.fromisoformat(row["date"]))
        for row in worksheet
    ]
    minimum, minimum_date = min(candidates, key=lambda item: item[0])
    return {
        "minimum": minimum,
        "minimum_date": minimum_date,
        "headroom": minimum - pillow_target,
    }


def obligations_for_month(by_date, month_end):
    """Непогашенные обязательства до конца месяца, включая просроченные."""
    total = Decimal("0")
    for day_str, rows in (by_date or {}).items():
        for row in rows:
            if row.get("type", "").strip() not in {"ESSENT", "DEBT", "ONEOFF"}:
                continue
            day = date.fromisoformat(day_str)
            if day <= month_end:
                total += abs(Decimal(str(row["amount"]).strip()))
    return total


def combined_free(envelope_free, liquidity_free):
    """Свободная сумма по более строгому из двух потолков."""
    envelope = Decimal(str(envelope_free))
    liquidity = Decimal(str(liquidity_free))
    raw = min(envelope, liquidity)
    return {
        "available": max(Decimal("0"), raw),
        "shortfall": max(Decimal("0"), -raw),
        "source": "envelope" if envelope <= liquidity else "liquidity",
    }
