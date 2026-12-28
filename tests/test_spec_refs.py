"""Сторож ссылок и ключей спецификации Python-сервиса v12.0.

Проверяет:
- структуру FING_CORE.md (23 главы, оглавление, 112 ключей заголовков, 23 ключа сценариев);
- разрешение всех ссылок с префиксом spec внутри спеки, в src/ и tests/;
- отсутствие знака параграфа в Python-файлах, публичных документах и шаблоне;
- наличие 7 машинных ID связи кода и спеки в строковых литералах вне docstring;
- хранение 22 резервных норм только в таблице ROADMAP.md (по одному вхождению ID);
- совпадение версии v12.0 в FING_CORE.md и README.md и контрольные точки шаблона.

В самом файле теста токены префикса и символ параграфа собираются программно,
чтобы самопроверка файлов tests/ не ловила собственные строки примеров.
"""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PREFIX = "spec" + ":"
SEC_CHAR = chr(0xA7)
ARCHIVE_REF = "0faa4a6"

RE_SPEC = re.compile(re.escape(PREFIX) + r"([a-z0-9-]+)")
RE_HEADING_KEY = re.compile(r"^#{2,4} .+ \[([a-z0-9-]+)\]$", re.M)
RE_SCENARIO_KEY = re.compile(r"^\|\s*\[([a-z0-9-]+)\]\s*\|", re.M)
RE_CHAPTER = re.compile(r"^## (\d+)\. (.+) \[([a-z0-9-]+)\]$", re.M)
RE_HG = re.compile(r"\bHG-\d+\b")

EXPECTED_CHAPTER_COUNT = 23
EXPECTED_HEADING_KEYS = 112
EXPECTED_SCENARIO_KEYS = 23
EXPECTED_BRIDGE_IDS = frozenset({
    "HG-01", "HG-02", "HG-03", "HG-04", "HG-05",
    "R-JOURNAL-03", "VAL-DATE-05",
})
EXPECTED_GATE_IDS = frozenset({"HG-01", "HG-02", "HG-03", "HG-04", "HG-05"})

EXPECTED_RESERVE_IDS = frozenset({
    "VAL-CAL-05", "VAL-CAL-08",
    "VAL-CREDIT-05", "VAL-CREDIT-08", "VAL-CREDIT-09",
    "VAL-EMERG-01", "VAL-EMERG-02", "VAL-EMERG-06", "VAL-EMERG-07",
    "VAL-EMERG-09", "VAL-EMERG-17", "VAL-EMERG-21",
    "VAL-MODEL-07",
    "VAL-OUTPUT-02", "VAL-OUTPUT-04", "VAL-OUTPUT-08", "VAL-OUTPUT-11",
    "VAL-OUTPUT-16", "VAL-OUTPUT-17",
    "VAL-PREPAID-08", "VAL-PREPAID-09", "VAL-PREPAID-10",
})


def collect_heading_keys(text):
    return RE_HEADING_KEY.findall(text)


def collect_scenario_keys(text):
    return RE_SCENARIO_KEY.findall(text)


def spec_reference_errors(text, known_keys):
    """Проверка всех токенов с префиксом spec в произвольном тексте."""
    errors = []
    tokens = RE_SPEC.findall(text)
    if text.count(PREFIX) != len(tokens):
        errors.append("число вхождений префикса ссылки не совпадает с числом валидных токенов")
    if PREFIX in RE_SPEC.sub("", text):
        errors.append("после удаления валидных токенов остался префикс ссылки без ключа")
    for slug in tokens:
        if slug not in known_keys:
            errors.append("ссылка на неизвестный ключ: " + PREFIX + slug)
    return errors


def key_uniqueness_errors(text):
    """Глобальная уникальность ключей заголовков и ключей сценариев."""
    errors = []
    hk = collect_heading_keys(text)
    sk = collect_scenario_keys(text)
    if len(hk) != len(set(hk)):
        dup = sorted({k for k in hk if hk.count(k) > 1})
        errors.append("повторяющиеся ключи заголовков: " + ", ".join(dup))
    if len(sk) != len(set(sk)):
        dup = sorted({k for k in sk if sk.count(k) > 1})
        errors.append("повторяющиеся ключи сценариев: " + ", ".join(dup))
    overlap = set(hk) & set(sk)
    if overlap:
        errors.append("пересечение ключей заголовков и сценариев: " + ", ".join(sorted(overlap)))
    return errors


def chapter_headings(text):
    return [(int(m.group(1)), m.group(2), m.group(3)) for m in RE_CHAPTER.finditer(text)]


