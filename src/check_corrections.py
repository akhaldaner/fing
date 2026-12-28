"""Диагностика корректировок и атрибуции категорий (Фаза В.0.0).

Только чтение: data/ не изменяется. Печатает счетчики, ID строк,
значения Period и виды расхождений. Суммы, названия категорий
и событий не печатаются.

Блоки:
1. REG/STOCK/RARE с неопределенным компонентом (spec:l-norm-alias).
2. STOCK/RARE с непарсибельным Period (spec:stock-period-rules).
3. Рассогласование типа и единицы периода (spec:l-fact-month: дни - STOCK, месяцы - RARE).
4. RARE-service только по слову в комментарии (spec:consumable-service).
5. Цепочки корректировок (D-021 (цепочке корректировок)): согласованность отмен.
6. Отмены внутри active_prepaid (D-021 (цепочке корректировок): фильтр обязан исключать отмены; ненулевое число - дефект).
7. Будущие доходы календаря (окно прогноза).
8. Активных событий календаря (forecast.active_events).
"""

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import consumption
import dates
import forecast
import messages

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

CORRECTION_TYPES = ("REG", "STOCK", "RARE")


def norm(value):
    """Строка поля, приведенная; None -> ''."""
    return (value or "").strip()


def load_data():
    """Срез данных: MODEL + журнал + календарь + кредиты (только чтение)."""
    model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
    with (DATA / "journal.csv").open(encoding="utf-8") as f:
        journal = list(csv.DictReader(f))
    with (DATA / "calendar.csv").open(encoding="utf-8") as f:
        calendar_rows = list(csv.DictReader(f))
    with (DATA / "credits.csv").open(encoding="utf-8") as f:
        credits_rows = list(csv.DictReader(f))
    return model, journal, calendar_rows, credits_rows


def forecast_window(model, journal_rows, calendar_rows, credits_rows):
    """DataAsOfDate, ForecastStartDay, H_forecast - общий расчет с дашбордом.

    Горизонт считает dates.horizon (R-DEF-12/13): пустой календарь дает
    нормативный горизонт вместо падения, кредитная регулярка учитывается.
    """
    as_of = dates.data_as_of_date(model, journal_rows)
    start = dates.forecast_start_day(as_of)
    events = forecast.active_events(calendar_rows)
    horizon = dates.horizon(start, events, dates.next_debt_date(credits_rows))
    return as_of, start, horizon.h_forecast, events


def unresolved_components(journal_rows, model):
    """Блок 1: ID строк REG/STOCK/RARE, чей компонент не определен.

    Атрибуция - как в расчете: EffCategory последнего RECLASS (spec:error-corrections),
    затем алиасы MODEL (spec:l-norm-alias). None -> спека требует вопроса,
    молча распределять запрещено.
    """
    overrides = consumption.reclass_overrides(journal_rows)
    found = []
    for row in journal_rows:
        if norm(row.get("type")).upper() not in CORRECTION_TYPES:
            continue
        component = consumption.resolve_component(
            consumption.apply_reclass(row, overrides), model
        )
        if component is None:
            found.append(norm(row.get("id")))
    return found


def unparsable_periods(journal_rows):
    """Блок 2: ID STOCK/RARE и значения Period, которые parse_period не берет."""
    found = []
    for row in journal_rows:
        if norm(row.get("type")).upper() not in ("STOCK", "RARE"):
            continue
        raw = norm(row.get("period"))
        if consumption.parse_period(raw) is None:
            found.append((norm(row.get("id")), raw))
    return found


def unit_mismatches(journal_rows):
    """Блок 3: STOCK с единицей 'm', RARE с единицей 'd' (spec:l-fact-month по типу)."""
    found = []
    for row in journal_rows:
        row_type = norm(row.get("type")).upper()
        if row_type not in ("STOCK", "RARE"):
            continue
        parsed = consumption.parse_period(norm(row.get("period")))
        if parsed is None:
            continue
        unit, _ = parsed
        if (row_type == "STOCK" and unit == "m") or (
            row_type == "RARE" and unit == "d"
        ):
            found.append((norm(row.get("id")), row_type, norm(row.get("period"))))
    return found


