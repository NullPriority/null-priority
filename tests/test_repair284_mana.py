import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.abilities import ActivatedAbility
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import FixedManaMode
from quorune.mana import ManaMode, ProductionChoice
from quorune.mana_ability_runtime import (
    mana_modes_for_ability, mana_output_for_ability, select_tap_mana_output,
)
from quorune.triggered_mana import TapManaSource, TriggeredManaOutput, commit_triggered_mana


class ManaRuntime(unittest.TestCase):
    def setUp(self):
        self.host = SimpleNamespace(state=SimpleNamespace())
        self.source = SimpleNamespace(counters={})

    def ability(self, *outputs, **fields):
        return ActivatedAbility("a", 0, "{T}: Add mana.", "{T}", "Add mana.", ("battlefield",), {},
                                mana_ability=True, tap_source=True,
                                fixed_mana_outputs=outputs, **fields)

    def output(self, ability, **response):
        return mana_output_for_ability(self.host, "A", self.source, ability, response)

    def test_fixed_modes(self):
        for symbols, expected in (("{3}", ({"C": 3},)), ("{S}{S}", ({"C": 2},)),
                                  ("{R/P}", ({"R": 1},)), ("{2/W}", ({"C": 2}, {"W": 1}))):
            with self.subTest(symbols=symbols):
                ability = self.ability(*(FixedManaMode.from_bundle(b)
                                         for b in ProductionChoice.parse(symbols).bundles()))
                for bundle in expected:
                    actual = self.output(ability, mana_output=bundle)
                    self.assertEqual({k: v for k, v in actual.items() if v}, bundle)
                with self.assertRaises(GameRuleError):
                    self.output(ability, mana_output={"C": 2, "W": 1})

    def test_repair284_mana_ManaRuntime_zero(self):
        ability = self.ability(FixedManaMode(colorless=3))
        self.assertEqual(self.output(ability)["C"], 3)
        with self.assertRaises(GameRuleError):
            self.output(ability, mana_output={"C": 0})
        zero = next(ProductionChoice.parse("{0}").bundles())
        with patch("quorune.mana_ability_runtime.mana_modes_for_ability",
                   return_value=(ManaMode(zero), ManaMode({"G": 1}))):
            self.assertEqual(self.output(ability, mana_output=zero), zero)

    def test_repair284_mana_ManaRuntime_target(self):
        with self.assertRaises(ValueError):
            self.ability(FixedManaMode(red=1), target_schema={})
        ability = self.ability(FixedManaMode(red=1))
        # Simulate malformed external input after descriptor construction.
        object.__setattr__(ability, "target_schema", {})
        self.assertEqual(mana_modes_for_ability(self.host, "A", self.source, ability), ())
        with self.assertRaises(GameRuleError):
            self.output(ability, mana_choice="R")

    @patch("quorune.mana_ability_runtime.tap_mana_replacement_providers", return_value=())
    @patch("quorune.mana_ability_runtime.tap_mana_production_factor", return_value=2)
    def test_multiplier(self, *_):
        mode = ManaMode({"G": 1}, tap_mana_multipliers=(("p", 2),))
        self.assertEqual(mode.production_output()["G"], 2)
        self.assertEqual(mode.production_output(frozenset({"p"}))["G"], 1)
        self.assertEqual(mode.production_output(),
                         select_tap_mana_output(self.host, "A", None, mode.bundle))
        with self.assertRaises(GameRuleError):
            ManaMode({"G": True}, tap_mana_multipliers=(("p", 2),)).production_output()

    def test_immediate_bonus(self):
        tap = TapManaSource("p", "p1", "p", frozenset({"land"}), frozenset(), frozenset())
        output = TriggeredManaOutput("q", "q", FixedManaMode(green=1), False, controller="B")
        host = SimpleNamespace(_add_mana_to_pool=Mock(), _log=Mock())
        with patch("quorune.triggered_mana.fixed_mana_providers", return_value=()), patch(
                "quorune.triggered_mana._tap_outputs", return_value=((output,),)):
            self.assertFalse(commit_triggered_mana(host, "A", tap, {"G": 0}))
            host._add_mana_to_pool.assert_not_called()
            self.assertTrue(commit_triggered_mana(host, "A", tap, {"G": 1}))
            host._add_mana_to_pool.assert_called_once_with(
                "A", output.bundle.bundle, snow_source=False, source_ref="q")
            self.assertEqual(host._log.call_args.args[0], "B")
