"""Нормативное потребление и живая потребность дня.

spec:l-norm-alias - маппинг категорий по алиасам;
spec:provisional-periods / D-065 (provisional входит в L_fact) - provisional-периоды не таят в официальном прогнозе;
spec:prepaid-inventory - prepaid_drawdown (STOCK: amount/period_days, RARE: amount/period_months/days_in_month);
spec:lnorm-daily - дневные нормы (safe = base × (1 + buffer));
spec:daily-living-need - living_need[c,t] = max(0, daily_norm_safe − prepaid_drawdown).
Деньги - только Decimal, округление только на выводе (spec:money-rounding).
"""

import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

# Машинные имена компонентов - как в спеке (spec:daily-living-need).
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

    Вход толерантен к раскладке, выход каноничен (spec:input-canonical-format): единица всегда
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
    """spec:l-norm-alias: EffCategory-компонент побеждает; иначе первый алиас-подстрока.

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
    """spec:error-corrections: {id строки цепочки: EffCategory последнего RECLASS на ее корень}.

    RECLASS ссылается на исходную строку (корень цепочки). Последний RECLASS
    на корень побеждает и действует для всех замен этой цепочки.
    """
    by_id = {}
    for row in journal_rows:
        rid = (row.get("id") or "").strip()
        if rid and rid not in by_id:
            by_id[rid] = row
    root_overrides = {}
    for row in journal_rows:
        if (row.get("type") or "").strip().upper() != "RECLASS":
            continue
        ref = (row.get("ref") or "").strip()
        eff = (row.get("eff_category") or "").strip()
        if not ref or not eff:
            continue
        root_id = chain_root_id(by_id[ref], by_id) if ref in by_id else ref
        root_overrides[root_id] = eff
    overrides = dict(root_overrides)
    for rid, row in by_id.items():
        root_id = chain_root_id(row, by_id)
        if root_id in root_overrides:
            overrides[rid] = root_overrides[root_id]
    return overrides


def apply_reclass(row, overrides):
    """Строка с eff_category последнего RECLASS (spec:error-corrections) - для L_fact."""
    rid = (row.get("id") or "").strip()
    if rid in overrides:
        row = dict(row)
        row["eff_category"] = overrides[rid]
    return row


def unresolved_rows(journal_rows, model):
    """spec:l-norm-alias: ID строк REG/STOCK/RARE, чей компонент не определен.

    Молча распределять запрещено: неопознанное возвращается списком,
    вызывающий слой обязан показать его пользователю. RECLASS учитывается
    (spec:error-corrections): EffCategory последнего RECLASS спасает строку. Цепочки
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
    """spec:consumable-service: RARE-service опознается только алиасами категорий
    из MODEL; комментарий не основание."""
    if (row.get("type") or "").strip().upper() != "RARE":
        return False
    category = (row.get("category") or "").strip().lower()
    for service in model.get("rare_service_categories", []):
        if service.strip().lower() in category:
            return True
    return False


MONEY_CORRECTION_TYPES = frozenset(
    {"INCOME", "ESSENT", "DEBT", "REG", "STOCK", "RARE", "ONEOFF"}
)


def _decimal_or_none(raw):
    try:
        return Decimal((raw or "").strip())
    except InvalidOperation:
        return None


def chain_root_id(row, by_id):
    """ID исходной строки цепочки по Ref; для корня - ее собственный ID."""
    rid = (row.get("id") or "").strip()
    current = row
    seen = set()
    while True:
        current_id = (current.get("id") or "").strip()
        if current_id in seen:
            return rid
        seen.add(current_id)
        if (current.get("type") or "").strip().upper() not in MONEY_CORRECTION_TYPES:
            return rid
        ref = (current.get("ref") or "").strip()
        if not ref or ref == current_id:
            return current_id
        if ref not in by_id:
            return ref
        current = by_id[ref]