def toc_errors(text):
    """Сверка строк оглавления с заголовками глав ## N. (порядок, ключи, названия)."""
    errors = []
    lines = text.splitlines()
    if "## Оглавление" not in lines:
        return ["в документе отсутствует строка '## Оглавление'"]
    idx = lines.index("## Оглавление")
    toc_lines = []
    for ln in lines[idx + 1:]:
        if ln.startswith("## "):
            break
        if ln.strip():
            toc_lines.append(ln)
    entries = []
    for ln in toc_lines:
        m = re.fullmatch(r"- " + re.escape(PREFIX) + r"([a-z0-9-]+) - (.+)", ln)
        if not m:
            errors.append("строка оглавления не соответствует формату: " + ln)
            continue
        entries.append((m.group(1), m.group(2)))
    chapters = chapter_headings(text)
    expected = [(slug, title) for _, title, slug in chapters]
    if entries != expected:
        errors.append("порядок, ключи или названия в оглавлении не совпадают с заголовками глав")
    return errors


def spec_structure_errors(text):
    errors = []
    hk = collect_heading_keys(text)
    sk = collect_scenario_keys(text)
    if len(hk) != EXPECTED_HEADING_KEYS:
        errors.append(f"число ключей заголовков {len(hk)} != {EXPECTED_HEADING_KEYS}")
    if len(sk) != EXPECTED_SCENARIO_KEYS:
        errors.append(f"число ключей сценариев {len(sk)} != {EXPECTED_SCENARIO_KEYS}")
    errors.extend(key_uniqueness_errors(text))
    chapters = chapter_headings(text)
    if [n for n, _, _ in chapters] != list(range(1, EXPECTED_CHAPTER_COUNT + 1)):
        errors.append("нумерация глав ## не образует последовательность 1..23")
    errors.extend(toc_errors(text))
    return errors


def collect_non_doc_strings(source):
    """Строковые константы AST, исключая docstring модулей, функций и классов."""
    tree = ast.parse(source)
    doc_ids = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    doc_ids.add(id(val))
    result = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
            result.append(node.value)
    return result


def bridge_id_errors(spec_text, src_texts):
    """Сверка 7 машинных ID и отсутствия HG-00/HG-06/HG-07 вне docstring кода."""
    errors = []
    literals = []
    for text in src_texts:
        literals.extend(collect_non_doc_strings(text))
    joined = "\n".join(literals)
    non_doc_hg = set(RE_HG.findall(joined))
    if not non_doc_hg.issubset(EXPECTED_GATE_IDS):
        errors.append("в строковых литералах src/ вне docstring найдены коды гейтов: "
                      + ", ".join(sorted(non_doc_hg - EXPECTED_GATE_IDS)))
    for bid in sorted(EXPECTED_BRIDGE_IDS):
        if bid not in joined:
            errors.append("ID связи не найден в строковых литералах src/ вне docstring: " + bid)
        if bid not in spec_text:
            errors.append("ID связи не найден в спецификации: " + bid)
    return errors


def reserve_section_errors(roadmap_text, spec_text, expected_ids):
    """Проверка таблицы резерва защитных норм и неприсутствия этих ID в спеке."""
    errors = []
    lines = roadmap_text.splitlines()
    if "## Резерв защитных норм" not in lines:
        return ["в ROADMAP.md отсутствует раздел '## Резерв защитных норм'"]
    idx = lines.index("## Резерв защитных норм")
    sec_lines = []
    for ln in lines[idx + 1:]:
        if ln.startswith("## "):
            break
        sec_lines.append(ln)
    table_rows = [ln for ln in sec_lines if ln.startswith("|")]
    expected_rows = len(expected_ids) + 2
    if len(table_rows) != expected_rows:
        errors.append(f"строк таблицы резерва {len(table_rows)} != {expected_rows}")
    data_rows = table_rows[2:] if len(table_rows) >= 2 else []
    seen_ids = []
    for row in data_rows:
        cells = [c.strip() for c in row.split("|")[1:-1]]
        if len(cells) != 4:
            errors.append("строка таблицы резерва имеет число ячеек != 4")
            continue
        vid, norm, risk, arch = cells
        seen_ids.append(vid)
        if len(norm) < 40 or len(risk) < 20:
            errors.append("формулировка правила или защитный смысл в строке резерва пусты или неполны: " + vid)
        if ARCHIVE_REF not in arch:
            errors.append("в строке резерва отсутствует указатель архива: " + vid)
    if len(seen_ids) == len(set(seen_ids)) and set(seen_ids) != set(expected_ids):
        errors.append("набор ID в таблице резерва не совпадает с ожидаемым набором")
    for vid in expected_ids:
        if roadmap_text.count(vid) != 1:
            errors.append("ID резерва встречается в ROADMAP.md не один раз: " + vid)
        if vid in spec_text:
            errors.append("ID резерва найден в активной спецификации: " + vid)
    return errors


