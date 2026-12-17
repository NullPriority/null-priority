import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune import cascade, stack_resolution
from quorune.event_counter_reference import (
    EVENT_COUNTER_OBJECT, EVENT_COUNTER_CONTEXT, EVENT_ENTRY_OBJECT,
    resolve_sealed_event_object_value,
)


class ResolutionTests(unittest.TestCase):
    def test_parent_ownership(self):
        parent = NS(ref="S1")
        state = NS(stack=[parent], pending_decision=None)
        host = NS(state=state)
        parent.controller = "P2"
        parent.context = {}
        window = cascade.CascadeWindow("P2", "S1", (), None)
        host._finish_one_shot_exile_cast_resolution = Mock()
        with patch.object(cascade, "_cascade_source_mana_value", return_value=4):
            cascade._finish_window(host, parent, window)
            host._finish_one_shot_exile_cast_resolution.assert_called_once()
            for parent.controller, state.stack in [
                ("P3", [parent]), ("P2", [parent, NS(ref="S2")]), ("P2", []),
            ]:
                with self.assertRaises(cascade.GameRuleError):
                    cascade._finish_window(host, parent, window)
            host._finish_one_shot_exile_cast_resolution.assert_called_once()

    def test_exile_alias(self):
        identity = cascade.ExiledObjectIdentity
        first = identity("a", "R1", "i1")
        cascade.CascadeWindow("P1", "S1", (first,), first)
        for other in (identity("a", "R2", "i2"), identity("b", "R1", "i3")):
            with self.assertRaises(cascade.GameRuleError):
                cascade.CascadeWindow("P1", "S1", (first, other), other)

    def test_terminal_receipt(self):
        item = NS(ref="S1")
        host = Mock()
        for host.state.stack in ([], [NS(ref="S1")], [item, item]):
            with self.assertRaises(stack_resolution.StateInvariantError):
                stack_resolution.complete_stack_resolution(
                    host, item=item, destination=None, prepared_replacement=None,
                )
        host._dispatch_semantic_event.assert_not_called()
        host.semantics.programs_for_event.return_value = ("observer",)
        host._semantic_event_sources.return_value = ()
        stack_resolution.ResolutionCompleted("S1", "trigger", "P2").dispatch(host)
        host._dispatch_semantic_event.assert_called_once_with(
            "stack.resolved", {"stack_ref": "S1", "stack_kind": "trigger", "player": "P2"},
            sources=(),
        )

    def test_original_recipient(self):
        card = NS(ref="R1", zone="battlefield", phased_out=False,
                  logical_object_id="old", types=("artifact",), colors=("R", "U"))
        cards = {"a": card}
        host = NS(state=NS(cards=cards))
        item = NS(context={"card": "R1", "card_object_identity": "old",
                           EVENT_COUNTER_CONTEXT: {"reference": "R1", "logical_object_id": "old"}})
        for field in (EVENT_COUNTER_OBJECT, EVENT_ENTRY_OBJECT):
            for card.zone, card.phased_out, card.logical_object_id, expected in [
                ("battlefield", False, "old", "R1"), ("hand", False, "old", None),
                ("battlefield", True, "old", None), ("battlefield", False, "new", None),
            ]:
                self.assertEqual(resolve_sealed_event_object_value(host, item, field), (True, expected))
            cards["b"] = NS(ref="R1")
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                resolve_sealed_event_object_value(host, item, field)
            del cards["b"]

    def test_resolving_controller_orders(self):
        from quorune.semantic_choices.simultaneous_movement import IndividualAction, order_individual_actions

        item = NS(ref="S1", controller="P3", context={"currently_resolving": True})
        host = NS(state=NS(stack=[item]), apnap_order=lambda: ("P1", "P2", "P3"))
        player = IndividualAction("P1")
        permanent = IndividualAction("P1", "R1")
        second, third = IndividualAction("P2"), IndividualAction("P3")
        actions = (third, player, second, permanent)
        def order(actor, ties):
            return order_individual_actions(host, actions, stack_ref="S1", chooser=actor, ordered_ties=ties)
        self.assertEqual(order("P3", (permanent, player)), (permanent, player, second, third))
        for actor, ties in (("P1", (player, permanent)), ("P3", (player, player))):
            with self.assertRaises(cascade.GameRuleError):
                order(actor, ties)

    def test_characteristics_and_scope(self):
        from dataclasses import replace
        from quorune.object_query import ObjectQueryResult, ObjectQuerySpec, ObjectDescription, object_matches_query

        row = ObjectQueryResult("a", "R1", "Example", "P2", "P1", "battlefield",
                                types=("artifact", "creature"), colors=("R", "U"))
        spec = ObjectDescription(ObjectQuerySpec(types_any=("artifact",), colors_any=("R",)))
        self.assertTrue(object_matches_query(row, spec))
        self.assertFalse(object_matches_query(replace(row, colors=("U",)), spec))
        self.assertFalse(object_matches_query(replace(row, zone="graveyard"), spec))

    def test_source_blink(self):
        from quorune.conditional_exile_model import conditional_source_remains
        from quorune.continuous_effect_model import ContinuousObjectIdentity

        source = ContinuousObjectIdentity("a", "first")
        card = NS(zone="battlefield", logical_object_id="first", phased_out=True)
        self.assertTrue(conditional_source_remains(source, {"a": card}))
        card.logical_object_id = "second"
        self.assertFalse(conditional_source_remains(source, {"a": card}))
