from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from test_closure273_join_mana import Host
from quorune.effect_runtime.state_and_permissions import _apply_mana
from quorune.mana import ManaMode
from quorune.mana_ability_runtime import _independent_land_mana_types, land_mana_outputs
from quorune.mana_provenance import ManaProvenanceError, mana_origin_lots, transfer_unspent_mana
from quorune.mana_restrictions import spell_mana_spend_context
from quorune.semantic_runtime.context import SemanticSourceContext


class ManaTests(TestCase):
    def setUp(self):
        self.host = Host()
        self.host.active_seats = tuple("ABC")
        self.host._mana_source_is_snow = lambda ref: False
        self.item = SimpleNamespace(ref="private-stack", kind="triggered_ability",
                                    context={"source_logical_object_id": "old"}, source_object_id="id")
        self.host.state.stack = [self.item]
        self.player = self.host.state.players["B"]

    def resolve(self, logical="old", **kwargs):
        source = SemanticSourceContext("private-stack", "id", logical, "private-card")
        return _apply_mana(self.host, dict(player="B", color="G", source="private-card",
                                           _runtime_source=source.to_dict(), **kwargs),
                           actor="A", operation="mana", reason="resolution")

    def test_spell_and_departed_source(self):
        self.item.kind = "spell_copy"
        with self.assertRaises(ManaProvenanceError):
            self.host._add_mana_to_pool("B", {"G": 1}, source_ref=self.item.ref,
                                        producer_identity=("id", "old"))
        self.resolve()
        self.host.state.stack.clear()
        self.resolve()
        spell, departed = mana_origin_lots(self.player)
        self.assertEqual(("private-stack", None), (spell.source_ref, spell.producer_identity))
        self.assertEqual(("private-card", ("id", "old")), (departed.source_ref, departed.producer_identity))

    def test_transfer_and_spend(self):
        with self.assertRaises(ManaProvenanceError):
            self.resolve("new")
        self.host._log.assert_not_called()
        bundle, = land_mana_outputs({"G": 1}, (3,), 0)
        self.resolve(amount=bundle["G"], spend_restriction="legendary_spell_uncounterable")
        self.player.stats["reversible_mana_activations"] = []
        transfer_unspent_mana(self.player, self.player)
        self.assertNotIn("reversible_mana_activations", self.player.stats)
        recipient = self.host.state.players["C"]
        self.assertEqual({"G": 3}, transfer_unspent_mana(self.player, recipient))
        self.assertFalse(mana_origin_lots(self.player))
        with self.assertRaises(ManaProvenanceError):
            self.host._apply_mana_spend("C", {"G": 1}, spell_mana_spend_context("Instant"))
        context = spell_mana_spend_context("Legendary Creature")
        for amount in (1, 2):
            lot, = mana_origin_lots(recipient)
            self.assertEqual(("id", "old"), lot.producer_identity)
            self.host._apply_mana_spend("C", {"G": amount}, context)
            self.assertTrue(recipient.stats.pop("next_spell_uncounterable"))
        self.assertEqual({"bundle": {"G": 2}}, self.host._log.call_args.args[3])
        self.assertNotIn("private", repr(self.host._log.call_args_list))
        self.assertFalse(mana_origin_lots(recipient))

    def test_doubling_potential(self):
        with patch("quorune.mana_ability_runtime.public_quantity_output", return_value=None), patch(
            "quorune.mana_ability_runtime.mana_modes_for_ability", return_value=(ManaMode({}, double_unspent=True),)
        ):
            def potential(count):
                return _independent_land_mana_types(self.host, "B", None, None, legacy=False,
                                                    production=((2,), count))

            self.assertEqual(set(), potential(1))
            self.host._add_mana_to_pool("B", {"G": 1, "U": 2}, restriction="creature_spell_only")
            self.assertEqual({"G", "U"}, potential(0))
            self.assertEqual({"C"}, potential(1))
            self.assertEqual(3, sum(self.player.mana_pool.values()))
