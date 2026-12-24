from types import SimpleNamespace as Row
import unittest

from quorune.connive import ConnivingObject, FixedConniveSpec, connive_effect
from quorune.semantic_choices.connive import FixedConniveChoiceHandler, subject_groups, next_subject
from quorune.semantic_choices.model import SemanticChoiceError


class RepairTests(unittest.TestCase):
    def test_apnap(self):
        x = ConnivingObject("x", "x@1", "x", "B")
        y = ConnivingObject("y", "y@1", "y", "C")
        lookup = lambda row: None
        groups = subject_groups("ABC", (y, x), lookup)
        self.assertEqual(x, next_subject(groups, "B", ["x"]))
        with self.assertRaises(SemanticChoiceError):
            next_subject(groups, "C", ["y"])
        with self.assertRaises(SemanticChoiceError):
            subject_groups("ACBC", (y, x), lookup)

    def test_repair277_connive_RepairTests_discard(self):
        handler = FixedConniveChoiceHandler()
        effect = dict(connive_effect(FixedConniveSpec(), card="x", player="B"),
                      _connive_stage="discard",
                      _conniver=ConnivingObject("x", "x@1", "x", "B").to_dict())
        rows = [Row(ref=k, object_id=k, logical_object_id=k+"@1", owner="B",
                    types=("land",), printed_name=k) for k in ("a", "b")]
        query = Row(objects=lambda **kw: rows, object=lambda ref, **kw: rows[0],
                    active_seats=("A", "B"))
        context = Row(actor="B", query=query, stack_label="label", stack_ref="stack")
        saved = Row(effect=handler.prepare(effect, context).continuation_effect)
        result = handler.complete(saved, {"cards": ["a"]}, query)
        self.assertEqual("B", result.intents[0].actor)
        rows[1].logical_object_id = "b@2"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(saved, {"cards": ["a"]}, query)

    def test_dread(self):
        from quorune.semantic_choices.counter_coordination import _continue_completed_choice_resolution
        from quorune.semantic_choices.preparation_coordination import _finish_preparation
        from quorune.semantic_choices.model import AutoContinue, SemanticChoiceCompletion

        calls = []
        host = Row(state=Row(stack=[Row(ref="s")]),
                   _dispatch_semantic_event=lambda event, data: calls.append((event, data)),
                   _continue_resolution=lambda **kw: calls.append("resume"))
        continuation = Row(effect={"op": "manifest_card", "mode": "dread", "player": "B"},
                           stack_ref="s", remaining=(), destination=None, note="",
                           semantic_frame=Row(instruction_pointer=0))
        for automatic, mode in ((True, "dread"), (False, "dread"), (True, "top")):
            calls.clear()
            continuation.effect["mode"] = mode
            if automatic:
                _finish_preparation(host, continuation=continuation, actor="B",
                                    preparation=Row(auto_continue=AutoContinue("finished")),
                                    committed_results={})
            else:
                _continue_completed_choice_resolution(host, continuation, SemanticChoiceCompletion())
            expected = [("player.manifests_dread", {"player": "B"})] if mode == "dread" else []
            self.assertEqual([*expected, "resume"], calls)
