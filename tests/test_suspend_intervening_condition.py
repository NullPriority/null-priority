"""The suspended state is live even after an upkeep trigger has been placed."""

import unittest

import test_suspend_rules as fixtures
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.record import authoritative_state_hash
from quorune.suspend import SUSPEND_CAST_SEMANTIC_KEY, suspend_upkeep_trigger_items


class SuspendInterveningConditionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SuspendRuntimeTests.setUpClass()
        cls.addClassCleanup(fixtures.SuspendRuntimeTests.tearDownClass)

    def scene(self):
        fixture = fixtures.SuspendRuntimeTests()
        session = fixture.session(70262091, players=4)
        engine = session.engine
        card = fixture.add_card(session, name="Suspend Creature Fixture", ref="LIVE")
        engine.state.players["A"].mana_pool.update({"U": 1})
        fixture.prepare_priority(session)
        fixture.commit_suspend_action(session, card)
        self.assertEqual(("exile", 1), (card.zone, card.counters["time"]))
        return fixture, session, card

    def test_pending_upkeep_rechecks_current_ability_before_removal(self):
        for restored in (False, True):
            with self.subTest(restored=restored):
                fixture, session, card = self.scene()
                engine = session.engine
                upkeep = fixture.place_upkeep_trigger(session, card)
                self.assertEqual(card.object_id, upkeep.source_object_id)
                self.assertEqual(card.logical_object_id, upkeep.context["source_logical_object_id"])
                commit_continuous_effect(
                    engine.state,
                    ContinuousEffect(
                        effect_id="fixture:intervening-loss",
                        source_id="fixture:ability-removal",
                        layer=Layer.ABILITY,
                        sublayer="6",
                        timestamp=engine._next_zone_timestamp(),
                        operations=(ContinuousOperation("remove_all_abilities"),),
                        origin=ContinuousEffectOrigin.RESOLUTION,
                        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                        locked_objects=(
                            ContinuousObjectIdentity(
                                object_id=card.object_id,
                                logical_object_id=card.logical_object_id,
                            ),
                        ),
                    ),
                )
                before = authoritative_state_hash(engine.state)
                self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player="A"))
                self.assertEqual(before, authoritative_state_hash(engine.state))
                if restored:
                    engine.state.continuous_effects.clear()
                engine._prepare_stack_resolution()
                self.assertNotIn(upkeep, engine.state.stack)
                self.assertEqual("exile", card.zone)
                self.assertEqual(0 if restored else 1, card.counters.get("time", 0))
                self.assertEqual(
                    [card.object_id] if restored else [],
                    [item.source_object_id for item in engine.state.stack
                     if item.semantic_key == SUSPEND_CAST_SEMANTIC_KEY],
                )

    def test_wrong_upkeep_and_missing_time_are_pure_until_restored(self):
        _, session, card = self.scene()
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        for seat in ("B", "C", "D"):
            self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player=seat))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        card.counters.clear()
        card.counters["charge"] = 1
        before = authoritative_state_hash(engine.state)
        self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player="A"))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        card.counters["time"] = 1
        items = suspend_upkeep_trigger_items(engine, active_player="A")
        self.assertEqual([(card.object_id, "A")], [(i.source_object_id, i.controller) for i in items])
        self.assertEqual(set(engine.seats), set(items[0].visibility))

    def test_new_exile_with_identical_counters_never_inherits_the_old_upkeep(self):
        fixture, session, card = self.scene()
        engine = session.engine
        upkeep = fixture.place_upkeep_trigger(session, card)
        old_identity = card.logical_object_id
        engine.move_card(card.object_id, "hand", log=False)
        engine.move_card(card.object_id, "exile", log=False)
        card.counters["time"] = 1
        self.assertNotEqual(old_identity, card.logical_object_id)
        engine._prepare_stack_resolution()
        self.assertNotIn(upkeep, engine.state.stack)
        self.assertEqual(1, card.counters["time"])
        self.assertFalse(engine.state.stack)
        current = fixture.place_upkeep_trigger(session, card)
        self.assertEqual(card.logical_object_id, current.context["source_logical_object_id"])
        self.assertNotEqual(current.stack_id, upkeep.stack_id)
        engine._prepare_stack_resolution()
        self.assertEqual(0, card.counters.get("time", 0))
        self.assertEqual([SUSPEND_CAST_SEMANTIC_KEY], [item.semantic_key for item in engine.state.stack])

    def test_pending_upkeep_cannot_consume_an_unrelated_counter(self):
        fixture, session, card = self.scene()
        engine = session.engine
        fixture.place_upkeep_trigger(session, card)
        card.counters.clear()
        card.counters["charge"] = 2
        engine._prepare_stack_resolution()
        self.assertEqual({"charge": 2}, card.counters)
        self.assertFalse(engine.state.stack)
