"""Единая точка входа FING (Шаг 7).

python3 src/fing.py прогноз   - быстрый дашборд spec:dashboard-brief
python3 src/fing.py доклад    - полный доклад spec:dashboard-full

Главное меню - доменная структура (Г.1.6г, D-045 (меню - защита неуверенного)): Календарь,
Журнал, Дашборд, Кредиты, Справка. Прямые команды и алиасы неизменны.
"""

import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import budget_service
import cli
import closing
import confirm
import dates
import correct
import dashboard
import entry
import messages
import plan
import prepay
import problem_solver
import update
import view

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
    """Напоминание системы: срез устарел - сначала 'подтверди' (D-022 (свежесть среза), spec:slice-freshness).

    Авто-CONF не создается: CONF утверждает факт 'операций не было',
    который знает только пользователь (D-022 (авто-CONF не пишется)).
    """
    try:
        as_of = dates.data_as_of_date(model, journal)
    except (KeyError, TypeError, ValueError):
        return
    stale = dates.snapshot_staleness(as_of, date.today())
    if stale > 0:
        print(messages.SNAPSHOT_STALE.format(n=stale, as_of=as_of.isoformat()))
        print()


def prepare_data():
    """Г.1.9: автоподготовка данных перед любой командой, которая их читает.

    Конвертер и валидатор запускаются автоматически; при сбое команда
    не выполняется - вывод на устаревших или неконсистентных данных
    недопустим. Успешная подготовка ничего не печатает: строки статуса
    'все в порядке' убраны в шаге Г.1.7 как информационный шум.
    """
    conv = subprocess.run(
        [sys.executable, str(ROOT / "src" / "convert_user.py")],
        capture_output=True,
        text=True,
    )
    # конвертер не падает с ненулевым кодом даже при пропаже файла -
    # ошибка ловится по строке 'Готово:' в его выводе
    if conv.returncode != 0 or "Готово:" not in conv.stdout:
        if conv.stdout:
            print(conv.stdout)
        if conv.stderr:
            print(conv.stderr)
        print(messages.PREPARE_FAILED)
        return False
    val = subprocess.run(
        [sys.executable, str(ROOT / "src" / "validate.py")],
        capture_output=True,
        text=True,
    )
    if val.returncode != 0:
        if val.stdout:
            print(val.stdout)
        if val.stderr:
            print(val.stderr)
        print(messages.PREPARE_FAILED)
        return False
    return True


JOURNAL_REPAIR_ITEMS = frozenset({"подтверди", "исправить"})
CALENDAR_REPAIR_ITEMS = frozenset({"редактируй", "удали"})
CREDITS_REPAIR_ITEMS = frozenset({"поправь"})


def run_checked(handler, repair=False):
    """Вызвать обработчик с единой политикой prepare_data.

    Ремонтные команды читают исходник и завершаются общей публикацией,
    поэтому предварительная автоподготовка им не требуется. Остальные
    команды запускаются только после успешной prepare_data.
    """
    if not repair and not prepare_data():
        return 1
    return handler(ROOT)


ROOT_MENU = [
    (("календарь",), messages.MENU_CALENDAR, "календарь"),
    (("журнал",), messages.MENU_JOURNAL, "журнал"),
    (("дашборд",), messages.MENU_DASHBOARD, "дашборд"),
    (("кредиты",), messages.MENU_CREDITS, "кредиты"),
    (("закрытие",), messages.MENU_CLOSING, "закрытие"),
    (("справка", "help"), messages.MENU_HELP, "справка"),
]

CREDITS_MENU = [
    (("досрочка", "внести"), messages.MENU_PREPAY, "досрочка"),
    (("обнови", "обновить"), messages.MENU_CREDITS_UPDATE, "обнови"),
    (("поправь", "правь"), messages.MENU_CREDITS_EDIT, "поправь"),
    (("просмотр", "покажи"), messages.MENU_VIEW_ITEM, "просмотр"),
]

CREDITS_DISPATCH = {
    "досрочка": prepay.run,
    "обнови": update.run_update,
    "поправь": update.run_fix_balance,
    "просмотр": view.run_credits,
}

CALENDAR_MENU = [
    (("запланируй", "запланировать"), messages.MENU_PLAN, "запланируй"),
    (("продли", "продлить"), messages.MENU_PROLONG, "продли"),
    (("исполнено", "выполнено"), messages.MENU_CONSUME, "исполнено"),
    (("редактируй", "правь"), messages.MENU_CALENDAR_EDIT, "редактируй"),
    (("удали", "удалить"), messages.MENU_FIX_DELETE, "удали"),
    (("просмотр", "покажи"), messages.MENU_VIEW_ITEM, "просмотр"),
]

CALENDAR_DISPATCH = {
    "запланируй": plan.run_plan,
    "продли": plan.run_prolong,
    "исполнено": plan.run_consume,
    "редактируй": plan.run_edit,
    "удали": plan.run_delete,
    "просмотр": view.run_calendar,
}

JOURNAL_MENU = [
    (("запись", "записать"), messages.MENU_ENTRY, "запись"),
    (("подтверди", "подтвердить"), messages.MENU_CONFIRM, "подтверди"),
    (("исправь", "исправить"), messages.MENU_FIX_ENTRY, "исправить"),
    (("перекласс", "переклассифицировать"), messages.MENU_FIX_RECLASS, "перекласс"),
    (("проблемы", "проблема"), messages.MENU_PROBLEMS, "проблемы"),
    (("период", "периоды"), messages.MENU_PERIODS, "период"),
    (("просмотр", "покажи"), messages.MENU_VIEW_ITEM, "просмотр"),
]