def service_by_comment_only(journal_rows, model):
    """Блок 4: RARE, отнесенные к service только словом в комментарии.

    Норма spec:consumable-service - алиасы rare_service_categories; признака
    "слово в комментарии" в спеке нет (времянка; spec:consumable-service соблюден - кандидат на удаление).
    """
    aliases = [a.strip().lower() for a in model.get("rare_service_categories", [])]
    aliases = [a for a in aliases if a]
    found = []
    for row in journal_rows:
        if norm(row.get("type")).upper() != "RARE":
            continue
        category = norm(row.get("category")).lower()
        by_alias = any(alias in category for alias in aliases)
        by_comment = "service" in norm(row.get("comment")).lower()
        if by_comment and not by_alias:
            found.append(norm(row.get("id")))
    return found


def correction_chains(journal_rows):
    """Блок 5: цепочки корректировок, сгруппированные по Ref.

    Отмена - строка со знаком, противоположным оригиналу; у нее
    проверяется согласованность: тип совпадает, сумма равна (spec:error-corrections).
    Новая запись - строка со знаком оригинала; ее сумма законно
    отличается (это и есть исправление). Расхождения печатаются
    отдельно, без сумм.
    """
    by_ref = {}
    for row in journal_rows:
        if norm(row.get("type")).upper() == "RECLASS":
            continue
        ref = norm(row.get("ref"))
        if ref:
            by_ref.setdefault(ref, []).append(row)

    chains = []
    for ref, rows in sorted(by_ref.items()):
        original = None
        for row in journal_rows:
            if norm(row.get("id")) == ref:
                original = row
                break
        if original is None:
            chains.append((ref, [], [], [("", "нет строки-оригинала")]))
            continue
        original_sign = norm(original.get("sign")) or "+"
        cancel_ids, new_ids, mismatches = [], [], []
        for row in rows:
            rid = norm(row.get("id"))
            sign = norm(row.get("sign")) or "+"
            if sign == original_sign:
                new_ids.append(rid)  # новая запись: сумма может отличаться
                continue
            kinds = []
            if norm(row.get("type")).upper() != norm(original.get("type")).upper():
                kinds.append("тип")
            if norm(row.get("amount")) != norm(original.get("amount")):
                kinds.append("сумма")
            if kinds:
                mismatches.append((rid, "+".join(kinds)))
            else:
                cancel_ids.append(rid)
        chains.append((ref, cancel_ids, new_ids, mismatches))
    return chains


def correction_ref_set(journal_rows):
    """ID исходных строк, на которые ссылаются корректировки (не RECLASS)."""
    refs = set()
    for row in journal_rows:
        if norm(row.get("type")).upper() == "RECLASS":
            continue
        ref = norm(row.get("ref"))
        if ref:
            refs.add(ref)
    return refs


def prepaid_rows_in_window(journal_rows, model, start_day, h_forecast):
    """Блок 6: строки, которые active_prepaid взяла бы в окно прогноза.

    Диагностическое зеркало active_prepaid: те же фильтры и та же
    геометрия покрытия, но возвращаются исходные строки - нужны Sign
    и Ref, которых в item нет. Если фильтры active_prepaid изменятся,
    зеркало перестанет соответствовать - перепроверить вручную.
    """
    rows = []
    overrides = consumption.reclass_overrides(journal_rows)
    for row in journal_rows:
        if norm(row.get("type")).upper() not in ("STOCK", "RARE"):
            continue
        parsed = consumption.parse_period(norm(row.get("period")))
        if parsed is None:
            continue
        if consumption.is_provisional(row) or consumption.is_rare_service(row, model):
            continue
        component = consumption.resolve_component(
            consumption.apply_reclass(row, overrides), model
        )
        if component is None:
            continue
        date_raw = norm(row.get("date"))
        start_raw = norm(row.get("start"))
        unit, n = parsed
        if unit == "d":
            cover_start = (
                date.fromisoformat(start_raw)
                if start_raw
                else date.fromisoformat(date_raw)
            )
            cover_end = cover_start + timedelta(days=n - 1)
            if cover_end < start_day or cover_start > h_forecast:
                continue
        else:
            if start_raw:
                sy, sm = (int(x) for x in start_raw.split("-"))
            else:
                d0 = date.fromisoformat(date_raw)
                sy, sm = d0.year, d0.month
            cover_end_year, cover_end_month = consumption.add_months(sy, sm, n - 1)
            if (cover_end_year, cover_end_month) < (start_day.year, start_day.month):
                continue
            if (sy, sm) > (h_forecast.year, h_forecast.month):
                continue
        rows.append(row)
    return rows


