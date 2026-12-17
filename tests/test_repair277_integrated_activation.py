import unittest
from dataclasses import replace
from types import SimpleNamespace as Record
from unittest.mock import patch

from quorune import combat_entry_activations as combat
from quorune.rules.activation.payment_commit import announce_targeted_activation
from quorune.target_source import TARGETING_SOURCE_CONTEXT


class Announcement(unittest.TestCase):
    def setUp(self):
        spec = combat.compile_fixed_ninjutsu(material_line="Ninjutsu {U}",
                                             oracle_line="Ninjutsu {U}", line_index=0)
        ability = replace(spec.to_activated_ability(), builtin_semantic_key="key")
        program = Record(event="activate", active_zone="hand", key="key",
                         provenance={}, handlers=(combat.fixed_ninjutsu_handler_descriptor(spec),))
        self.source = Record(object_id="o", logical_object_id="l", zone="hand", revealed_to=["A"])
        self.host = Record(semantics={"key": program}, seats=["A", "B", "C"],
                           state=Record(stack=[], cards={"o": self.source}))
        self.item = Record(source_object_id="o", semantic_key="key", ref="S1",
                           context={"source_logical_object_id": "l"})
        proposal = Record(semantic_key="key", details={"builtin_context": {TARGETING_SOURCE_CONTEXT: {}}})
        with patch("quorune.rules.activation.commit._activation_stack_item", return_value=self.item):
            announce_targeted_activation(self.host, proposal, self.source, ability, {}, None, None)

    def test_untargeted_disclosure(self):
        self.assertEqual(self.host.state.stack, [self.item])
        self.assertEqual(self.source.revealed_to, self.host.seats)
        self.assertNotIn(combat.FIXED_COMBAT_RETURN_CONTEXT, self.item.context)
        self.item.context[combat.FIXED_COMBAT_RETURN_CONTEXT] = {
            "kind": "player", "target": "B", "defending_player": "B"}
        combat.begin_ninjutsu_reveal(self.host, self.source, self.item)
        combat.cleanup_ninjutsu_reveal(self.host, self.item)
        self.assertEqual(self.source.revealed_to, ["A"])

    def test_invalid_paid_recipient(self):
        self.item.context[combat.FIXED_COMBAT_RETURN_CONTEXT] = {}
        with self.assertRaises(combat.GameRuleError):
            combat.begin_ninjutsu_reveal(self.host, self.source, self.item)
