import unittest
from types import SimpleNamespace as NS

from quorune.counter_state import CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes
from quorune.model import CardInstance, PlayerState
from quorune.rules import counter_threshold_reset as reset, name_stickers as slots
from quorune.rules.departure_counter_transfer import departure_counter_effect
from quorune.semantic_choices.departure_counter_transfer import DepartureCounterTransferHandler, SemanticChoiceError


class StatusTests(unittest.TestCase):
    def test_repair281_status_StatusTests_removal(self):
        card = CardInstance("A", "target", "o", "Stone", "A", "A", "battlefield")
        self.state = NS(cards={"A": card}, players={"A": PlayerState("A", "Alice")},
                        timestamp_sequence=1, keyword_counter_timestamp_version=2)
        name = "hexproof from red"
        card.counters[name] = 1
        card.keyword_counter_timestamps[name] = 2
        plan = plan_counter_changes(self, [CounterChange("permanent", "A", name, -1)])
        with self.assertRaises(CounterStateError):
            commit_counter_changes(self, plan)
        self.assertEqual(card.counters[name], 1)
        self.state.timestamp_sequence = 2
        commit_counter_changes(self, plan)
        self.assertNotIn(name, card.keyword_counter_timestamps)
        self.assertEqual(self.state.timestamp_sequence, 2)

    def test_repair281_status_StatusTests_reset(self):
        program = NS(event=reset.COUNTER_TRANSITION_EVENT, active_zone="battlefield",
                     ability_id="trigger:1", target_schema=None, cost_schema=None, handlers=[],
                     trigger_limit=None, coverage=[reset.CURRENT_ABILITY_FRAGMENT_COVERAGE],
                     event_condition=reset.hour_threshold_condition(), effects=reset.hour_threshold_effects())
        self.assertEqual(reset.counter_threshold_runtime_dependencies(program, None), reset.DEPENDENCIES)
        for key, bad in (("schema_version", 2.0), ("include_hand", 1)):
            program.effects = reset.hour_threshold_effects()
            program.effects[0]["recycling"][key] = bad
            with self.assertRaises(ValueError):
                reset.counter_threshold_runtime_dependencies(program, None)

    def test_repair281_status_StatusTests_departure(self):
        effect = dict(departure_counter_effect(), player="A", card="gone", counters={"charge": 2})
        context = NS(actor="A", stack_controller="A",
                     query=NS(active_seats=["A"], object=lambda ref, zones: None))
        handler = DepartureCounterTransferHandler()
        self.assertFalse(handler.prepare(effect, context).preparation_intents)
        for bad in (dict(effect, op="move"), dict(effect, counters={})):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(bad, context)

    def test_inventory(self):
        sheet = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"
        owner = PlayerState("A", "Alice")
        owner.stats[slots.ACCESS] = slots.limited_registration(opened=[sheet], chosen=[sheet])
        card = CardInstance("A", "target", "o", "Stone", "A", "B", "battlefield")
        state = NS(cards={"A": card}, players={"A": owner})
        marker = next(m for m in slots.sheet_slots(sheet)
                      if isinstance(m, slots.Marker) and m.kind is slots.MarkerKind.ABILITY
                      and slots.printed_grants(m))
        self.assertFalse(slots.placement_choices(state, "B", card))
        self.assertNotIn(marker, slots.placement_choices(state, "A", card))
        owner.counters["ticket"] = marker.tickets
        self.assertIn(marker, slots.placement_choices(state, "A", card))
        card.annotations[slots.PLACEMENTS] = [slots.MarkerPlacement(marker, 2).to_dict()]
        self.assertNotIn(marker, slots.placement_choices(state, "A", card))
        self.assertTrue(slots.stickered(card, sticker=marker, timestamp=2))
        self.assertFalse(slots.stickered(card, sticker=marker, timestamp=1))
        self.assertEqual(slots.printed_markers(card)[0]["abilities"], list(slots.printed_grants(marker)))
        card.annotations.clear()
        self.assertFalse(slots.stickered(card))
        self.assertFalse(slots.printed_markers(card))