def future_income_count(calendar_rows, start):
    """Блок 7: INCOME с Lifecycle PLANNED/CONFIRMED, дата >= начала прогноза."""
    count = 0
    for row in calendar_rows:
        if norm(row.get("type")).upper() != "INCOME":
            continue
        if norm(row.get("lifecycle")).upper() not in ("PLANNED", "CONFIRMED"):
            continue
        raw = norm(row.get("date"))
        try:
            when = date.fromisoformat(raw)
        except ValueError:
            continue
        if when >= start:
            count += 1
    return count


def main():
    model, journal, calendar_rows, credits_rows = load_data()
    as_of, start, h_forecast, events = forecast_window(
        model, journal, calendar_rows, credits_rows
    )

    print(f"{messages.DIAG_AS_OF}: {as_of}")
    print(f"{messages.DIAG_WINDOW}: {start} ... {h_forecast}")

    print()
    print(messages.DIAG_BLOCK_UNRESOLVED)
    found = unresolved_components(journal, model)
    print(f"{messages.DIAG_COUNT}: {len(found)}")
    if found:
        print(f"{messages.DIAG_IDS}: {', '.join(found)}")

    print()
    print(messages.DIAG_BLOCK_BAD_PERIOD)
    found = unparsable_periods(journal)
    print(f"{messages.DIAG_COUNT}: {len(found)}")
    for rid, period in found:
        print(messages.DIAG_BAD_PERIOD_LINE.format(id=rid, period=period))

    print()
    print(messages.DIAG_BLOCK_UNIT_MISMATCH)
    found = unit_mismatches(journal)
    print(f"{messages.DIAG_COUNT}: {len(found)}")
    for rid, row_type, period in found:
        print(
            messages.DIAG_UNIT_MISMATCH_LINE.format(
                id=rid, type=row_type, period=period
            )
        )

    print()
    print(messages.DIAG_BLOCK_SERVICE_COMMENT)
    found = service_by_comment_only(journal, model)
    print(f"{messages.DIAG_COUNT}: {len(found)}")
    if found:
        print(f"{messages.DIAG_IDS}: {', '.join(found)}")

    print()
    print(messages.DIAG_BLOCK_CHAINS)
    chains = correction_chains(journal)
    print(f"{messages.DIAG_COUNT}: {len(chains)}")
    for ref, cancel_ids, new_ids, mismatches in chains:
        cancels = ", ".join(cancel_ids) if cancel_ids else messages.DIAG_NONE
        news = ", ".join(new_ids) if new_ids else messages.DIAG_NONE
        print(messages.DIAG_CHAIN_LINE.format(ref=ref, cancel=cancels, new=news))
        for rid, kinds in mismatches:
            print(messages.DIAG_CHAIN_MISMATCH.format(id=rid or ref, kinds=kinds))

    print()
    print(messages.DIAG_BLOCK_PREPAID)
    refs = correction_ref_set(journal)
    rows = prepaid_rows_in_window(journal, model, start, h_forecast)
    cancel_rows = [row for row in rows if norm(row.get("sign")) == "+"]
    cancelled_originals = [row for row in rows if norm(row.get("id")) in refs]
    print(f"{messages.DIAG_PREPAID_TOTAL}: {len(rows)}")
    print(f"{messages.DIAG_PREPAID_CANCEL_ROWS}: {len(cancel_rows)}")
    print(f"{messages.DIAG_PREPAID_CANCELLED}: {len(cancelled_originals)}")
    if cancel_rows:
        ids = ", ".join(norm(row.get("id")) for row in cancel_rows)
        print(f"{messages.DIAG_IDS}: {ids}")
    if cancelled_originals:
        ids = ", ".join(norm(row.get("id")) for row in cancelled_originals)
        print(f"{messages.DIAG_IDS}: {ids}")

    print()
    print(messages.DIAG_BLOCK_INCOME)
    income_count = future_income_count(calendar_rows, start)
    if income_count:
        print(f"{messages.DIAG_COUNT}: {income_count}")
    else:
        print(messages.DIAG_NO_FUTURE_INCOME)

    print()
    print(messages.DIAG_BLOCK_EVENTS)
    if events:
        print(f"{messages.DIAG_COUNT}: {len(events)}")
    else:
        print(messages.DIAG_NO_ACTIVE_EVENTS)


if __name__ == "__main__":
    main()
