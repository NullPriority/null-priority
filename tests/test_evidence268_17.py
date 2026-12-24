"""Differential copy, control and abrupt turn boundaries."""
from unittest import TestCase

import test_copy_objects as copies
import test_ending_turn_effects as ending
from inherited_composition_fixture import InheritedNativeFixture
from quorune.effect_runtime.damage_life_and_turns import _apply_control_next_turn
from quorune.permissions import current_turn_controller
from quorune.record import authoritative_state_hash
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.turn_priority_model import TURN_CONTROL_LIFETIME_VERSION_FIELD


class PermanentBoundaryTests(TestCase):
    fixture = copies.CopyObjectLifecycleTests

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def test_permanent_copy_countered_before_resolution(self):
        scene = self.fixture()
        engine = scene.make_session(2681701).engine
        original = scene.put_spell_on_stack(engine, "A", "Sol Ring", ref="S-ring")
        copy = scene.copy_spell(engine, original)
        oid = copy.card_object_id
        object_copy = engine.state.cards[oid]
        self.assertTrue(object_copy.is_spell_copy)
        engine._counter_stack_item(copy.ref, reason="counter copy", countered_by="B")
        self.assertEqual("graveyard", engine.state.cards[oid].zone)
        self.assertFalse(engine._stabilize())
        self.assertEqual("outside", object_copy.zone)
        self.assertNotIn(oid, engine.state.players["A"].zones["graveyard"])
        self.assertEqual([original.ref], [item.ref for item in engine.state.stack])
        self.assertEqual("stack", engine.state.cards[original.card_object_id].zone)

    def test_turn_end_removes_stack_copy_but_keeps_resolved_sibling(self):
        scene = self.fixture()
        engine = scene.make_session(2681705).engine
        original = scene.put_spell_on_stack(engine, "A", "Sol Ring", ref="S-siblings")
        lower = scene.copy_spell(engine, original)
        upper = scene.copy_spell(engine, original)
        waiting = engine.state.cards[lower.card_object_id]
        engine._begin_resolve_item(upper, [], "battlefield")
        permanent = engine.state.cards[upper.card_object_id]
        self.assertTrue(permanent.is_token)
        self.assertEqual("stack", waiting.zone)
        engine.turn_steps.end_turn_now(actor="B", reason="end before second copy", check_state_actions=True)
        self.assertEqual("battlefield", engine.state.cards[permanent.object_id].zone)
        self.assertEqual("exile", engine.state.cards[original.card_object_id].zone)
        self.assertEqual("outside", waiting.zone)
        self.assertTrue(any(
            event.code == "state.objects_ceased" and
            {"object": waiting.ref, "kind": "spell_copy", "zone": "exile"} in event.details["objects"]
            for event in engine.state.events
        ))


class TurnBoundaryTests(InheritedNativeFixture, TestCase):
    fixture = ending.EndingTurnEffectTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    use_database = classmethod(fixture.use_database.__func__)
    time_stop_setup = fixture.time_stop_setup
    open_time_stop_priority = fixture.open_time_stop_priority
    assert_new_program = fixture.assert_new_program
    assert_cleanup_was_next = fixture.assert_cleanup_was_next

    def test_later_self_control_restores_only_own_priority(self):
        for last in ("C", "B"):
            with self.subTest(last=last):
                game = self.session(2681702)
                lands = [self.add(game.engine, "Plains", seat=seat, ref=f"plains-{seat}") for seat in "AB"]
                self.prepare(game, actor="A", active="A")
                for actor in ("A", last):
                    _apply_control_next_turn(
                        game.engine,
                        {"op": "control_next_turn", "player": "B", TURN_CONTROL_LIFETIME_VERSION_FIELD: 1},
                        actor=actor, operation="control_next_turn", reason="overlapping control",
                    )
                self.checkpoint(game)
                self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
                self.priority(game, "B")
                self.assertEqual("B", game.state.current_turn.player)
                self.assertEqual(["A", "B"], [game.state.cards[c.object_id].controller for c in lands])
                self.assertFalse(game.state.extra_turns)
                self.assertEqual(None if last == "B" else "C", current_turn_controller(game.state, "B"))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "pass"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:" + last, {"action_id": "pass"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.replay(game, load=True)

    def test_time_stop_skips_active_monarch_draw(self):
        game, stop = self.time_stop_setup(2681703)
        game.engine.become_monarch("A", reason="monarch before Time Stop")
        self.open_time_stop_priority(game)
        turn = game.state.turn_sequence
        library = list(game.state.players["A"].zones["library"])
        self.cast(game, "B", stop)
        self.resolve_top(game)
        self.assert_cleanup_was_next(game, turn)
        self.assertEqual("A", game.state.monarch)
        self.assertEqual(library, game.state.players["A"].zones["library"])
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual("cleanup.discard", game.state.pending_decision.kind)
        self.replay(game, load=True)

    def test_waiting_trigger_is_lost_before_commander_choice(self):
        game, _ = self.time_stop_setup(2681704)
        commander = next(card for card in game.state.cards.values()
                         if card.owner == "A" and card.is_commander and card.zone == "command")
        game.engine.become_monarch("A", reason="prior monarch")
        self.open_time_stop_priority(game)
        self.cast(game, "A", commander)
        engine = game.engine
        waiting = engine._monarch_trigger(
            controller="A", label="The monarch — draw a card",
            effects=({"op": "draw", "player": "A", "count": 1, "private": True},),
            context={"event": "step.begin"},
        )
        enqueue_trigger_batch(engine, [waiting])
        self.assertTrue(game.state.pending_trigger_batches)
        engine.turn_steps.end_turn_now(actor="B", reason="end in response", check_state_actions=True)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(game.state.stack)
        self.assertIsNone(game.state.priority_player)
        self.assertEqual("exile", game.state.cards[commander.object_id].zone)
        self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
        self.assertEqual("main", game.state.step)
