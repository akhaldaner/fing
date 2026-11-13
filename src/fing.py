"""Единая точка входа FING (Шаг 7).

python3 src/fing.py прогноз   — быстрый дашборд §14.1
python3 src/fing.py доклад    — полный доклад §14.2
"""

import csv
import json
import sys
from datetime import date
from pathlib import Path

import cli
import confirm
import dates
import correct
import dashboard
import entry
import messages
import plan

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_data():
    """Загрузить model.json и три CSV-таблицы из data/."""
    model = json.loads((DATA / "model.json").read_text(encoding="utf-8"))
    tables = {}
    for name in ("journal", "calendar", "credits"):
        with (DATA / f"{name}.csv").open(encoding="utf-8") as f:
            tables[name] = list(csv.DictReader(f))
    return model, tables["journal"], tables["calendar"], tables["credits"]


def warn_if_stale(model, journal):
    """Напоминание системы: срез устарел — сначала «подтверди» (D-024, §5.5).

    Авто-CONF не пишем: CONF утверждает факт «операций не было»,
    который знает только пользователь (D-008).
    """
    try:
        as_of = dates.data_as_of_date(model, journal)
    except (KeyError, TypeError, ValueError):
        return
    stale = dates.snapshot_staleness(as_of, date.today())
    if stale > 0:
        print(messages.SNAPSHOT_STALE.format(n=stale, as_of=as_of.isoformat()))
        print()


ROOT_MENU = [
    (("календарь",), messages.MENU_CALENDAR, "календарь"),
    (("запись",), messages.MENU_ENTRY, "запись"),
    (("прогноз",), messages.MENU_FORECAST, "прогноз"),
    (("доклад",), messages.MENU_REPORT, "доклад"),
    (("запланируй",), messages.MENU_PLAN, "запланируй"),
    (("исполнено",), messages.MENU_CONSUME, "исполнено"),
    (("подтверди",), messages.MENU_CONFIRM, "подтверди"),
    (("правка",), messages.MENU_FIX, "правка"),
    (("справка", "help"), messages.MENU_HELP, "справка"),
]

FIX_MENU = [
    (("исправь", "исправить"), messages.MENU_FIX_ENTRY, "исправь"),
    (("перекласс", "переклассифицировать"), messages.MENU_FIX_RECLASS, "перекласс"),
]

FIX_DISPATCH = {
    "исправь": correct.run_fix,
    "перекласс": correct.run_reclass,
}

CALENDAR_MENU = [
    (("запланируй", "запланировать"), messages.MENU_PLAN, "запланируй"),
    (("исполнено", "выполнено"), messages.MENU_CONSUME, "исполнено"),
    (("редактируй", "правь"), messages.MENU_CALENDAR_EDIT, "редактируй"),
    (("удали", "удалить"), messages.MENU_FIX_DELETE, "удали"),
]

CALENDAR_DISPATCH = {
    "запланируй": plan.run_plan,
    "исполнено": plan.run_consume,
    "редактируй": plan.run_edit,
    "удали": plan.run_delete,
}


def ask_root_command():
    """Главное меню: цифра или слово; None — выйти (0, «выход» или пусто).

    Неизвестный ввод — меню показывается снова, без сообщений об ошибке:
    развилка предполагает выбор из списка, а не экзамен на орфографию."""
    while True:
        print()
        cli.print_options(ROOT_MENU)
        print(f"  0. {messages.MENU_EXIT}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if word in ("", "0", "выход", "exit", "q"):
            return None
        idx = cli.resolve_choice(raw, ROOT_MENU, default=None)
        if idx is not None:
            return ROOT_MENU[idx][2]


def run_calendar_menu():
    """Подменю «Календарь»: планы — запланировать, исполнить, статус,
    удалить. 0/назад — в главное меню; неизвестный ввод — показываем снова."""
    while True:
        print()
        cli.print_options(CALENDAR_MENU)
        print(f"  0. {messages.MENU_BACK}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if word in ("", "0", "назад"):
            return 0
        idx = cli.resolve_choice(raw, CALENDAR_MENU, default=None)
        if idx is not None:
            return CALENDAR_DISPATCH[CALENDAR_MENU[idx][2]](ROOT)


def run_fix_menu():
    """Подменю «Исправить или переклассифицировать» (Б.10): 0/назад — в
    главное меню; неизвестный ввод — подменю показывается снова, без ругани."""
    while True:
        print()
        cli.print_options(FIX_MENU)
        print(f"  0. {messages.MENU_BACK}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if word in ("", "0", "назад"):
            return 0
        idx = cli.resolve_choice(raw, FIX_MENU, default=None)
        if idx is not None:
            return FIX_DISPATCH[FIX_MENU[idx][2]](ROOT)


def run_command(command):
    """Выполнить одну команду; вернуть код возврата (Б.10)."""
    if command in ("справка", "--help", "-h"):
        print(messages.HELP_TEXT)
        return 0
    if command == "календарь":
        return run_calendar_menu()
    if command == "правка":
        return run_fix_menu()
    if command not in (
        "прогноз",
        "доклад",
        "подтверди",
        "запись",
        "исправь",
        "перекласс",
        "запланируй",
        "удали",
        "исполнено",
        "статус",
        "редактируй",
        "правь",
    ):
        print(messages.USAGE)
        print(messages.UNKNOWN_COMMAND.format(cmd=command))
        return 2
    if command == "подтверди":
        return confirm.run(ROOT)
    if command == "исполнено":
        return plan.run_consume(ROOT)
    if command == "запись":
        return entry.run(ROOT)
    if command == "исправь":
        return correct.run_fix(ROOT)
    if command == "перекласс":
        return correct.run_reclass(ROOT)
    if command == "запланируй":
        return plan.run_plan(ROOT)
    if command == "удали":
        return plan.run_delete(ROOT)
    if command in ("статус", "редактируй", "правь"):
        return plan.run_edit(ROOT)

    model, journal, calendar_rows, credits_rows = load_data()
    warn_if_stale(model, journal)
    ctx = dashboard.gather(model, journal, calendar_rows, credits_rows)
    if command == "прогноз":
        dashboard.quick_dashboard(ctx, model)
    else:
        dashboard.full_report(ctx, model)
    return 0


def main(argv):
    """Диспетчер: с аргументом — одна команда; без аргументов — цикл
    главного меню (после любой команды меню показывается снова)."""
    if len(argv) >= 2:
        return run_command(argv[1].strip().lower())
    while True:
        command = ask_root_command()
        if command is None:
            return 0
        run_command(command)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (KeyboardInterrupt, EOFError):
        print()
        print(messages.INTERRUPTED)
        sys.exit(0)
