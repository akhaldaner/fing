"""Нормативное потребление и живая потребность дня.

§6.1.1 - маппинг категорий по алиасам;
§6.4 / D-065 (provisional входит в L_fact) - provisional-периоды не таят в официальном прогнозе;
§10.4 - prepaid_drawdown (STOCK: amount/period_days, RARE: amount/period_months/days_in_month);
§6.8 - дневные нормы (safe = base × (1 + buffer));
§10.5 - living_need[c,t] = max(0, daily_norm_safe − prepaid_drawdown).
Деньги - только Decimal, округление только на выводе (§6.9).
"""

import calendar
from datetime import date, timedelta
from decimal import Decimal

# Машинные имена компонентов - как в спеке (§10.5).
# LABELS - часть контракта данных: EffCategory в JOURNAL хранится на русском,
# поэтому эти четыре слова - не 'текст интерфейса', а формат данных (как имена колонок CSV).
COMPONENTS = {
    "COMP_FOOD": {"label": "Еда", "l_norm": "l_norm_food", "aliases": "food_aliases"},
    "COMP_HOUSEHOLD": {
        "label": "Хозяйство",
        "l_norm": "l_norm_household",
        "aliases": "household_aliases",
    },
    "COMP_HEALTH": {
        "label": "Здоровье",
        "l_norm": "l_norm_health",
        "aliases": "health_aliases",
    },
    "COMP_CARE": {"label": "Уход", "l_norm": "l_norm_care", "aliases": "care_aliases"},
}
# Производные представления единого реестра: внешние потребители
# (closing, entry, correct, rollover, тесты) ходят через них как раньше.
LABELS = {c: spec["label"] for c, spec in COMPONENTS.items()}
L_NORM_KEYS = {c: spec["l_norm"] for c, spec in COMPONENTS.items()}
ALIAS_KEYS = {c: spec["aliases"] for c, spec in COMPONENTS.items()}

PROVISIONAL_TAG = "[provisional-period]"


def parse_period(raw):
    """'21d'/'21д' -> ('d', 21); '12m'/'12м' -> ('m', 12); мусор -> None.

    Вход толерантен к раскладке, выход каноничен (§9): единица всегда
    латиница, кириллица живет только на границе ввода.
    """
    raw = (raw or "").strip().lower()
    units = {"d": "d", "m": "m", "д": "d", "м": "m"}
    if len(raw) >= 2 and raw[-1] in units and raw[:-1].isdigit():
        return units[raw[-1]], int(raw[:-1])
    return None


def days_in_month(day):
    """Число дней в календарном месяце даты day."""
    return calendar.monthrange(day.year, day.month)[1]


def add_months(year, month, n):
    """(год, месяц) плюс n месяцев -> (год, месяц)."""
    total = year * 12 + (month - 1) + n
    return total // 12, total % 12 + 1


def resolve_component(row, model):
    """§6.1.1: EffCategory-компонент побеждает; иначе первый алиас-подстрока.

    Неопределенная категория -> None: спека запрещает распределять молча.
    """
    eff = (row.get("eff_category") or "").strip().lower()
    for c in COMPONENTS:
        if eff == LABELS[c].lower():
            return c
    category = (row.get("category") or "").strip().lower()
    for c in COMPONENTS:  # алиасы проверяем в порядке MODEL
        for alias in model.get(ALIAS_KEYS[c], []):
            if alias.strip().lower() in category:
                return c
    return None


def reclass_overrides(journal_rows):
    """§9.7: {id исходной строки: EffCategory последнего RECLASS}.

    RECLASS не трогает деньги - он переназначает категорию, которую модель
    использует для L_fact. Порядок журнала = порядок внесения: на одну
    исходную строку побеждает последний RECLASS.
    """
    overrides = {}
    for row in journal_rows:
        if (row.get("type") or "").strip().upper() != "RECLASS":
            continue
        ref = (row.get("ref") or "").strip()
        eff = (row.get("eff_category") or "").strip()
        if ref and eff:
            overrides[ref] = eff
    return overrides


def apply_reclass(row, overrides):
    """Строка с eff_category последнего RECLASS (§9.7) - для L_fact."""
    rid = (row.get("id") or "").strip()
    if rid in overrides:
        row = dict(row)
        row["eff_category"] = overrides[rid]
    return row


def unresolved_rows(journal_rows, model):
    """§6.1.1: ID строк REG/STOCK/RARE, чей компонент не определен.

    Молча распределять запрещено: неопознанное возвращается списком,
    вызывающий слой обязан показать его пользователю. RECLASS учитывается
    (§9.7): EffCategory последнего RECLASS спасает строку. Цепочки
    корректировок исключены (D-021 (цепочке корректировок)): отмененные
    строки не входят в L_fact и полноту месяца не блокируют.
    """
    overrides = reclass_overrides(journal_rows)
    excluded = correction_excluded_ids(journal_rows)
    found = []
    for row in journal_rows:
        rid = (row.get("id") or "").strip()
        if rid in excluded:
            continue
        if (row.get("type") or "").strip().upper() not in ("REG", "STOCK", "RARE"):
            continue
        if resolve_component(apply_reclass(row, overrides), model) is None and rid:
            found.append(rid)
    return found


