"""Определения дат из spec:snapshot-dates спецификации FING_CORE (R-DEF-01...04, R-DEF-12/13)."""

import calendar
from collections import namedtuple
from decimal import Decimal
from datetime import date, timedelta


def latest_balance_row(journal_rows):
    """R-DEF-01: последняя строка JOURNAL с непустым балансом.

    journal_rows - список словарей (строки journal.csv).
    Возвращает словарь {'id', 'date', 'balance'} или None.
    """
    last = None
    for row in journal_rows:
        balance = (row.get("balance") or "").strip()
        if not balance:
            continue  # пустой баланс - пропускаем строку
        row_date = (row.get("date") or "").strip()
        if last is None or row_date >= last["date"]:
            last = {"id": row["id"], "date": row_date, "balance": balance}
    return last


def effective_balance(journal_rows):
    """R-DEF-02: эффективный остаток на срез (последний снимок Balance плюс хвост).

    Строка с заполненным balance задает новую точку отсчета. Строки с пустым
    balance и знаком + или - прибавляются или вычитаются из нее по порядку
    записи (так учитываются пары корректировок с пустым Balance). Возвращает
    Decimal или None, если снимка остатка еще не было.
    """
    balance = None
    for row in journal_rows:
        raw_balance = (row.get("balance") or "").strip()
        if raw_balance:
            balance = Decimal(raw_balance)
            continue
        sign = (row.get("sign") or "").strip()
        if balance is not None and sign in ("+", "-"):
            raw_amount = (row.get("amount") or "").strip()
            if raw_amount:
                amount = Decimal(raw_amount)
                balance = balance + amount if sign == "+" else balance - amount
    return balance


def data_as_of_date(model, journal_rows):
    """R-DEF-03: DataAsOfDate из MODEL, не раньше даты LatestBalanceRow."""
    row = latest_balance_row(journal_rows)
    explicit = (model.get("data_as_of_date") or "").strip()
    if explicit:
        value = date.fromisoformat(explicit)
        if row is not None:
            latest = date.fromisoformat(row["date"])
            if latest > value:
                return latest
        return value
    return date.fromisoformat(row["date"])


def forecast_start_day(data_as_of):
    """R-DEF-04: ForecastStartDay = DataAsOfDate + 1 календарный день."""
    return data_as_of + timedelta(days=1)


def snapshot_staleness(data_as_of, today):
    """Устаревание среза в днях: 0 и меньше - свежий (срез вчерашний или
    сегодняшний, прогноз стартует корректно); N > 0 - столько дней между
    срезом и сегодня не подтверждено (spec:slice-freshness: live-прогноз без подтверждения
    промежуточных дней запрещен - прогноз/доклад обязаны напомнить)."""
    return (today - data_as_of).days - 1


Horizon = namedtuple("Horizon", ["h_forecast", "h_required", "incomplete"])


def horizon(start_day, events, next_debt_date=None):
    """Горизонт прогноза: H_required (R-DEF-12) и H_forecast (R-DEF-13).

    events - активные события календаря (отбор делает forecast.active_events).
    next_debt_date - date ближайшей кредитной регулярки из CREDITS; None,
    если активных кредитов нет. Возвращает Horizon(h_forecast, h_required,
    incomplete); incomplete=True - пометка [incomplete-calendar] и заморозка
    P1 (spec:forecast-horizon).

    D-077 (три полных месяца): база H_required - конец второго месяца после
    месяца старта (текущий и два последующих полных). События дальше базы
    горизонт не тянут; календарь короче базы обрезает H_forecast по дате
    последнего события (incomplete=True, маркер даты в выводе).
    События раньше начала прогноза в расчете не участвуют (R-DATE-02).
    Событий на горизонте нет - горизонт равен H_required, incomplete=True:
    нормативное потребление продолжается, досрочка не разрешается
    (D-069 (горизонт при отсутствии событий)). Нераспознанная дата
    пропускается: ошибки дат - предмет валидатора.
    """
    # D-077 (три полных месяца): база - конец второго месяца после текущего
    month = start_day.month - 1 + 2
    year = start_day.year + month // 12
    month = month % 12 + 1
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    event_dates = []
    income_dates = []
    for row in events:
        try:
            when = date.fromisoformat((row.get("date") or "").strip())
        except ValueError:
            continue
        if when < start_day:
            continue
        event_dates.append(when)
        if (row.get("type") or "").strip().upper() == "INCOME":
            income_dates.append(when)
    last_event = max(event_dates) if event_dates else None
    terms = [month_end]
    if next_debt_date is not None:
        terms.append(next_debt_date + timedelta(days=1))
    if income_dates:
        terms.append(min(income_dates) + timedelta(days=1))
    h_required = max(terms)
    if last_event is None:
        return Horizon(h_required, h_required, True)
    h_forecast = min(h_required, last_event)
    return Horizon(h_forecast, h_required, h_forecast < h_required)


def next_debt_date(credits_rows):
    """Ближайшая дата кредитной регулярки (R-DEF-12): минимум
    NextPaymentDate по активным кредитам; None - активных с датой нет.
    Нераспознанная дата пропускается: ошибки дат - предмет валидатора.
    """
    found = []
    for row in credits_rows:
        if (row.get("status") or "").strip().upper() != "ACTIVE":
            continue
        raw = (row.get("next_payment_date") or "").strip()
        if not raw:
            continue
        try:
            found.append(date.fromisoformat(raw))
        except ValueError:
            continue
    return min(found) if found else None
