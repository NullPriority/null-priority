import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.selection.copy_targets import stack_copy_context
from quorune.stack_resolution import (
    _preview_ability_resolution_ordinal, _validate_copy_faces, prepare_resolving_stack_effects,
)
from quorune.trigger_processing import (
    DelayedEventWindow, TriggerProcessingOwner, place_trigger_items, validate_delayed_receipt,
)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.state = NS(cards={}, stack=[], delayed_triggers=[], turn_sequence=1)
        self.host = NS(state=self.state, seats=["A", "B", "C"], _log=Mock(),
                       _next_ref=Mock(side_effect=["D1", "S1"]),
                       _stable_runtime_id=lambda kind, ref: kind + ref)
        self.owner = TriggerProcessingOwner(self.host)
        self.args = dict(controller="A", source_object_id="card", source_logical_object_id="old",
                         label="Wait", event_kind="step.begin", condition={}, stack_template={})

    def test_repair280_receipt_ReceiptTests_window(self):
        for key in ("copied_from_stack", "delayed_trigger_ref", "pending_resolution_ordinal"):
            with self.assertRaises(GameRuleError):
                self.owner.schedule_delayed_trigger(**dict(self.args, stack_template={"context": {key: "S0"}}))
        self.host._next_ref.assert_not_called()
        window = self.owner.delayed_event_window()
        self.owner.schedule_delayed_trigger(**self.args)
        self.assertEqual([], self.owner.matching_delayed_triggers("step.begin", {}, window=window))
        with self.assertRaises(GameRuleError):
            self.owner.matching_delayed_triggers("step.begin", {}, window=DelayedEventWindow(True, ()))
        self.assertTrue(self.state.delayed_triggers[0].active)

    def test_selection(self):
        self.owner.schedule_delayed_trigger(**self.args)
        row, = self.state.delayed_triggers
        window = self.owner.delayed_event_window()
        def select(actor):
            return self.owner.match_simultaneous_delays("step.begin", [{}, {}], window=window,
                                                        choices={row.ref: (actor, 1)})
        with self.assertRaises(GameRuleError):
            select("B")
        self.assertTrue(row.active)
        self.assertEqual([(row, 1)], select("A"))
        self.assertFalse(row.active)
        self.state.delayed_triggers.append(row)
        with self.assertRaises(GameRuleError):
            self.owner.delayed_event_window()

    def copied(self):
        self.owner.schedule_delayed_trigger(**self.args)
        row, = self.owner.matching_delayed_triggers("step.begin", {})
        parent = self.owner.materialize_delayed_trigger(row)
        parent.context["pending_resolution_ordinal"] = ["S1"]
        context = stack_copy_context(parent, {}, {}, permanent_spell=False, characteristics={})
        return StackItem.from_dict(dict(parent.to_dict(), ref="S2", stack_id="stackS2",
                                        controller="B", context=context))

    def test_repair280_receipt_ReceiptTests_source(self):
        item = self.copied()
        with self.assertRaises(GameRuleError):
            place_trigger_items(self.host, [item.to_dict()])
        self.assertEqual([], self.state.stack)
        for kind in ("triggered_ability", "triggered_ability_copy"):
            item.kind = kind
            validate_delayed_receipt(self.state, item)
            for key, value in (("copied_from_stack", "S2"), ("source_logical_object_id", "new"),
                               ("event", "other"), ("delayed_trigger_ref", "missing")):
                original = item.context[key]
                item.context[key] = value
                with self.assertRaises(GameRuleError):
                    prepare_resolving_stack_effects(self.host, item, [])
                item.context[key] = original
        self.assertEqual("B", item.controller)
        self.assertEqual("A", self.state.delayed_triggers[0].controller)

    def test_repair280_receipt_ReceiptTests_ordinal(self):
        item = self.copied()
        self.assertNotIn("pending_resolution_ordinal", item.context)
        item.semantic_key = "ability"
        item.context["targets_revalidated"] = True
        self.state.turn_history = NS(schema_version=1, turn_sequence=1)
        self.host._current_turn_history = lambda kind: [NS(object_incarnation="old", target="ability")] * 2
        for _ in range(2):
            self.assertEqual(3, _preview_ability_resolution_ordinal(self.host, item))
        item.context["copied_from_stack"] = " "
        with self.assertRaises(GameRuleError):
            _preview_ability_resolution_ordinal(self.host, item)

    def test_repair280_receipt_ReceiptTests_faces(self):
        from test_incubate_rules import DefinedTokenFaceTests
        from quorune.defined_token_faces import (
            DEFINED_TOKEN_ACTIVE_FACE_FIELD as active, DEFINED_TOKEN_FACES_FIELD as faces,
            DefinedTransformingToken, defined_token_creation_identity,
        )
        fixture = DefinedTokenFaceTests()
        pair = DefinedTransformingToken(fixture.copied_face(), fixture.copied_face("back"), schema_version=2)
        values = {faces: pair.to_dict(), active: "back"}
        card = NS(active_face="back", annotations=defined_token_creation_identity(values))
        item = NS(context={"copy_permanent_characteristics": values})
        _validate_copy_faces(card, item)
        values[active] = "physical-front"
        with self.assertRaises(GameRuleError):
            _validate_copy_faces(card, item)
        values.clear()
        with self.assertRaises(GameRuleError):
            _validate_copy_faces(card, item)