def is_provisional(row):
    return PROVISIONAL_TAG in (row.get("comment") or "").lower()


def is_rare_service(row, model):
    """§10.4.1: RARE-service опознается только алиасами категорий
    из MODEL; комментарий не основание."""
    if (row.get("type") or "").strip().upper() != "RARE":
        return False
    category = (row.get("category") or "").strip().lower()
    for service in model.get("rare_service_categories", []):
        if service.strip().lower() in category:
            return True
    return False


def correction_excluded_ids(journal_rows):
    """ID, выведенные из расчета цепочками корректировок (D-021 (цепочке корректировок)).

    Отмена - строка со знаком "+": она исключается сама и выводит
    своего адресата (Ref), если он существует. Эффективная запись -
    последняя в цепочке; новая запись ссылается на исходную через Ref (correct.corrected_line, correct.stock_period_fix_pair).
    RECLASS знака не меняет - он переназначает категорию (§9.7).
    """
    ids = set()
    for row in journal_rows:
        rid = (row.get("id") or "").strip()
        if rid:
            ids.add(rid)
    excluded = set()
    for row in journal_rows:
        if (row.get("type") or "").strip().upper() == "RECLASS":
            continue
        if (row.get("sign") or "").strip() != "+":
            continue
        rid = (row.get("id") or "").strip()
        if rid:
            excluded.add(rid)
        ref = (row.get("ref") or "").strip()
        if ref in ids:
            excluded.add(ref)
    return excluded


def active_prepaid(journal_rows, model, start_day, h_forecast):
    """Собрать prepaid-позиции, чье покрытие задевает окно прогноза.

    Фильтры: период задан, не отменено цепочкой (D-021 (цепочке корректировок)),
    не provisional (§6.4), не RARE-service (§10.4.1),
    категория опознана (§6.1.1), покрытие пересекается с окном прогноза.
    """
    items = []
    overrides = reclass_overrides(journal_rows)  # §9.7: последний RECLASS
    excluded = correction_excluded_ids(journal_rows)  # D-021 (цепочке корректировок)
    for row in journal_rows:
        if (row.get("id") or "").strip() in excluded:
            continue  # отменено цепочкой корректировок
        if (row.get("type") or "").strip().upper() not in ("STOCK", "RARE"):
            continue
        parsed = parse_period(row.get("period", ""))
        if parsed is None:
            continue
        if is_provisional(row) or is_rare_service(row, model):
            continue
        component = resolve_component(apply_reclass(row, overrides), model)
        if component is None:
            continue  # здесь по спеке вопрос пользователю; пока пропуск; вызывающий обязан проверить unresolved_rows (§6.1.1)
        amount = Decimal((row.get("amount") or "0").strip())
        unit, n = parsed
        date_raw = (row.get("date") or "").strip()
        start_raw = (row.get("start") or "").strip()

        if unit == "d":  # STOCK: покрытие в днях (§6.3)
            cover_start = (
                date.fromisoformat(start_raw)
                if start_raw
                else date.fromisoformat(date_raw)
            )
            item = {
                "component": component,
                "kind": "STOCK",
                "amount": amount,
                "period": n,
                "cover_start": cover_start,
                "cover_end": cover_start + timedelta(days=n - 1),
            }
            if item["cover_end"] < start_day or cover_start > h_forecast:
                continue
        else:  # RARE: покрытие в целых месяцах (§6.3)
            if start_raw:  # формат YYYY-MM
                sy, sm = (int(x) for x in start_raw.split("-"))
            else:  # иначе - месяц даты покупки, целиком
                d0 = date.fromisoformat(date_raw)
                sy, sm = d0.year, d0.month
            item = {
                "component": component,
                "kind": "RARE",
                "amount": amount,
                "period_months": n,
                "cover_start_month": (sy, sm),
                "cover_end_month": add_months(sy, sm, n - 1),
            }
            if item["cover_end_month"] < (start_day.year, start_day.month) or item[
                "cover_start_month"
            ] > (h_forecast.year, h_forecast.month):
                continue
        items.append(item)
    return items


def prepaid_drawdown(items, day):
    """§10.4: дневное таяние prepaid по каждому компоненту за день day."""
    per = {c: Decimal("0") for c in COMPONENTS}
    for it in items:
        if it["kind"] == "STOCK":
            if it["cover_start"] <= day <= it["cover_end"]:
                per[it["component"]] += it["amount"] / it["period"]
        else:
            ym = (day.year, day.month)
            if it["cover_start_month"] <= ym <= it["cover_end_month"]:
                per[it["component"]] += (
                    it["amount"] / it["period_months"] / days_in_month(day)
                )
    return per


