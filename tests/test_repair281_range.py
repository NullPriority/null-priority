from types import SimpleNamespace
from unittest import TestCase

from quorune.model import GameState
from quorune.record_state_provenance import (
    format_configuration, format_state_versions, validate_initial_configuration,
)
from quorune.rules.influence import ChoiceKind, InfluenceChoice, eligible_choosers
from quorune.rules.influence_snapshot import (
    EffectCause, EffectOrigin, InfluenceError, InfluenceSnapshot, influence_snapshot,
)
from tests import test_repair274_integrated_turn as fixtures


class RangeTests(TestCase):
    ring = InfluenceSnapshot(tuple("ABCDE"), (1,) * 5, planechase=True)

    def test_repair281_range_RangeTests_boundary(self):
        fixture = fixtures.RuntimeRange()
        host = fixture.start()
        saved_ref = host.next_reference
        host.state.players["B"].in_game = False
        previous = host.state.to_dict()
        fixture.advance(host)
        current = host.state.to_dict()
        stale = dict(current, influence_seats=previous["influence_seats"])
        stale.pop("influence_turn_marker")
        with self.assertRaises(InfluenceError):
            GameState.from_dict(stale)
        for bad in (True, 1.0, None, 2):
            with self.assertRaises(InfluenceError):
                GameState.from_dict(dict(current, influence_turn_version=bad))
        self.assertEqual(current, GameState.from_dict(current).to_dict())
        legacy = previous.copy()
        legacy.pop("influence_turn_version")
        self.assertEqual(legacy, GameState.from_dict(legacy).to_dict())
        legacy.pop("influence_turn_marker")
        host.state = GameState.from_dict(legacy)
        host.next_reference = saved_ref
        self.assertFalse(influence_snapshot(host.state).reaches("A", "C"))
        fixture.advance(host)
        self.assertEqual(current, host.state.to_dict())

    def test_record(self):
        state = fixtures.RuntimeRange().start().state
        raw = state.to_dict()
        config = state.config
        fmt = {**format_configuration(config, 4), **format_state_versions(state)}
        manifest = dict(format=fmt, player_count=4, trace_level=config.trace_level)
        validate_initial_configuration(manifest, raw)
        self.assertEqual(fmt["influence_turn_version"], 1)
        raw.pop("influence_turn_marker")
        raw.pop("influence_turn_version")
        with self.assertRaisesRegex(ValueError, "Influence turn"):
            validate_initial_configuration(manifest, raw)
        fmt.pop("influence_turn_version")
        validate_initial_configuration(manifest, raw)
        fmt["influence_turn_version"] = True
        with self.assertRaises(InfluenceError):
            validate_initial_configuration(manifest, raw)

    def test_restart(self):
        active = tuple("CDEA")
        self.assertEqual(active, self.ring.participants("A", active, EffectOrigin.RESTART))
        self.assertEqual(("E", "A"), self.ring.participants("A", active))
        with self.assertRaises(InfluenceError):
            self.ring.participants("A", active + ("C",), EffectOrigin.RESTART)

    def test_repair281_range_RangeTests_planar(self):
        state = SimpleNamespace(stack=[])
        for kind in ("plane", "phenomenon"):
            cause = EffectCause.read(state, "A", "command", (kind,), "origin")
            self.assertIn("C", self.ring.scope("A", cause.origin))
            melee = InfluenceSnapshot(self.ring.seats, self.ring.radii, True, True)
            self.assertNotIn("C", melee.scope("A", cause.origin))
            with self.assertRaises(InfluenceError):
                EffectCause.read(state, "A", "command", {kind: False}, "origin")

    def test_choice(self):
        self.assertEqual(("C",), eligible_choosers(self.ring, "A", ("D", "C")))
        choice = InfluenceChoice("A", "C", ChoiceKind.OBJECT)
        obj = SimpleNamespace(controller="A", battle_protector="B", types=("battle",))
        self.assertTrue(choice.authorize(self.ring, obj))
        obj.controller = None
        with self.assertRaises(InfluenceError):
            choice.authorize(self.ring, obj)
        self.assertTrue(InfluenceChoice("A", "C", ChoiceKind.OPTION).authorize(self.ring, "A"))