def iter_py_files(subdir):
    return sorted((ROOT / subdir).rglob("*.py"))


class SpecStructureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = (ROOT / "FING_CORE.md").read_text(encoding="utf-8")
        cls.keys = set(collect_heading_keys(cls.spec)) | set(collect_scenario_keys(cls.spec))

    def test_counts_and_global_uniqueness(self):
        self.assertEqual(spec_structure_errors(self.spec), [])
        self.assertEqual(len(self.keys), EXPECTED_HEADING_KEYS + EXPECTED_SCENARIO_KEYS)

    def test_chapters_1_to_23_and_keys(self):
        chapters = chapter_headings(self.spec)
        self.assertEqual([n for n, _, _ in chapters], list(range(1, 24)))
        self.assertEqual(chapters[-1][2], "scenarios")

    def test_internal_spec_links_resolve(self):
        self.assertEqual(spec_reference_errors(self.spec, self.keys), [])
        self.assertGreaterEqual(len(RE_SPEC.findall(self.spec)), 1000)


class CodeLinkMigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = (ROOT / "FING_CORE.md").read_text(encoding="utf-8")
        cls.keys = set(collect_heading_keys(spec)) | set(collect_scenario_keys(spec))

    def test_zero_section_char_in_src_and_tests_py(self):
        files = iter_py_files("src") + iter_py_files("tests")
        self.assertGreater(len(files), 50)
        for path in files:
            self.assertNotIn(SEC_CHAR, path.read_text(encoding="utf-8"), str(path.relative_to(ROOT)))

    def test_all_py_spec_links_resolve(self):
        for subdir in ("src", "tests"):
            for path in iter_py_files(subdir):
                text = path.read_text(encoding="utf-8")
                errs = spec_reference_errors(text, self.keys)
                self.assertEqual(errs, [], str(path.relative_to(ROOT)) + ": " + "; ".join(errs))

    def test_bridge_ids_in_non_doc_literals_and_spec(self):
        spec = (ROOT / "FING_CORE.md").read_text(encoding="utf-8")
        src_texts = [p.read_text(encoding="utf-8") for p in iter_py_files("src")]
        self.assertEqual(bridge_id_errors(spec, src_texts), [])

    def test_docstring_filter_excludes_hg00_and_hg06(self):
        synthetic = (
            '"""Модуль про HG-00."""\n'
            'class C:\n'
            '    """Описание HG-06."""\n'
            '    def m(self):\n'
            '        """Внутри HG-99."""\n'
            '        return "HG-01"\n'
        )
        vals = collect_non_doc_strings(synthetic)
        self.assertIn("HG-01", vals)
        joined = "\n".join(vals)
        for absent in ("HG-00", "HG-06", "HG-99"):
            self.assertNotIn(absent, joined)
        self.assertNotIn(SEC_CHAR, (ROOT / "tests" / "test_spec_refs.py").read_text(encoding="utf-8"))
        self.assertNotIn(PREFIX, (ROOT / "tests" / "test_spec_refs.py").read_text(encoding="utf-8"))