JOURNAL_DISPATCH = {
    "запись": entry.run,
    "подтверди": confirm.run,
    "исправить": correct.run_fix,
    "перекласс": correct.run_reclass,
    "просмотр": view.run_journal,
    "период": view.run_periods,
    "проблемы": problem_solver.run_problems,
}

DASHBOARD_MENU = [
    (("прогноз",), messages.MENU_FORECAST_ITEM, "прогноз"),
    (("доклад",), messages.MENU_REPORT_ITEM, "доклад"),
]

CLOSE_MENU = [
    (("закрой", "закрыть"), messages.MENU_CLOSE_MONTH, "закрой"),
]

CLOSE_DISPATCH = {
    "закрой": closing.run_close_month,
}


def ask_root_command():
    """Главное меню (контейнер, D-045 (меню - защита неуверенного)); None - выйти."""
    return cli.run_menu(None, ROOT_MENU, messages.MENU_EXIT)


def run_calendar_menu():
    """Подменю 'Календарь' (контейнер, D-045 (меню - защита неуверенного)); 0/назад - в главное меню."""
    cmd = cli.run_menu(None, CALENDAR_MENU, messages.MENU_BACK)
    if cmd is None:
        return 0
    return run_checked(CALENDAR_DISPATCH[cmd], repair=cmd in CALENDAR_REPAIR_ITEMS)


def run_journal_menu():
    """Подменю 'Журнал' (Г.1.6г): записи и исправления фактов."""
    cmd = cli.run_menu(None, JOURNAL_MENU, messages.MENU_BACK)
    if cmd is None:
        return 0
    return run_checked(JOURNAL_DISPATCH[cmd], repair=cmd in JOURNAL_REPAIR_ITEMS)


def run_dashboard(command):
    """прогноз/доклад: бюджет месяца, загрузка данных и вывод."""
    model, journal, calendar_rows, credits_rows = load_data()
    open_d = confirm.read_open_d(ROOT)
    code, _created = budget_service.ensure_root_budget(
        ROOT, model, journal, open_d
    )
    if code != 0:
        return code
    model, journal, calendar_rows, credits_rows = load_data()
    warn_if_stale(model, journal)
    open_d = confirm.read_open_d(ROOT)
    ctx = dashboard.gather(model, journal, calendar_rows, credits_rows, open_d)
    if command == "прогноз":
        dashboard.quick_dashboard(ctx, model)
    else:
        dashboard.full_report(ctx, model, open_d)
    return 0


def run_dashboard_menu():
    """Подменю 'Дашборд' (Г.1.6г): прогноз и полный доклад."""
    cmd = cli.run_menu(None, DASHBOARD_MENU, messages.MENU_BACK)
    if cmd is None:
        return 0
    return run_dashboard(cmd)


def run_credits_menu():
    """Подменю 'Кредиты' (Г.1.6г): досрочное погашение, сверка с банком."""
    cmd = cli.run_menu(None, CREDITS_MENU, messages.MENU_BACK)
    if cmd is None:
        return 0
    return run_checked(CREDITS_DISPATCH[cmd], repair=cmd in CREDITS_REPAIR_ITEMS)


def run_close_menu():
    """Подменю 'Закрытие периода' (контейнер); 0/назад - в главное меню.
    Выбранный пункт идет через run_command: там автоподготовка данных
    и страж неизвестной команды, второй путь их бы обошел.
    """
    cmd = cli.run_menu(None, CLOSE_MENU, messages.MENU_BACK)
    if cmd is None:
        return 0
    return run_command(cmd)


def run_command(command):
    """Выполнить одну команду; вернуть код возврата (Б.10)."""
    if command in ("справка", "--help", "-h"):
        print(messages.HELP_TEXT)
        return 0
    if command == "календарь":
        return run_calendar_menu()
    if command in ("журнал", "правка"):
        return run_journal_menu()
    if command == "кредиты":
        return run_credits_menu()
    if command == "закрытие":
        return run_close_menu()
    if command not in (
        "прогноз",
        "доклад",
        "подтверди",
        "запись",
        "исправь",
        "перекласс",
        "запланируй",
        "продли",
        "удали",
        "исполнено",
        "статус",
        "редактируй",
        "правь",
        "обнови",
        "досрочка",
        "проблемы",
        "период",
        "закрой",
        "закрыть",
        "дашборд",
    ):
        print(messages.USAGE)
        print(messages.UNKNOWN_COMMAND.format(cmd=command))
        return 2
    if command == "дашборд":
        if not prepare_data():
            return 1
        return run_dashboard_menu()
    if command == "подтверди":
        return run_checked(confirm.run, repair=True)
    if command == "исполнено":
        return run_checked(plan.run_consume)
    if command == "запись":
        return run_checked(entry.run)
    if command == "исправь":
        return run_checked(correct.run_fix, repair=True)
    if command == "перекласс":
        return run_checked(correct.run_reclass)
    if command == "запланируй":
        return run_checked(plan.run_plan)
    if command == "продли":
        return run_checked(plan.run_prolong)
    if command == "удали":
        return run_checked(plan.run_delete, repair=True)
    if command in ("статус", "редактируй", "правь"):
        return run_checked(plan.run_edit, repair=True)
    if command == "обнови":
        return run_checked(update.run_update)
    if command == "досрочка":
        return run_checked(prepay.run)
    if command == "проблемы":
        return run_checked(problem_solver.run_problems)
    if command == "период":
        return run_checked(view.run_periods)
    if command in ("закрой", "закрыть"):
        return run_checked(closing.run_close_month)
    if not prepare_data():
        return 1
    return run_dashboard(command)


def main(argv):
    """Диспетчер: с аргументом - одна команда; без аргументов - цикл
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
