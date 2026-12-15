"""Команда 'досрочка' (Г.2): досрочное погашение кредитов.

Точка входа - подменю домена 'Кредиты' (D-048 (досрочное погашение)): человек гасит
кредит, а не 'делает запись'. Путь записи общий - строку собирает тот же
писарь (entry.build_line), что и в 'записи' и 'исполнено'.
Безопасный максимум - §12.3, теми же функциями, что считает дашборд;
превышение - предупреждение с переспросом, запись возможна (решение
D-048 (переспрос "записать?")). Переплата сверх остатка портфеля - записывается как есть.
Факт платежа по кредиту устаряет портфель (§8.1): MODEL в STALE.
"""

import csv
import json
from datetime import date
from decimal import Decimal

import cli
import confirm
import dashboard
import debt
import entry
import messages
import publication
import storage

SOURCE_NAME = "user_data.md"
CATEGORY = "Кредиты"
COMMENT = "досрочное погашение"


def load_tables(root):
    """model.json и три CSV-таблицы из data/.

    Дублирует fing.load_data: prepay не может импортировать fing (тот
    сам импортирует prepay - замкнутый круг). Автоподготовка (Г.1.9)
    гарантирует: к моменту вызова файлы свежие.
    """
    data = root / "data"
    model = json.loads((data / "model.json").read_text(encoding="utf-8"))
    tables = {}
    for name in ("journal", "calendar", "credits"):
        with (data / f"{name}.csv").open(encoding="utf-8") as f:
            tables[name] = list(csv.DictReader(f))
    return model, tables["journal"], tables["calendar"], tables["credits"]


def check_prepay(amount, safe_max):
    """Контроль §12.3 (чистая функция): True - сумма в пределах
    безопасного максимума; False - превышение, нужно предупреждение."""
    return amount <= safe_max


def build_prepay_line(row_id, day, amount, last_balance, comment=COMMENT):
    """Строка DEBT-факта досрочки в JOURNAL (чистая функция).

    Формат тот же, что у платежа через 'исполнено' (§9.1): сумма
    положительная, знак - свойство типа, EffCategory '-' (кредитные
    платежи в нормы жизни не входят)."""
    balance = entry.next_balance(last_balance, "-", amount)
    return entry.build_line(
        row_id=row_id,
        day=day,
        sign="-",
        op_type="DEBT",
        category=CATEGORY,
        eff_category="-",
        amount=amount,
        balance=balance,
        comment=comment,
    )


def ask_over_max(amount, safe_max):
    """Переспрос при превышении безопасного максимума (D-038 (переспрос поведением):
    неопознанный ответ не выбрасывает из команды, а спрашивается снова).
    True - записать, False - отмена ([нет] или [выход])."""
    print(
        messages.PREPAY_TOO_MUCH.format(
            max=dashboard.fmt(dashboard.money(safe_max)),
            amount=dashboard.fmt(dashboard.money(amount)),
        )
    )
    while True:
        raw = input(messages.PREPAY_CONFIRM_PROMPT).strip().lower()
        if raw in ("да", "д", "yes", "y"):
            return True
        if raw == "0" or cli.is_back(raw) or raw in ("нет", "н", "no", "n"):
            return False
        print(messages.PREPAY_CONFIRM_BAD)


def run(root):
    """Диалог 'досрочка': заморозка → максимум → сумма → контроль → запись."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    model, journal_csv, calendar_csv, credits_csv = load_tables(root)
    open_d = confirm.read_open_d(root)
    ctx = dashboard.gather(model, journal_csv, calendar_csv, credits_csv, open_d)
    gate = dashboard.first_failed_gate(
        model, ctx["em_active"], ctx["horizon"].incomplete, ctx["open_d"]
    )
    if gate is not None:
        # отказ один на дашборд и досрочку: два словаря расходились бы
        print(
            dashboard.blocker_advice(
                gate, ctx["h_emergency"], ctx["horizon"], ctx["open_d"]
            )
            or messages.PREPAY_BLOCKED_EMERGENCY
        )
        return 1

    safe_max = dashboard.money(
        dashboard.max_prepay_possible(
            ctx["current_floor"],
            ctx["next_regular"],
            ctx["pillow_worst"],
            Decimal(model["pil_safe"]),
            None,
        )
    )
    # единое представление для экрана и сравнения: введенное показанное
    # число не должно говорить 'больше' (трофей репетиции 18.11)
    print(f"{messages.PREPAY_SAFE_MAX}: {dashboard.fmt(safe_max)} ₽")

    lines = src.read_text(encoding="utf-8").splitlines()
    queue = debt.current_priority_order(lines)
    if queue:
        print(f"{messages.PREPAY_FIRST_LOAN} {queue[0]}")

    amount = entry.ask_amount(messages.PREPAY_AMOUNT_PROMPT)
    if amount is None:
        return 1

    if not check_prepay(amount, safe_max):
        if not ask_over_max(amount, safe_max):
            print(messages.PREPAY_CANCELLED)
            return 1

    journal = confirm.journal_rows(lines)
    today = date.today()

    # Г.5б: водопад по очереди - журнал сверху, балансы кредитов сразу
    lines, payoff_log = debt.apply_payoff(lines, amount)
    # HG-06: положительная досрочка конкретного кредита требует
    # подтвержденного банком остатка именно этого кредита (R-CREDIT-03).
    # Проверяется каждый кредит, которого коснулся водопад, не только
    # первый по очереди: излишек перетекает дальше (§12.1, §12.3).
    missing = debt.unconfirmed_payoffs(lines, payoff_log)
    if missing:
        print(messages.PREPAY_NO_PAYOFF.format(names=", ".join(missing)))
        return 1
    if payoff_log:
        print(messages.PREPAY_PAYOFF_HEADER)
        for name, paid, new_balance in payoff_log:
            print(
                messages.PREPAY_LOAN_PAID.format(
                    name=name,
                    paid=dashboard.fmt(dashboard.money(paid)),
                    balance=dashboard.fmt(dashboard.money(new_balance)),
                )
            )

    # сегодняшний CONF ('операций не было') реальная досрочка заменяет
    lines, conf_row = confirm.remove_today_conf(lines, journal, today)
    if conf_row is not None:
        journal.remove(conf_row)
        print(messages.CONF_REPLACED)
        print(f"  - {conf_row.strip()}")

    row_id = entry.next_id(journal, today)
    last_balance = entry.last_balance(journal)
    if payoff_log:
        names = " → ".join(name for name, _, _ in payoff_log)
        payoff_comment = f"{COMMENT}: {names}"
    else:
        payoff_comment = COMMENT
    fact = build_prepay_line(
        row_id, today.isoformat(), amount, last_balance, comment=payoff_comment
    )

    lines[:] = debt.set_freshness(lines, "STALE")
    last_row = confirm.journal_rows(lines)[-1]
    lines.insert(lines.index(last_row) + 1, fact)
    storage.write_atomic(src, lines)
    print(messages.PREPAY_ADDED)
    print(f"  {fact.strip()}")
    print(messages.DEBT_NOW_STALE)
    return publication.publish(root)
