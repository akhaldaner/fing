"""Единый реестр компонентов потребления [волна 'Единое наименование']."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import consumption  # noqa: E402


class ComponentsRegistryTest(unittest.TestCase):
    def test_every_component_has_all_fields(self):
        for name, spec in consumption.COMPONENTS.items():
            self.assertTrue(spec["label"], name)
            self.assertTrue(spec["l_norm"], name)
            self.assertTrue(spec["aliases"], name)

    def test_model_keys_unique_across_components(self):
        keys = [spec["l_norm"] for spec in consumption.COMPONENTS.values()]
        self.assertEqual(len(keys), len(set(keys)))
        alias_keys = [spec["aliases"] for spec in consumption.COMPONENTS.values()]
        self.assertEqual(len(alias_keys), len(set(alias_keys)))

    def test_order_is_alias_contract(self):
        """Порядок компонентов - часть контракта алиасов [R-ALIAS-01]."""
        self.assertEqual(
            tuple(consumption.COMPONENTS),
            ("COMP_FOOD", "COMP_HOUSEHOLD", "COMP_HEALTH", "COMP_CARE"),
        )
