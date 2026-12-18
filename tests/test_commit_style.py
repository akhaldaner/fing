"""Сторож формата коммитов: HEAD обязан следовать Conventional Commits.

Тип из списка: feat/fix/docs/style/refactor/perf/test/build/ci/chore/revert/security.
Проверяется только HEAD: сторож стоит на каждом коммите, историю не переписывает.
"""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ALLOWED = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
    "security",
)
RE_HEADER = re.compile(rf"^({'|'.join(ALLOWED)})(?:\([^)]+\))?!?: \S")


def commit_type(message):
    """Тип коммита из первой строки сообщения; None - формат не пройден.

    Чистая функция: git не читает, нужна только строка. Скоуп в скобках
    и восклицательный знак breaking-change допустимы, описание обязательно.
    """
    first = message.splitlines()[0] if message else ""
    match = RE_HEADER.match(first)
    return match.group(1) if match else None


class CommitTypeTest(unittest.TestCase):
    def test_allowed_types_recognized(self):
        for typ in ALLOWED:
            self.assertEqual(commit_type(f"{typ}: описание"), typ)

    def test_scope_recognized(self):
        self.assertEqual(commit_type("feat(scope): описание"), "feat")

    def test_breaking_mark_recognized(self):
        self.assertEqual(commit_type("feat!: описание"), "feat")

    def test_unknown_type_rejected(self):
        self.assertIsNone(commit_type("wip: описание"))

    def test_missing_description_rejected(self):
        self.assertIsNone(commit_type("fix:"))

    def test_head_follows_conventional_commits(self):
        message = subprocess.run(
            ["git", "log", "-1", "--pretty=%B"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIsNotNone(commit_type(message), message.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
