import unittest
from dataclasses import replace

from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effects import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
    ContinuousObjectIdentity, ContinuousOperation, Layer, order_continuous_effects,
)
from quorune.model import CardInstance


class CounterLayers(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("c", "r", "o", "Stone", "p1", "p1", "battlefield")
        self.base = dict(name="Stone", type_line="Artifact", colors=["G"], keywords=[])

    def pair(self):
        own = ContinuousEffect("z-static", "c", Layer.COLOR, "5", 7,
                               (ContinuousOperation("set_colors", ("R",)),),
                               origin=ContinuousEffectOrigin.STATIC_ABILITY)
        setter = ContinuousEffect("a-set", "spell", Layer.COLOR, "5", 7,
                                  (ContinuousOperation("set_colors", ("U",)),),
                                  origin=ContinuousEffectOrigin.RESOLUTION,
                                  duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                                  locked_objects=(ContinuousObjectIdentity("c", self.card.logical_object_id),))
        return own, setter

    def test_simultaneous_refresh(self):
        own, setter = self.pair()
        for effects, color in (((setter, own), "U"), ((own,), "R"), ((), "G"),
                               ((own, setter), "U"), ((replace(own, timestamp=8), setter), "R")):
            view = evaluate_card_characteristics(self.card, self.base, runtime_effects=effects)
            self.assertEqual(view["colors"], [color])
            self.assertEqual(self.base["colors"], ["G"])

    def test_unrelated_and_dependent_setters(self):
        own, setter = self.pair()
        for first in (replace(own, source_id="other"), replace(own, depends_on=("a-set",))):
            ordered, cycles = order_continuous_effects((first, setter))
            self.assertEqual(ordered, [setter, first])
            self.assertFalse(cycles)

    def test_off_field_variant_refresh(self):
        self.card.zone = "graveyard"
        name = "hexproof from red"
        self.card.counters[name] = 2
        self.card.keyword_counter_timestamps[name] = 4
        view = evaluate_card_characteristics(self.card, self.base)
        self.assertEqual([word.casefold() for word in view["keywords"]], [name])
        self.card.counters.clear()
        self.card.keyword_counter_timestamps.clear()
        self.assertEqual(evaluate_card_characteristics(self.card, self.base)["keywords"], [])

    def test_interleaved_last_placement_and_stale_clock(self):
        from types import SimpleNamespace
        from quorune.counter_state import (
            CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes,
        )

        self.state = SimpleNamespace(cards={"c": self.card}, timestamp_sequence=1,
                                     keyword_counter_timestamp_version=1)
        def plan():
            return plan_counter_changes(self, [
                CounterChange("permanent", "c", name, amount, "battlefield", self.card.logical_object_id)
                for name, amount in (("flying", 1), ("reach", 1), ("flying", 1), ("reach", -1),
                                     ("haste", 1), ("flying", 1))
            ])

        commit_counter_changes(self, plan())
        self.assertEqual(self.card.keyword_counter_timestamps, {"haste": 2, "flying": 3})
        self.assertEqual(self.card.counters, {"flying": 3, "haste": 1})
        pending = plan()
        self.state.timestamp_sequence = 2
        with self.assertRaises(CounterStateError):
            commit_counter_changes(self, pending)
        self.assertEqual(self.card.counters, {"flying": 3, "haste": 1})
        self.assertEqual(self.state.timestamp_sequence, 2)
