import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune import triggered_mana as mana
from quorune.compiler.linked_exile_activation_nodes import _printed_grant, SourceReferenceSpec
from quorune.errors import GameRuleError
from quorune.trigger_batches import TriggerOccurrence, TriggerBatchError
from quorune.linked_ability_exile_state import resolve_linked_ability_instruction


class Provenance(unittest.TestCase):
    def test_controller(self):
        host = Mock()
        tap = mana.TapManaSource("land", "land:1", "L", frozenset({"land"}), frozenset(), frozenset())
        output = mana.FixedManaMode.from_bundle({"G": 1})
        spec = mana.FixedTriggeredManaSpec("any", "land", output)
        provider = mana._ManaProvider("B", spec, "aura", "R", False, None, None)
        with patch.object(mana, "fixed_mana_providers", return_value=(provider,)):
            self.assertTrue(mana.commit_triggered_mana(host, "A", tap, {"U": 1}))
            self.assertFalse(mana.commit_triggered_mana(host, "A", None, {"U": 1}))
        self.assertEqual("A", host._add_mana_to_pool.call_args.args[0])
        self.assertEqual("B", host._log.call_args.args[0])
        self.assertEqual("A", host._log.call_args.args[3]["recipient"])

    def test_occurrence(self):
        row = dict(stack_id="s", ref="r", label="T", kind="triggered_ability", controller="B")
        trigger = TriggerOccurrence.from_dict(row)
        row["controller"] = "C"
        self.assertEqual("B", trigger.controller)
        for bad in (dict(kind="untriggered_spell"), dict(controller=" B")):
            with self.assertRaises(TriggerBatchError):
                TriggerOccurrence.from_dict({**row, **bad})

    def test_repair277_provenance_Provenance_links(self):
        item = NS(kind="triggered_ability", controller="B", source_object_id="id",
                  context={"source_logical_object_id": "id:1"})
        for phase, pair in (("unknown", "pair"), ("exile", " pair"), ("return", "")):
            with self.assertRaises(GameRuleError):
                resolve_linked_ability_instruction(None, item, dict(phase=phase, binding_id=pair, cards=[]),
                                                   actor="B", reason="test")

    def test_grant(self):
        node = NS(kind="static_ability", exact=False, effects=(), handlers=())
        source = SourceReferenceSpec("back")
        front = SourceReferenceSpec("front")
        node.text = 'Back has "Back has all activated abilities of all creature cards exiled with Front."'
        self.assertIsNone(_printed_grant(node, str, source))
        self.assertEqual((False, 1), _printed_grant(node, str, source, linked_sources=(front,)))
        node.text = node.text.replace("Back has", "Other has", 1)
        self.assertIsNone(_printed_grant(node, str, source, linked_sources=(front,)))
