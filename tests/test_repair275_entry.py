import unittest
from types import SimpleNamespace as NS

from quorune.semantic_choices.model import SemanticChoiceError, SemanticChoiceContinuation, SemanticChoiceFrame
from quorune.semantic_choices.manifest import ManifestChoiceHandler
from quorune.semantic_choices.token_and_copy import FabricateChoiceHandler


class EntryTests(unittest.TestCase):
    def test_dread_snapshot(self):
        handler = ManifestChoiceHandler()
        query = NS(library_refs=lambda *a, **kw: ("a", "b"),
                   object=lambda ref, **kw: NS(ref=ref, logical_object_id=ref+"@0", printed_name=ref))
        context = NS(query=query, actor="A", stack_ref="S", stack_label="Manifest dread")
        prep = handler.prepare(dict(op="manifest_card", player="A", mode="dread"), context)
        effect = prep.continuation_effect
        def finish(**changes):
            return handler.complete(NS(effect={**effect, **changes}, note=""), {"card": "a"}, query)
        self.assertEqual(["battlefield", "graveyard"], [i.destination for i in finish().intents])
        for changes in (dict(mode="top"), dict(player="B"),
                        dict(_looked_refs=("a",), _looked_incarnations=("a@0",))):
            with self.assertRaises(SemanticChoiceError):
                finish(**changes)

    def test_separate_fabricate(self):
        handler = FabricateChoiceHandler()
        query = NS(object=lambda *a, **kw: NS(logical_object_id="c@0"))
        def finish(stack, choice, **changes):
            ctx = NS(actor="A", stack_ref=stack, stack_label="Fabricate", query=query,
                     source_ref="C", source_logical_object_id="c@0")
            effect = handler.prepare({"amount": 1}, ctx).continuation_effect
            pending = SemanticChoiceContinuation(handler.handler_id, 1, stack,
                {**effect, **changes}, (), None, "", SemanticChoiceFrame("program", 1, stack, 0, "A"))
            return handler.complete(SemanticChoiceContinuation.from_dict(pending.to_dict()),
                                    {"choice": choice}, query).intents[0]
        self.assertEqual(1, finish("printed", "counter").amount)
        self.assertEqual("Servo", finish("granted", "token").name)
        for changes in (dict(amount=True), dict(_choice_actor="B"), dict(_legal_values=("foreign",))):
            with self.assertRaises(SemanticChoiceError):
                finish("granted", "foreign" if "_legal_values" in changes else "token", **changes)

    def test_redundant_read_ahead(self):
        from quorune.read_ahead import read_ahead_entry_handler_descriptor
        from quorune.semantic_runtime.entry_choices import ReadAheadEntryChoiceHandler, SemanticNodeError
        from quorune.semantic_runtime.zone_replacement_inputs import intrinsic_subject_replacement_effects
        def printed(chapters):
            return intrinsic_subject_replacement_effects(
                ReadAheadEntryChoiceHandler(), read_ahead_entry_handler_descriptor(chapters),
                subject=NS(granted_read_ahead_chapters=(1, 2, 3)), component_id="printed",
                host=None, simultaneous_departures=(), fallback=None)
        self.assertEqual((), printed((1, 2, 3)))
        with self.assertRaises(SemanticNodeError):
            printed((1, 2))
