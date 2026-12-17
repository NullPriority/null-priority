import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune import mana_ability_runtime as runtime
from quorune.mana import ManaMode
from quorune.mana_activation import pending_mana_ability


class DiscoveryTests(unittest.TestCase):
    def test_pending_before_equivalent_output(self):
        host = NS()
        card = NS(object_id="land", logical_object_id="first")
        abilities = tuple(NS(mana_ability=True, ability_id=name, tap_source=True,
                             mana_cost_options=(), sacrifice_source=False)
                          for name in ("left", "right"))

        def selected():
            return [mode.activation_ability_id for mode in
                    runtime.typed_mana_modes_for_abilities(host, "A", card, abilities)]

        with patch("quorune.semantic_runtime.mana_spending.has_tap_mana_multiplier_program", return_value=False), \
                patch.object(runtime, "has_ordinary_mana_mode_price", return_value=False), \
                patch.object(runtime, "mana_modes_for_ability", return_value=(ManaMode({"G": 1}),)):
            self.assertEqual(selected(), ["left"])
            with pending_mana_ability(host, card, "left"):
                self.assertEqual(selected(), ["right"])
                with pending_mana_ability(host, card, "right"):
                    self.assertEqual(selected(), [])
                    card.logical_object_id = "second"
                    self.assertEqual(selected(), ["left"])
                    card.logical_object_id = "first"
            self.assertEqual(selected(), ["left"])

    def test_sacrificed_provider_cannot_offer_order(self):
        card = NS(object_id="land")
        ability = NS(tap_source=True, sacrifice_source=True)
        host = NS()

        def offer():
            return runtime.land_mana_replacement_choice_schema(host, "A", card, ability)

        with patch("quorune.triggered_mana.tap_mana_source", return_value=card), \
                patch.object(runtime, "tap_mana_replacement_providers", return_value=("other",)), \
                patch.object(runtime, "_current_tap_mana_multipliers", return_value=(("land", 2),)), \
                patch.object(runtime, "mana_modes_for_ability", return_value=(ManaMode({"G": 1}),)), \
                patch.object(runtime, "land_mana_outputs", return_value=({"C": 1}, {"C": 2})) as outputs:
            self.assertIsNone(offer())
            outputs.assert_not_called()
            ability.sacrifice_source = False
            self.assertEqual([option["value"] for option in offer()["options"]], [{"C": 1}, {"C": 2}])
            outputs.assert_called_once_with({"G": 1}, (2,), 1)
