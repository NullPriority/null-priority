"""Engine and replay witnesses for live Vehicle statistics."""

import unittest

from quorune.continuous_effects import Layer
from quorune.record import authoritative_state_hash
from tests import test_attached_permanent_modifiers as scenarios


class VehicleHostTests(unittest.TestCase):
    fixture = scenarios.AttachedPermanentModifierRuntimeTests
    register_fixture_cards_on_add = True
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay
    cast = fixture.cast

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.tearDownClass.__func__(cls)

    def test_idle_print_animation_and_replay_use_separate_reads(self):
        session = self.session(397003)
        engine = session.engine
        vehicle = self.add(engine, "Generic Modifier Vehicle", seat="B", ref="vehicle-stat")
        animation = self.add(engine, "Generic Setting Animation", zone="hand", ref="stat-animation")
        private = self.add(engine, "Generic Modifier Vehicle", seat="C", zone="hand", ref="private-stat")

        def stats(engine, card, **options):
            data = engine._effective_card_data(card, **options)
            return data["power"], data["toughness"]

        self.assertEqual(("3", "3"), stats(engine, private))
        self.assertEqual((None, None), stats(engine, vehicle))
        self.assertEqual(("3", "3"), stats(engine, vehicle, maximum_layer=Layer.COPY))
        self.assertIsNone(engine._effective_card_data(vehicle, include_base_power=True)["base_power"])
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = 3
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:D", {
            "action_id": "cast:" + animation.ref, "targets": [vehicle.ref], "pay": "auto",
        })
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast(session, animation, [vehicle.ref])
        self.resolve(session)
        self.assertEqual(("5", "5"), stats(engine, session.state.cards[vehicle.object_id]))
        restored = self.replay(session, load=True)
        current = restored.state.cards[vehicle.object_id]
        self.assertEqual(("5", "5"), stats(restored.engine, current))
        self.assertEqual(("3", "3"), stats(restored.engine, current, maximum_layer=Layer.COPY))
        self.assertNotIn(private.ref, str(restored.packet("pilot:B", full=True)))
        restored.engine.permissions.invalidate_current()
        restored.engine.state.pending_decision = None
        restored.engine._finish_cleanup()
        current = restored.state.cards[vehicle.object_id]
        self.assertEqual((None, None), stats(restored.engine, current))
        self.assertEqual(("3", "3"), stats(restored.engine, current, maximum_layer=Layer.COPY))
