"""Цифровые развилки диалогов (Б.10).

Единый стиль всех развилок: варианты пронумерованы, ответ - цифра +
Enter; слово-алиас тоже принимается (обратная совместимость). Ввод-вывод
на краях (D-008 (чистые функции)): resolve_choice - чистая функция, покрыта тестами.

Формат меню: кортежи (алиасы, подпись, значение).
"""

import messages


def resolve_yes_no(raw):
    """Ответ да/нет: буква, слово или цифра -> "yes"/"no"; иное -> None.

    Регистр не важен. Слова выхода обрабатывает вызывающий через is_back.
    """
    text = (raw or "").strip().lower()
    if text in ("д", "да", "1"):
        return "yes"
    if text in ("н", "нет", "2"):
        return "no"
    return None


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


BACK_WORDS = ("назад", "отмена", "выход", "q", "exit")


def is_back(word):
    """Словарь D-042 (единый словарь управления диалогами), дополнение 15.12:
    вход толерантен, вывод каноничен.

    Принимаются "назад", "отмена", наследный "выход", "q", "exit" - в любом
    регистре и с пробелами; все они отменяют действие. Канонические подписи
    печатаются вызывающими ("Назад"/"Отмена"). "0" - цифровой алиас меню,
    решают вызывающие."""
    return word.strip().lower() in BACK_WORDS


def choose(options, default=None, exit_label=None):
    """Развилка с повтором вопроса: печатает варианты и спрашивает, пока
    выбор не будет из списка. Мусор - вопрос задается снова, без ругани.

    Возвращает значение варианта (3-й элемент кортежа) либо его индекс
    (короткие меню без значений). default - ответ на пустой ввод; None -
    отмена: пустой ввод или пункт exit_label.
    exit_label - подпись последнего пункта (номер = len(options) + 1);
    None - пункт выхода не печатается."""
    while True:
        print_options(options)
        if exit_label:
            print(f"  {len(options) + 1}. {exit_label}")
        raw = input(messages.COMMAND_PROMPT)
        word = raw.strip().lower()
        if is_back(word):
            return None
        if not word and default is None:
            return None
        if exit_label and word == str(len(options) + 1):
            return None
        idx = resolve_choice(raw, options, default=default)
        if idx is not None:
            option = options[idx]
            return option[2] if len(option) > 2 else idx


def run_menu(title, options, exit_label):
    """Универсальный контейнер меню (Г.1.6г, D-045 (меню - защита неуверенного)).

    title - подпись над списком (None - без подписи); options - кортежи
    (алиасы, подпись, значение); exit_label - подпись нулевого пункта.

    Возвращает значение выбранного пункта; None - выход (пустой Enter, 0
    или слово из единого словаря, см. is_back). Неизвестный ввод - меню
    показывается снова,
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
        if not word or word == "0" or is_back(word):
            return None
        idx = resolve_choice(raw, options, default=None)
        if idx is not None:
            return options[idx][2]
