from dataclasses import dataclass
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.counter_removal import CounterRemovalError, _commit_chosen_counter_transfers
from quorune.replacement.damage_redirection import prevention_in_range, seal_damage_influence
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.semantic_runtime.action_permissions import _opponent_controls_more_lands
from quorune.semantic_runtime.self_entry_counters import (
    ChosenEntryCounterTransferHandler, EntryCounterTransferHandler,
)


@dataclass
class Event:
    payload: dict
    kind: str = "damage"


class Allies(TestCase):
    def setUp(self):
        seats = tuple("abcd")
        cards = {seat: NS(
            controller=seat, zone="battlefield", phased_out=False,
            object_id=seat, ref="ref-" + seat, logical_object_id="id-" + seat,
            counters={"charge": 1},
        ) for seat in seats}
        state = NS(cards=cards, influence_snapshot=InfluenceSnapshot(seats, (1,) * 4),
                   stack=[NS(controller="b", context={"currently_resolving": True},
                             source_object_id="spell", card_object_id="spell")])
        self.host = NS(active_seats=seats, state=state, _effective_type_parts=lambda card: (("artifact",),))

    def operation(self, handler):
        descriptor = dict(handler_id=handler.handler_id, event=handler.event, schema_version=1)
        subject = NS(destination="battlefield", origin="hand", destination_controller="a", object_ref="entry")
        effects = handler.subject_replacement_effects(
            descriptor, subject=subject, component_id="one", host=self.host,
        )
        return effects[0].operations[0]

    def test_both_entry_inventories(self):
        self.host.state.cards["d"].counters = None
        for handler in (EntryCounterTransferHandler(), ChosenEntryCounterTransferHandler()):
            operation = self.operation(handler)
            self.assertEqual(tuple(row.object_id for row in operation.removals), ("a", "b"))
            self.assertEqual(type(operation).from_dict(operation.to_dict()), operation)

    def test_chooser_and_cause_rechecked(self):
        operation = self.operation(ChosenEntryCounterTransferHandler())
        event = NS(entry_scope=None)
        self.assertEqual(operation.eligible_refs(event), ("ref-a", "ref-b"))
        for ref in ("ref-c", "ref-d"):
            with self.assertRaises(ValueError):
                operation.select(event, [ref])
        selected = operation.select(event, ["ref-b"])
        self.host.state.stack[0].controller = "d"
        with self.assertRaisesRegex(CounterRemovalError, "influence"):
            _commit_chosen_counter_transfers(self.host, (selected,))
        self.assertEqual(self.host.state.cards["b"].counters, {"charge": 1})

    def test_land_permission(self):
        cards = self.host.state.cards
        cards["a"].phased_out = cards["b"].phased_out = cards["d"].phased_out = True
        seen = []
        self.host._public_object_query_result = lambda card: seen.append(card.controller)
        with patch("quorune.semantic_runtime.action_permissions.object_matches_query", return_value=True):
            self.assertFalse(_opponent_controls_more_lands(self.host, "a"))
            self.assertEqual(seen, [])
            cards["d"].phased_out = False
            self.assertTrue(_opponent_controls_more_lands(self.host, "a"))
            self.assertEqual(seen, ["d"])

    def test_prevention_recipient_rechecked(self):
        state = self.host.state
        from quorune.replacement.operations import PreventAmount
        effect = NS(effect_id="prevention.shield:one", source_id="prevention:one", controller="a",
                    conditions={"target": {}}, planar_origin=False,
                    operations=(PreventAmount(1),), decline_operations=())
        state.damage_prevention_shields = [effect]
        event = seal_damage_influence(state, Event(dict(
            combat=True, source_controller="c", target_kind="player", target="b",
        )))
        self.assertTrue(prevention_in_range(event, effect))
        self.assertFalse(prevention_in_range(Event(dict(event.payload, target="c")), effect))
        effect.conditions = {}
        self.assertFalse(prevention_in_range(event, effect))

    def test_frozen_outcomes(self):
        from quorune.state_based_execution import OutcomeRoster
        self.host.state.turn_order = tuple("abcd")
        self.host.active_seats = tuple("acd")
        roster = OutcomeRoster.current(self.host)
        self.assertEqual(roster.resolve(wins=("a",)).losses, ("d",))
        self.assertEqual(roster.resolve(draw_controllers=("a",)).draws, ("a", "d"))
        self.assertEqual(roster.resolve(draw_controllers=("a", "c")).draws, ("a", "c", "d"))

    def test_causal_scope(self):
        from quorune.rules.influence_snapshot import EffectOrigin
        state = self.host.state
        ring = state.influence_snapshot
        self.assertEqual(ring.participants("a", tuple("acd"), EffectOrigin.RESTART), tuple("acd"))
        state.influence_snapshot = InfluenceSnapshot(ring.seats, ring.radii, planechase=True)
        state.stack.clear()
        self.assertEqual(state.influence_snapshot.scope("a", EffectOrigin.PLANAR), ring.seats)
        self.assertEqual(self.operation(EntryCounterTransferHandler()).amount, 3)

    def test_delegated_target(self):
        from quorune.rules.influence import ChoiceKind, InfluenceChoice
        state = self.host.state
        choice = InfluenceChoice("a", "b", ChoiceKind.TARGET_OBJECT)
        for seat in "abcd":
            self.assertEqual(choice.authorize(state.influence_snapshot, state.cards[seat]), seat in "ab")
