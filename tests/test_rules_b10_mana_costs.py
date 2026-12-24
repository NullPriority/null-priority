"""Focused B10 conformance tests for CR 106/107/118 mana, cost, and reduction rules."""

from __future__ import annotations

import unittest

from quorune.errors import GameRuleError
from quorune.mana_provenance import add_mana, mana_origin_lots
from quorune.model import PlayerState
from quorune.power_up_model import _symbol_reductions, reduction_vectors
from quorune.printed_mana_cost_model import PrintedSymbol
from quorune.rules.game_numbers import reject_fixed_special_action_x
from quorune.rules.resolving_cast_payments import resolving_price_requires_cast
from quorune.util import normalize_mana_bundle


class RulesB10ManaCostsTests(unittest.TestCase):
    def test_b10_cr118_7e_hybrid_mana_cost_reduction_choices(self):
        # Positive: two-color hybrid reduces by one of either color; monocolored hybrid reduces by color or 2 generic.
        self.assertEqual((("W", 1), ("U", 1)), _symbol_reductions("W/U"))
        self.assertEqual((("B", 1), ("GENERIC", 2)), _symbol_reductions("2/B"))
        vectors = reduction_vectors("{W/U}{2/B}")
        self.assertEqual(4, len(vectors))
        self.assertIn({"GENERIC": 2, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}, [dict(v) for v in vectors])
        self.assertIn({"GENERIC": 0, "W": 0, "U": 1, "B": 1, "R": 0, "G": 0, "C": 0}, [dict(v) for v in vectors])
        # Negative: malformed/unsupported hybrid tokens fail closed.
        for bad in ("W/W", "W/U/R", "3/B", "2/C", "w/u"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _symbol_reductions(bad)

    def test_b10_cr118_7f_phyrexian_mana_cost_reduction_grants_mana_only(self):
        # Positive: Phyrexian symbol reduces by 1 mana of its color(s), never life.
        self.assertEqual((("B", 1),), _symbol_reductions("B/P"))
        self.assertEqual((("G", 1),), _symbol_reductions("G/P"))
        self.assertEqual((("W", 1), ("U", 1)), _symbol_reductions("W/U/P"))
        vectors = reduction_vectors("{B/P}")
        self.assertEqual([{"GENERIC": 0, "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0}], [dict(v) for v in vectors])
        # Interaction: lowercase or malformed Phyrexian token fails closed.
        for bad in ("b/p", "P", "X/P"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _symbol_reductions(bad)

    def test_b10_cr118_7g_snow_mana_cost_reduction_grants_generic_mana(self):
        # Positive: {S} reduces generic mana by 1, never colored mana.
        self.assertEqual((("GENERIC", 1),), _symbol_reductions("S"))
        vectors = reduction_vectors("{S}{S}")
        self.assertEqual([{"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}], [dict(v) for v in vectors])
        # Interaction: combined {S}{1} collapses to 2 generic reduction.
        combined = reduction_vectors("{S}{1}")
        self.assertEqual([{"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}], [dict(v) for v in combined])
        # Negative: unknown snow hybrid fails closed.
        with self.assertRaises(ValueError):
            _symbol_reductions("S/W")

    def test_b10_cr106_5_undefined_mana_type_rejected(self):
        # Positive: standard WUBRGC types normalize cleanly.
        self.assertEqual(
            {"W": 1, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0},
            normalize_mana_bundle({"W": 1, "G": 2}),
        )
        # Negative: undefined mana types fail closed instead of producing phantom mana.
        for bad_type in ("Z", "SNOW", "GENERIC", "S", ""):
            with self.subTest(bad_type=bad_type), self.assertRaises(ValueError):
                normalize_mana_bundle({bad_type: 1})

    def test_b10_cr106_3_mana_provenance_preserves_source_identity(self):
        # Positive: adding mana with a source ref records that source in the pool's provenance lot.
        player = PlayerState("A", "A", life=40)
        add_mana(player, {"G": 1, "C": 1}, source_ref="sol-ring-1", producer_identity=("sol-ring-1", "sol-ring-1@0"))
        self.assertEqual(1, player.mana_pool["G"])
        self.assertEqual(1, player.mana_pool["C"])
        lot, = mana_origin_lots(player)
        self.assertEqual("sol-ring-1", lot.source_ref)
        self.assertEqual(("sol-ring-1", "sol-ring-1@0"), lot.producer_identity)
        # Negative: producer identity without source_ref fails closed.
        with self.assertRaises(ValueError):
            add_mana(player, {"R": 1}, producer_identity=("bad", "bad@0"))

    def test_b10_cr107_3d_fixed_special_action_rejects_x_choice(self):
        # Positive: response without x/x_value is accepted.
        self.assertIsNone(reject_fixed_special_action_x({"action_id": "stage", "pay": "auto"}))
        # Negative: supplying x or x_value to a special action without X fails closed.
        for payload in ({"x": 0}, {"x": 3}, {"x_value": 1}):
            with self.subTest(payload=payload), self.assertRaises(GameRuleError):
                reject_fixed_special_action_x(payload)

    def test_b10_cr107_4e_hybrid_mana_symbols_parse_as_colored_component_symbols(self):
        # Positive: hybrid symbols preserve both component halves including {2/B}.
        wu, = PrintedSymbol.parse_cost("{W/U}")
        two_b, = PrintedSymbol.parse_cost("{2/B}")
        self.assertEqual("W/U", wu.token)
        self.assertEqual("2/B", two_b.token)
        # Negative: malformed hybrid syntax fails closed.
        for bad in ("{W/}", "{/U}", "{W/U"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PrintedSymbol.parse_cost(bad)

    def test_b10_cr118_8c_hidden_zone_quality_additional_cost_exempts_required_cast(self):
        from quorune.rules.reveal_additional_cost import FixedRevealAdditionalCost

        # Positive: option without restricted hidden-zone additional cost still requires cast.
        self.assertTrue(resolving_price_requires_cast({"additional_costs": ()}))
        # Negative: stated subtype reveal additional cost from hand exempts "if able" cast requirement.
        reveal_cost = FixedRevealAdditionalCost(subtype="dragon").to_descriptor()
        self.assertFalse(resolving_price_requires_cast({"additional_costs": (reveal_cost,)}))
        # Interaction: creature-type reveal additional cost also exempts forced cast.
        creature_reveal = FixedRevealAdditionalCost(subtype=None, schema_version=2).to_descriptor()
        self.assertFalse(resolving_price_requires_cast({"additional_costs": (creature_reveal,)}))


if __name__ == "__main__":
    unittest.main()