class ReserveAndDocsTest(unittest.TestCase):
    def test_reserve_table_and_absence_in_spec(self):
        self.assertEqual(len(EXPECTED_RESERVE_IDS), 22)
        roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
        spec = (ROOT / "FING_CORE.md").read_text(encoding="utf-8")
        self.assertEqual(reserve_section_errors(roadmap, spec, EXPECTED_RESERVE_IDS), [])

    def test_public_docs_have_no_section_char(self):
        for name in ("README.md", "ROADMAP.md", "DECISIONS.md", "FING_CORE.md",
                     "ARCHITECTURE.md", "user_data.example.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn(SEC_CHAR, text, name)

    def test_readme_and_spec_version_v12(self):
        spec = (ROOT / "FING_CORE.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("`v12.0`", spec[:2000])
        self.assertIn("`v12.0`", readme)
        self.assertNotIn("`v11.18`", readme)

    def test_user_data_example_variant_a_pins(self):
        text = (ROOT / "user_data.example.md").read_text(encoding="utf-8")
        for key in ("discrepancy_rounding", "discrepancy_soft_max", "discrepancy_medium_max"):
            self.assertNotIn("| " + key + "|", text)
        for key in ("discrepancy_soft_month", "discrepancy_soft_accumulated"):
            self.assertIn("| " + key + "|", text)
        self.assertIn("2026-12-09", text)
        self.assertIn("A-20261209-01", text)
        self.assertIn("месячные нормы трат по корзинам", text)


class DetectorUnitTest(unittest.TestCase):
    """Синтетические проверки силы самих детекторов (RED на поддельных данных)."""

    def test_reference_detector_unknown_target(self):
        bad = "См. " + PREFIX + "unknown-slug-xyz"
        errs = spec_reference_errors(bad, {"known-slug"})
        self.assertTrue(errs)

    def test_reference_detector_residual_prefix(self):
        for bad_tail in ("_", "SLUG", "", "/", "a_b"):
            bad = "Текст " + PREFIX + bad_tail
            errs = spec_reference_errors(bad, {"known-slug"})
            self.assertTrue(errs, repr(bad_tail))

    def test_reference_detector_accepts_clean(self):
        good = "См. " + PREFIX + "known-slug и " + PREFIX + "other-2"
        self.assertEqual(spec_reference_errors(good, {"known-slug", "other-2"}), [])

    def test_uniqueness_detector_catches_duplicate_and_overlap(self):
        dup_h = "## 1. A [key-a]\n### A1 [key-a]\n"
        self.assertTrue(key_uniqueness_errors(dup_h))
        dup_s = "| [scn-a] | x | y |\n| [scn-a] | x | y |\n"
        self.assertTrue(key_uniqueness_errors(dup_s))
        overlap = "## 1. A [scn-a]\n| [scn-a] | x | y |\n"
        self.assertTrue(key_uniqueness_errors(overlap))

    def test_toc_detector_catches_order_and_title_drift(self):
        good = (
            "## Оглавление\n"
            "- " + PREFIX + "ch-one - Первая глава\n"
            "- " + PREFIX + "ch-two - Вторая глава\n\n"
            "## 1. Первая глава [ch-one]\n"
            "## 2. Вторая глава [ch-two]\n"
        )
        self.assertEqual(toc_errors(good), [])
        swapped = (
            "## Оглавление\n"
            "- " + PREFIX + "ch-two - Вторая глава\n"
            "- " + PREFIX + "ch-one - Первая глава\n\n"
            "## 1. Первая глава [ch-one]\n"
            "## 2. Вторая глава [ch-two]\n"
        )
        self.assertTrue(toc_errors(swapped))

    def test_bridge_detector_catches_missing_and_extra(self):
        src_ok = ['"""HG-00 HG-06"""\nX = "HG-01 HG-02 HG-03 HG-04 HG-05 R-JOURNAL-03 VAL-DATE-05"\n']
        spec_ok = " ".join(sorted(EXPECTED_BRIDGE_IDS))
        self.assertEqual(bridge_id_errors(spec_ok, src_ok), [])
        self.assertTrue(bridge_id_errors(spec_ok.replace("VAL-DATE-05", ""), src_ok))
        src_bad = src_ok + ['Y = "HG-06"\n']
        self.assertTrue(bridge_id_errors(spec_ok, src_bad))

    def test_reserve_detector_catches_leak_duplicate_and_missing_row(self):
        ids = frozenset({"VAL-TEST-01", "VAL-TEST-02"})
        rows = (
            "| ID | Норма | Смысл | Архив |\n"
            "| --- | --- | --- | --- |\n"
            "| VAL-TEST-01 | " + "П" * 50 + " | " + "Р" * 25 + " | `" + ARCHIVE_REF + "` |\n"
            "| VAL-TEST-02 | " + "П" * 50 + " | " + "Р" * 25 + " | `" + ARCHIVE_REF + "` |\n"
        )
        roadmap = "## Резерв защитных норм\n\n" + rows + "\n## Следующий раздел\nТекст.\n"
        spec = "Спека без резерва."
        self.assertEqual(reserve_section_errors(roadmap, spec, ids), [])
        self.assertTrue(reserve_section_errors(roadmap + "VAL-TEST-01\n", spec, ids))
        self.assertTrue(reserve_section_errors(roadmap, spec + " VAL-TEST-02", ids))
        short = roadmap.replace(
            "| VAL-TEST-02 | " + "П" * 50 + " | " + "Р" * 25 + " | `" + ARCHIVE_REF + "` |\n", ""
        )
        self.assertTrue(reserve_section_errors(short, spec, ids))


if __name__ == "__main__":
    unittest.main()
