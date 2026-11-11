"""Определения дат из §0.3 спецификации FING_CORE (R-DEF-01 … R-DEF-04)."""

from datetime import date, timedelta


def latest_balance_row(journal_rows):
    """R-DEF-01: последняя строка JOURNAL с непустым балансом.

    journal_rows — список словарей (строки journal.csv).
    Возвращает словарь {'id', 'date', 'balance'} или None.
    """
    last = None
    for row in journal_rows:
        balance = (row.get("balance") or "").strip()
        if not balance:
            continue  # пустой баланс — пропускаем строку
        row_date = (row.get("date") or "").strip()
        if last is None or row_date >= last["date"]:
            last = {"id": row["id"], "date": row_date, "balance": balance}
    return last


def data_as_of_date(model, journal_rows):
    """R-DEF-03: DataAsOfDate из MODEL, если задан; иначе дата LatestBalanceRow."""
    explicit = (model.get("data_as_of_date") or "").strip()
    if explicit:
        return date.fromisoformat(explicit)
    row = latest_balance_row(journal_rows)
    return date.fromisoformat(row["date"])


def forecast_start_day(data_as_of):
    """R-DEF-04: ForecastStartDay = DataAsOfDate + 1 календарный день."""
    return data_as_of + timedelta(days=1)


def snapshot_staleness(data_as_of, today):
    """Устаревание среза в днях: 0 и меньше — свежий (срез вчерашний или
    сегодняшний, прогноз стартует корректно); N > 0 — столько дней между
    срезом и сегодня не подтверждено (§5.5: live-прогноз без подтверждения
    промежуточных дней запрещён — прогноз/доклад обязаны напомнить)."""
    return (today - data_as_of).days - 1