def full_months_list(model):
    """Список полных месяцев калибровки из MODEL: (месяцы, мусор).

    Формат элемента - 'YYYY-MM' (месяц 01-12). Дубли схлопываются,
    порядок - хронологический: 'среднее последних трех' (§6.7) без
    порядка посчитает не то. Мусор (не тот формат) месяцем не считается,
    но и не пропадает молча - возвращается для показа пользователю.
    """
    raw = str(model.get("lnorm_completed_full_months", ""))
    months = []
    garbage = []
    for chunk in raw.split(","):
        item = chunk.strip()
        if not item:
            continue
        ok = (
            len(item) == 7
            and item[4] == "-"
            and item[:4].isdigit()
            and item[5:].isdigit()
            and 1 <= int(item[5:]) <= 12
        )
        if not ok:
            garbage.append(item)
            continue
        if item not in months:
            months.append(item)
    months.sort()
    return months, garbage


def full_months_count(model):
    """Число полных месяцев калибровки (§6.7). Правило разбора -
    одно, в full_months_list; здесь только счет по чистому списку."""
    months, _garbage = full_months_list(model)
    return len(months)


def confidence_buffer(full_months, has_open_high):
    """§6.8, D-067 (буфер доверия при открытых HIGH): ступени <3 (5%)
    и 3-5 (2%) безусловны; стаж >=6 без открытых HIGH - 0%, с открытой
    HIGH - 2% (консервативное заполнение неопределенной ячейки).
    has_open_high - bool; источник - открытый слой D, разобранный на краю.
    """
    if full_months < 3:
        return Decimal("0.05")
    if full_months < 6:
        return Decimal("0.02")
    return Decimal("0.02") if has_open_high else Decimal("0")


def l_norm_from_model(model):
    """Норма месяца по компонентам. Пока полных месяцев < 3 (§6.7),
    используем текущую калибровку MODEL напрямую."""
    return {c: Decimal(str(model[L_NORM_KEYS[c]])) for c in COMPONENTS}


def daily_norm_safe(l_norm, day, buffer):
    """§6.8: дневная безопасная норма по компонентам. Без округления."""
    d = Decimal(days_in_month(day))
    return {c: l_norm[c] / d * (1 + buffer) for c in COMPONENTS}


def living_need(l_norm, items, day, buffer):
    """§10.5: живая потребность дня по компонентам + итог.

    prepaid одного компонента не покрывает другой; итог не уходит в минус.
    """
    norm = daily_norm_safe(l_norm, day, buffer)
    prepaid = prepaid_drawdown(items, day)
    per = {}
    total = Decimal("0")
    for c in COMPONENTS:
        need = max(Decimal("0"), norm[c] - prepaid[c])
        per[c] = need
        total += need
    return per, total


def remaining_norm(journal_rows, model, as_of):
    """Остаток по норме до конца месяца, по компонентам и итогом (§14.2).

    Остаток[c] = L_norm[c] − потребление с начала месяца среза:
    REG месяца + дневное таяние подтвержденных STOCK/RARE.
    Provisional, RARE-service и кэшбэк не участвуют (§6.4, §10.4.1).

    Возвращает (consumed, remaining, total_remaining) - словари по компонентам.
    """
    month_start = as_of.replace(day=1)
    consumed = {c: Decimal("0") for c in COMPONENTS}

    # REG - прямые траты месяца (категория - с учетом RECLASS, §9.7).
    # Нетто по знаку (образец - entry.next_balance): "+" вычитает
    # из потребления, остальное прибавляет; §9.7 "Нетто-эффект: -Y".
    overrides = reclass_overrides(journal_rows)
    for row in journal_rows:
        when = date.fromisoformat((row.get("date") or "").strip())
        if when < month_start or when > as_of:
            continue
        if (row.get("type") or "").strip().upper() != "REG":
            continue
        component = resolve_component(apply_reclass(row, overrides), model)
        if component is not None:
            amount = Decimal((row.get("amount") or "0").strip())
            if (row.get("sign") or "").strip() == "+":
                consumed[component] -= amount
            else:
                consumed[component] += amount

    # Амортизация prepaid: те же позиции и то же таяние, что в прогнозе
    items = active_prepaid(journal_rows, model, month_start, as_of)
    day = month_start
    while day <= as_of:
        draw = prepaid_drawdown(items, day)
        for c in COMPONENTS:
            consumed[c] += draw[c]
        day += timedelta(days=1)

    l_norm = l_norm_from_model(model)
    remaining = {c: l_norm[c] - consumed[c] for c in COMPONENTS}
    total_remaining = sum(remaining.values(), Decimal("0"))
    return consumed, remaining, total_remaining
