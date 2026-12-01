"""Атомарная запись исходника: временный файл -> бэкап -> os.replace.
Один писарь файла на все изменяющие команды (D-043 (запись файла)):
половинчатого состояния не остается ни при сбое питания, ни при исключении.
Бэкапы - в подкаталог backups рядом с исходником, имя с меткой до секунд
(D-044 (бэкапы в папку)). Формат таблиц модулю неизвестен: на входе путь
и список строк, на выходе записанный файл и путь бэкапа.
"""

import os
import shutil
from datetime import datetime
from pathlib import Path

BACKUP_DIR_NAME = "backups"
BACKUP_STAMP = "%Y-%m-%d_%H-%M-%S"


def backup_path(src):
    """Путь бэкапа: backups/user_data_ГГГГ-ММ-ДД_ЧЧ-ММ-СС.md рядом с исходником."""
    stamp = datetime.now().strftime(BACKUP_STAMP)
    return src.parent / BACKUP_DIR_NAME / f"{src.stem}_{stamp}{src.suffix}"


def write_atomic(src, lines):
    """Записать строки в файл неделимо; вернуть путь бэкапа.

    Порядок: полный текст во временный файл рядом, сброс на диск (fsync),
    бэкап копией, os.replace. Сброс на диск нужен против сбоя питания:
    переименование неделимо, но несброшенные байты могут не дойти до диска.
    Сбой на любом шаге оставляет исходник прежним, временный файл убирается.
    """
    src = Path(src)
    text = "\n".join(lines) + "\n"
    tmp = src.with_name(src.name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        backup = backup_path(src)
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, backup)
        os.replace(tmp, src)
    finally:
        tmp.unlink(missing_ok=True)
    return backup
