"""Цифровые развилки диалогов (Б.10).

Единый стиль всех развилок: варианты пронумерованы, ответ - цифра +
Enter; слово-алиас тоже принимается (обратная совместимость). Ввод-вывод
на краях (D-008 (чистые функции)): resolve_choice - чистая функция, покрыта тестами.

Формат меню: кортежи (алиасы, подпись, значение).
"""

import messages


def print_options(options):
    """Пронумеровать варианты меню: '  1. Подпись'."""
    for i, (_aliases, label, *_rest) in enumerate(options, start=1):
        print(f"  {i}. {label}")


def resolve_choice(raw, options, default=0):
    """Ответ -> индекс варианта; None - не распознан.

    Цифра 1..n - по позиции; слово - по алиасам (регистр не важен);
    пустой ввод -> default (по умолчанию - первый вариант).
    """
    text = raw.strip().lower()
    if not text:
        return default
    if text.isdigit():
        n = int(text)
        return n - 1 if 1 <= n <= len(options) else None
    for i, (aliases, _label, *_rest) in enumerate(options):
        if text in aliases:
            return i
    return None


def choose(options, default=None, extra_exit=(), exit_label=None):
    """Развилка с повтором вопроса: печатает варианты и спрашивает, пока
    выбор не будет из списка. Мусор - вопрос задается снова, без ругани.

    Возвращает значение варианта (3-й элемент кортежа) либо его индекс
    (короткие меню без значений). default - ответ на пустой ввод; None -
    отмена: пустой ввод, пункт exit_label или слово из extra_exit.
    exit_label - подпись последнего пункта (номер = len(options) + 1);
    None - пункт выхода не печатается."""
    while True:
        print_options(options)
        if exit_label:
            print(f"  {len(options) + 1}. {exit_label}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if word in extra_exit:
            return None
        if not word and default is None:
            return None
        if exit_label and word == str(len(options) + 1):
            return None
        idx = resolve_choice(raw, options, default=default)
        if idx is not None:
            option = options[idx]
            return option[2] if len(option) > 2 else idx


def run_menu(title, options, exit_label, extra_exit=()):
    """Универсальный контейнер меню (Г.1.6г, D-045 (меню - защита неуверенного)).

    title - подпись над списком (None - без подписи); options - кортежи
    (алиасы, подпись, значение); exit_label - подпись нулевого пункта;
    extra_exit - слова, означающие выход (корень: 'выход'; подменю: 'назад').

    Возвращает значение выбранного пункта; None - выход (пустой Enter, 0
    или слово из extra_exit). Неизвестный ввод - меню показывается снова,
    без ругани (Б.10, D-031 (единый стиль развилок): развилка предполагает выбор, а не экзамен).
    """
    while True:
        print()
        if title:
            print(title)
        print_options(options)
        print(f"  0. {exit_label}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if word in ("", "0", *extra_exit):
            return None
        idx = resolve_choice(raw, options, default=None)
        if idx is not None:
            return options[idx][2]
