"""Единый источник констант стыка convert_user -> ридеры (В.0.1).

Конвертер пишет csv/json по этим именам и колонкам, ридеры и тесты
читают. Правка здесь меняет контракт стыка для всех сторон сразу.
"""

JOURNAL_FILE_NAME = "journal.csv"
CALENDAR_FILE_NAME = "calendar.csv"
CREDITS_FILE_NAME = "credits.csv"
MODEL_FILE_NAME = "model.json"

UNICODE_MINUS = "\u2212"

PLACEHOLDER_VALUES = {"", "-", "–", "None", "null", "n/a", "na"}

JOURNAL_COLUMNS = [
    "id",
    "date",
    "sign",
    "type",
    "category",
    "eff_category",
    "amount",
    "period",
    "start",
    "balance",
    "cashback",
    "ref",
    "comment",
]

CALENDAR_COLUMNS = [
    "date",
    "event",
    "amount",
    "type",
    "lifecycle",
    "flag",
    "journal_ref",
    "comment",
]

CREDITS_COLUMNS = [
    "no",
    "balance",
    "payment",
    "rate",
    "next_payment_date",
    "end_date",
    "prepay_effect",
    "status",
    "comment",
]