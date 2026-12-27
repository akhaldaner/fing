"""Сервисное обеспечение месячного бюджета в исходном журнале."""

from pathlib import Path

import confirm
import consumption
import dates
import entry
import monthly_budget
import publication
import storage

SOURCE_NAME = "user_data.md"


def ensure_root_budget(root, model, journal, open_d):
    """Создать бюджет месяца среза при отсутствии и опубликовать его.

    Возвращает (код_публикации, создан_ли_новый_бюджет). При существующем
    бюджете ничего не пишет и публикацию не перезапускает.
    """
    root = Path(root)
    src = root / "data" / SOURCE_NAME
    lines = src.read_text(encoding="utf-8").splitlines()
    as_of = dates.data_as_of_date(model, journal)
    month = monthly_budget.month_key(as_of)
    l_norm = consumption.l_norm_from_model(model)
    buffer = consumption.confidence_buffer(
        consumption.full_months_count(model),
        confirm.has_open_high(open_d),
    )
    source_rows = confirm.journal_rows(lines)
    row_id = entry.next_id(source_rows, as_of)
    updated, created = monthly_budget.ensure_budget_lines(
        lines, month, l_norm, buffer, row_id, record_date=as_of
    )
    if not created:
        return 0, False
    storage.write_atomic(src, updated)
    return publication.publish(root), True
