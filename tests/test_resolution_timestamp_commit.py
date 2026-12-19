"""CR 613.7b admission and timestamp consistency for resolution components."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.continuous_effect_model import ContinuousEffectError, ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ContinuousEffectStateError, ResolutionContinuousComponent, ResolutionEffectSource,
    create_resolution_continuous_effect, create_resolution_continuous_effect_components,
)
from quorune.model import CardInstance
from quorune.zone_transitions import ZoneTransitionOwner


class ResolutionTimestampTests(unittest.TestCase):
    def setUp(self):
        self.card = CardInstance(
            object_id="card", ref="C", oracle_id="id", printed_name="Host",
            zone="battlefield", controller="B", owner="A", zone_timestamp=3,
        )
        self.state = SimpleNamespace(continuous_effects=[], timestamp_sequence=10, cards={self.card.object_id: self.card})
        self.refs = []

        def allocate(prefix):
            self.refs.append(prefix)
            return f"{prefix}{len(self.refs)}"

        self.host = SimpleNamespace(state=self.state, _next_ref=allocate)
        self.host._next_zone_timestamp = ZoneTransitionOwner(self.host).next_timestamp
        self.source = ResolutionEffectSource("stack")
        self.color = ResolutionContinuousComponent(Layer.COLOR, "5", (ContinuousOperation("set_colors", ["R"]),))
        self.types = ResolutionContinuousComponent(Layer.TYPE, "4", (ContinuousOperation("add_types", ["artifact"]),))

    def one(self, *, targets=None, operations=None):
        return create_resolution_continuous_effect(
            self.host, source=self.source, targets=(self.card,) if targets is None else targets,
            layer=Layer.COLOR, sublayer="5", operations=self.color.operations if operations is None else operations,
        )

    def batch(self, *components):
        return create_resolution_continuous_effect_components(
            self.host, source=self.source, targets=(self.card,), components=components,
        )

    def test_invalid_shapes_and_recipient_sets_leave_both_allocators_untouched(self):
        self.assertIsNone(self.one(targets=()))
        for invalid in ((), self.types.operations):
            with self.assertRaises(ContinuousEffectError):
                self.one(operations=invalid)
        with self.assertRaises(ContinuousEffectError):
            self.one(targets=(self.card, self.card))
        with self.assertRaises(ContinuousEffectStateError):
            self.batch(self.color, self.color)
        with self.assertRaises(ContinuousEffectStateError):
            self.batch()
        self.assertEqual((10, [], []), (self.state.timestamp_sequence, self.refs, self.state.continuous_effects))

    def test_keyword_projection_failure_never_consumes_a_ref_or_timestamp(self):
        def reject(host, targets, effects):
            self.assertIs(host, self.host)
            self.assertEqual((self.card,), tuple(targets))
            self.assertEqual({11}, {effect.timestamp for effect in effects})
            self.assertEqual(10, host.state.timestamp_sequence)
            raise ValueError("projection rejected")

        with patch("quorune.continuous_effect_state.prepare_resolution_keyword_exclusions", side_effect=reject):
            with self.assertRaisesRegex(ValueError, "projection rejected"):
                self.one()
            with self.assertRaisesRegex(ValueError, "projection rejected"):
                self.batch(self.types, self.color)
        self.assertEqual((10, [], []), (self.state.timestamp_sequence, self.refs, self.state.continuous_effects))

    def test_single_and_numbered_ids_and_shared_timestamp_survive_serialization(self):
        single = self.one()
        numbered, = self.batch(self.color)
        first, second = self.batch(self.color, self.types)
        self.assertEqual([single, numbered, first, second], self.state.continuous_effects)
        self.assertEqual([("CE1", 11), ("CE2:1", 12), ("CE3:1", 13), ("CE3:2", 13)],
                         [(row.effect_id, row.timestamp) for row in self.state.continuous_effects])
        self.assertEqual(13, self.state.timestamp_sequence)
        self.assertEqual(["CE"] * 3, self.refs)
        for row in self.state.continuous_effects:
            self.assertEqual(row, type(row).from_dict(row.to_dict()))

    def test_malformed_clocks_and_reused_identity_do_not_advance_the_journal(self):
        for clock in (-1, True, None):
            self.state.timestamp_sequence = clock
            with self.assertRaises(ContinuousEffectStateError):
                self.one()
            with self.assertRaises(ContinuousEffectStateError):
                self.batch(self.types)
            self.assertEqual((clock, [], []), (self.state.timestamp_sequence, self.refs, self.state.continuous_effects))
        self.state.timestamp_sequence = 10
        first = self.one()
        self.host._next_ref = lambda prefix: first.effect_id
        with self.assertRaises(ContinuousEffectStateError):
            self.one()
        self.assertEqual((11, [first]), (self.state.timestamp_sequence, self.state.continuous_effects))
