"""NP-FX-007 admission boundary. No multiplayer privacy claim until the spell lowers."""

import unittest
from dataclasses import replace

from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


class PrivateSequenceAdmissionTests(unittest.TestCase):
    def test_each_player_hand_entry_cannot_fall_back_to_controller_only(self):
        registry = load_default_capability_registry()

        def compile_entry(text):
            record = replace(query_record(text), type_line="Sorcery", power=None, toughness=None)
            return compile_oracle_card(record, capability_registry=registry)

        control = compile_entry("You may put an artifact card from your hand onto the battlefield.")
        self.assertEqual("exact", control.status, control.material_residuals)
        effect, = control.faces[0].nodes[0].effects
        self.assertEqual("put_card_from_hand", effect["op"])

        for types in ("an artifact", "an artifact, creature, enchantment, or land"):
            with self.subTest(types=types):
                text = f"Each player may put {types} card from their hand onto the battlefield."
                ir = compile_entry(text)
                self.assertEqual("unresolved", ir.status)
                residual, = ir.material_residuals
                self.assertEqual(("spell_effect", text, "spell effect has no exact generic template"),
                                 (residual.kind, residual.text, residual.reason))
                node, = ir.faces[0].nodes
                self.assertEqual((residual.residual_id,), node.residual_ids)
                self.assertFalse(node.lowerable)
                self.assertFalse(node.effects)
