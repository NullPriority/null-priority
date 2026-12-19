"""CR 613.7c. Placement refreshes exactly one kind on the current object."""
from types import SimpleNamespace
import unittest

from test_layer_boundaries import effect
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.counter_state import (
    CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes,
)
from quorune.model import CardInstance
from quorune.zone_object_state import reset_card_after_zone_change


class KeywordTimestampTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance("bird", "B", "bird", "Bird", "p1", "p1", "battlefield",
                                 zone_timestamp=1)
        self.state = SimpleNamespace(cards={"bird": self.card}, timestamp_sequence=1,
                                     keyword_counter_timestamp_version=1)

    def plan(self, *changes):
        return plan_counter_changes(self, [
            CounterChange("permanent", "bird", name, amount, "battlefield", self.card.logical_object_id)
            for name, amount in changes
        ])

    def change(self, *changes):
        commit_counter_changes(self, self.plan(*changes))

    def test_refresh_one_kind_across_loss_and_checkpoint(self):
        self.change(("flying", 1), ("reach", 1))
        self.state.timestamp_sequence = 4
        losses = tuple(effect("loss-" + name, "6", 4, "remove_ability", name)
                       for name in ("Flying", "Reach"))

        def keywords(card):
            return evaluate_card_characteristics(
                card, {"name": "Bird", "type_line": "Creature — Bird"},
                runtime_effects=losses,
            )["keywords"]

        self.assertEqual([], keywords(self.card))
        self.change(("flying", 2), ("flying", -1))
        self.assertEqual({"flying": 5, "reach": 3}, self.card.keyword_counter_timestamps)
        self.change(("flying", -1))
        self.assertEqual(5, self.state.timestamp_sequence)
        restored = CardInstance.from_dict(self.card.to_dict())
        self.assertEqual(["Flying"], keywords(restored))
        self.change(("flying", -1))
        self.assertEqual({"reach": 3}, self.card.keyword_counter_timestamps)
        reset_card_after_zone_change(restored, destination="graveyard", stack_to_battlefield=False)
        self.assertNotIn("keyword_counter_timestamps", restored.to_dict())

    def test_checkpoint_version_and_clock(self):
        from quorune.model import GameConfig, GameState
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        self.change(("flying", 1))
        state = GameState(game_id="counter-clock", config=GameConfig(), players={}, cards=self.state.cards,
                          deck_names={}, commander_oracle_ids={}, turn_order=[], current_turn=None,
                          last_normal_turn_player=None, timestamp_sequence=2)
        wire = state.to_dict()
        key = "keyword_counter_timestamp_version"
        self.assertEqual(wire, GameState.from_dict(wire).to_dict())
        manifest = {"format": format_state_versions(state)}
        validate_state_versions(manifest, state)
        with self.assertRaises(ValueError):
            GameState.from_dict({**wire, "timestamp_sequence": 1})
        wire.pop(key)
        with self.assertRaises(ValueError):
            GameState.from_dict(wire)
        wire["cards"]["bird"].pop("keyword_counter_timestamps")
        legacy = GameState.from_dict(wire)
        self.assertEqual(wire, legacy.to_dict())
        with self.assertRaises(ValueError):
            validate_state_versions(manifest, legacy)
        with self.assertRaises(ValueError):
            GameState.from_dict({**wire, key: True})

    def test_stale_batch_and_legacy_clock(self):
        stale = self.plan(("flying", 1), ("reach", 1))
        self.change(("reach", 1))
        before = self.card.to_dict()
        with self.assertRaises(CounterStateError):
            commit_counter_changes(self, stale)
        self.assertEqual(before, self.card.to_dict())
        self.assertEqual(2, self.state.timestamp_sequence)
        self.setUp()
        self.state.keyword_counter_timestamp_version = None
        self.change(("flying", 1))
        self.assertNotIn("keyword_counter_timestamps", self.card.to_dict())
        self.assertEqual(1, self.state.timestamp_sequence)