def correction_excluded_ids(journal_rows):
    """ID, выведенные из расчета цепочками корректировок (D-021 (цепочке корректировок)).

    Полное точное сторно (Ref на более раннюю строку того же типа, обратный
    знак и та же Amount) гасит и себя, и цель один раз. Прочие строки
    остаются действующими и суммируются по знаку. RECLASS не трогается.
    """
    by_id = {}
    pos_by_id = {}
    for pos, row in enumerate(journal_rows):
        rid = (row.get("id") or "").strip()
        if rid and rid not in by_id:
            by_id[rid] = row
            pos_by_id[rid] = pos
    excluded = set()
    for pos, row in enumerate(journal_rows):
        typ = (row.get("type") or "").strip().upper()
        ref = (row.get("ref") or "").strip()
        rid = (row.get("id") or "").strip()
        sign = (row.get("sign") or "").strip()
        if (
            typ not in MONEY_CORRECTION_TYPES
            or sign not in ("+", "-")
            or not ref
            or ref not in by_id
            or ref == rid
            or pos_by_id[ref] >= pos
            or ref in excluded
            or rid in excluded
        ):
            continue
        target = by_id[ref]
        ttyp = (target.get("type") or "").strip().upper()
        tsign = (target.get("sign") or "").strip()
        if (
            ttyp not in MONEY_CORRECTION_TYPES
            or tsign not in ("+", "-")
            or sign == tsign
            or typ != ttyp
        ):
            continue
        amount = _decimal_or_none(row.get("amount"))
        tamount = _decimal_or_none(target.get("amount"))
        if amount is None or not amount.is_finite() or amount != tamount:
            continue
        excluded.add(rid)
        excluded.add(ref)
    return excluded


def active_prepaid(journal_rows, model, start_day, h_forecast):
    """Собрать prepaid-позиции, чье покрытие задевает окно прогноза.

    Фильтры: период задан, не отменено цепочкой (D-021 (цепочке корректировок)),
    не provisional (spec:provisional-periods), не RARE-service (spec:consumable-service),
    категория опознана (spec:l-norm-alias), покрытие пересекается с окном прогноза.
    """
    items = []
    overrides = reclass_overrides(journal_rows)  # spec:error-corrections: последний RECLASS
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
            continue  # здесь по спеке вопрос пользователю; пока пропуск; вызывающий обязан проверить unresolved_rows (spec:l-norm-alias)
        amount = Decimal((row.get("amount") or "0").strip())
        unit, n = parsed
        date_raw = (row.get("date") or "").strip()
        start_raw = (row.get("start") or "").strip()

        if unit == "d":  # STOCK: покрытие в днях (spec:prepaid-coverage)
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
        else:  # RARE: покрытие в целых месяцах (spec:prepaid-coverage)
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
    """spec:prepaid-inventory: дневное таяние prepaid по каждому компоненту за день day."""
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
    порядок - хронологический: 'среднее последних трех' (spec:lnorm-update) без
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
    """Число полных месяцев калибровки (spec:lnorm-update). Правило разбора -
    одно, в full_months_list; здесь только счет по чистому списку."""
    months, _garbage = full_months_list(model)
    return len(months)


def confidence_buffer(full_months, has_open_high):
    """spec:lnorm-daily, D-067 (буфер доверия при открытых HIGH): ступени <3 (5%)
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
    """Норма месяца по компонентам. Пока полных месяцев < 3 (spec:lnorm-update),
    используем текущую калибровку MODEL напрямую."""
    return {c: Decimal(str(model[L_NORM_KEYS[c]])) for c in COMPONENTS}


def daily_norm_safe(l_norm, day, buffer):
    """spec:lnorm-daily: дневная безопасная норма по компонентам. Без округления."""
    d = Decimal(days_in_month(day))
    return {c: l_norm[c] / d * (1 + buffer) for c in COMPONENTS}


def living_need(l_norm, items, day, buffer):
    """spec:daily-living-need: живая потребность дня по компонентам + итог.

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
    """Остаток по норме до конца месяца, по компонентам и итогом (spec:dashboard-full).

    Остаток[c] = L_norm[c] − потребление с начала месяца среза:
    REG месяца + дневное таяние подтвержденных STOCK/RARE.
    Provisional, RARE-service и кэшбэк не участвуют (spec:provisional-periods, spec:consumable-service).

    Возвращает (consumed, remaining, total_remaining) - словари по компонентам.
    """
    month_start = as_of.replace(day=1)
    consumed = {c: Decimal("0") for c in COMPONENTS}

    # REG - прямые траты месяца (категория - с учетом RECLASS, spec:error-corrections).
    # Нетто по знаку (образец - entry.next_balance): "+" вычитает
    # из потребления, остальное прибавляет; spec:error-corrections "Нетто-эффект: -Y".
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
