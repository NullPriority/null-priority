from quorune.rules.capabilities import read_capability_registry_document
import unittest
import test_ending_turn_effects as fixtures
from dataclasses import replace
import json
from unittest.mock import patch
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class EndingTurnEffectTests(InheritedNativeFixture, unittest.TestCase):
    use_database = classmethod(fixtures.EndingTurnEffectTests.use_database.__func__)
    setUpClass = classmethod(fixtures.EndingTurnEffectTests.setUpClass.__func__)
    submit = fixtures.EndingTurnEffectTests.submit
    assert_new_program = fixtures.EndingTurnEffectTests.assert_new_program
    time_stop_setup = fixtures.EndingTurnEffectTests.time_stop_setup
    open_time_stop_priority = fixtures.EndingTurnEffectTests.open_time_stop_priority

    def test_combat_end_outside_combat_preserves_even_the_stack(self):
        game, stop = self.time_stop_setup(7252007)
        self.open_time_stop_priority(game)
        self.cast(game, "B", stop)
        before = authoritative_state_hash(game.state)
        game.engine.turn_steps.end_combat_now(actor="B", reason="test")
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.state.stack)
        self.replay(game, load=True)

    def combat_boundary_fixture(self, seed):
        game, stop = self.time_stop_setup(seed, max_hand_size=30)
        bear = self.add(game.engine, "Grizzly Bears")
        bear.acquired_control_turn_count = -1
        for i in range(6):
            self.add(game.engine, "Island", seat="B", ref=f"combat-island-{i}")
        self.open_time_stop_priority(game)
        self.attack(game, [(bear, "B")])
        self.cast(game, "B", stop)
        self.assertEqual("combat", game.state.phase)
        self.assertEqual("B", game.state.cards[bear.object_id].attacking)
        return game, stop, bear

    def test_forced_combat_boundary_preserves_scheduled_phases_and_expires_mana(self):
        from quorune.mana_provenance import add_mana

        for extra, destination in ((0, ("postcombat_main", "main")), (1, ("combat", "beginning_combat"))):
            with self.subTest(extra=extra):
                game, stop, bear = self.combat_boundary_fixture(7252100 + extra)
                game.state.extra_combat_phases = extra
                turn = game.state.turn_sequence
                life = game.state.players["B"].life
                player = game.state.players["C"]
                add_mana(player, {"R": 3}, retention="end_of_combat")
                add_mana(player, {"G": 2}, retention="end_of_turn")
                first = len(game.state.events)
                # A real occupied stack, not a claim that Time Stop ends combat.
                game.engine.turn_steps.end_combat_now(actor="B", reason="test boundary")
                self.assertEqual(destination, (game.state.phase, game.state.step))
                self.assertEqual(0, game.state.extra_combat_phases)
                self.assertEqual((turn, "A", "A"), (
                    game.state.turn_sequence, game.state.active_player, game.state.priority_player,
                ))
                self.assertEqual(0, player.mana_pool.get("R", 0))
                self.assertEqual(2, player.mana_pool["G"])
                self.assertEqual("exile", game.state.cards[stop.object_id].zone)
                self.assertFalse(game.state.stack)
                self.assertIsNone(game.state.cards[bear.object_id].attacking)
                self.assertFalse(game.state.combat.attackers)
                self.assertEqual(life, game.state.players["B"].life)
                self.assertEqual([f"{turn}:{destination[0]}/{destination[1]}."], [
                    event.summary for event in game.state.events[first:] if event.code == "step.begin"
                ])

    def queue_boundary_trigger(self, game, seat, label):
        from quorune.model import StackItem
        from quorune.trigger_processing import enqueue_trigger_batch

        engine = game.engine
        ref = engine._next_ref("S")
        enqueue_trigger_batch(engine, (StackItem(
            stack_id=engine._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
            controller=seat, label=label, visibility=list(engine.seats), context={"dynamic_effects": []},
        ),))

    def test_old_batches_vanish_and_fresh_batches_wait_for_destination(self):
        for combat_only in (True, False):
            with self.subTest(combat_only=combat_only):
                game, stop, _ = self.combat_boundary_fixture(7252200 + int(combat_only))
                engine = game.engine
                self.queue_boundary_trigger(game, "C", "old")
                move = engine._move_cards_simultaneously

                def exile_and_trigger(changes, **kwargs):
                    result = move(changes, **kwargs)
                    if (stop.object_id, "exile") in changes:
                        self.assertFalse(game.state.pending_trigger_batches)
                        self.queue_boundary_trigger(game, "D", "fresh D")
                        self.queue_boundary_trigger(game, "A", "fresh A")
                    return result

                first = len(game.state.events)
                with patch.object(engine, "_move_cards_simultaneously", side_effect=exile_and_trigger):
                    owner = engine.turn_steps
                    force = owner.end_combat_now if combat_only else owner.end_turn_now
                    force(actor="B", reason="trigger ordering")
                self.assertEqual("postcombat_main" if combat_only else "ending", game.state.phase)
                self.assertEqual(["fresh A", "fresh D"], [item.label for item in game.state.stack])
                self.assertFalse(game.state.pending_trigger_batches)
                self.assertEqual("A", game.state.priority_player)
                self.assertEqual(["step.begin", "stack.trigger", "stack.trigger"], [
                    event.code for event in game.state.events[first:] if event.code in {"step.begin", "stack.trigger"}
                ])
                if not combat_only:
                    self.assertTrue(owner.active_cleanup_frame()["priority_granted"])
                    turn = game.state.turn_sequence
                    owner.end_turn_now(actor="A", reason="end during exceptional cleanup")
                    self.assertEqual(2, sum(event.code == "turn.cleanup" and event.turn_sequence == turn
                                            for event in game.state.events))
                    self.assertIsNone(owner.active_cleanup_frame())
                    self.assertEqual("B", game.state.active_player)

    def test_duplicate_and_stale_boundaries_fail_before_mutation(self):
        from quorune.errors import StateInvariantError

        game, _, _ = self.combat_boundary_fixture(7252300)
        owner = game.engine.turn_steps
        pending = {"kind": "end_turn_cleanup_pending", "schema_version": 1,
                   "turn_sequence": game.state.turn_sequence, "combat_step": game.state.step}
        game.state.annotations.append(pending)
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(StateInvariantError, "ending is already in progress"):
            owner.end_turn_now(actor="A", reason="reentrant")
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.annotations.append(dict(pending))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(StateInvariantError, "Multiple"):
            owner.enter_step()
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_end_turn_rejects_invalid_version_or_operation_before_stack_exile(self):
        from quorune.effect_runtime.damage_life_and_turns import _apply_end_turn
        from quorune.errors import GameRuleError

        game, stop = self.time_stop_setup(7252301)
        self.open_time_stop_priority(game)
        self.cast(game, "B", stop)
        for instruction in ({"op": "end_turn", "end_turn_version": True},
                            {"op": "end_turn", "end_turn_version": 3},
                            {"op": "end_turn", "end_turn_version": 2, "extra": True},
                            {"op": "end_turn", "combat_only": True},
                            {"op": "end_combat"}):
            with self.subTest(instruction=instruction):
                before = authoritative_state_hash(game.state)
                with self.assertRaises(GameRuleError):
                    _apply_end_turn(game.engine, instruction, actor="B", operation="end_turn", reason="invalid")
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_commander_resume_defers_fresh_trigger_through_private_discard(self):
        from quorune.errors import StateInvariantError

        game, stop = self.time_stop_setup(7252302)
        commander = next(card for card in game.state.cards.values()
                         if card.zone == "command" and card.is_commander and card.owner == "A")
        private = self.add(game.engine, "Plains", zone="hand", ref="private-ended-turn")
        self.open_time_stop_priority(game)
        self.cast(game, "A", commander)
        self.cast(game, "B", stop)
        self.resolve_top(game)
        self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        owner = game.engine.turn_steps
        pending = owner.pending_ending()
        self.assertIsNotNone(pending)
        turn = pending["turn_sequence"]
        pending["turn_sequence"] = turn - 1
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(StateInvariantError, "pending turn ending no longer matches"):
            owner.enter_step()
        self.assertEqual(before, authoritative_state_hash(game.state))
        pending["turn_sequence"] = turn

        # Inject a detected occurrence while the real SBA choice is open.
        # The choice continuation calls _stabilize independently of enter_step.
        self.queue_boundary_trigger(game, "D", "during SBA")
        command = {"action_id": "command", "choice": "command"}
        self.submit(game, "C", command, valid=False)
        self.submit(game, "A", command)
        self.assertEqual("cleanup.discard", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.pending_trigger_batches)
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        chosen = [row["id"] for row in ctx["hand"] if row["id"] != private.ref][:ctx["count"]]
        self.submit(game, "A", {"action_id": "discard", "cards": chosen})
        self.assertEqual(["during SBA"], [item.label for item in game.state.stack])
        self.assertEqual("A", game.state.priority_player)
        self.assertFalse(game.state.pending_trigger_batches)

    def test_legacy_and_versioned_turn_ending_share_the_commander_checkpoint(self):
        from quorune.effect_runtime.damage_life_and_turns import _apply_end_turn

        for instruction in ({"op": "end_turn"}, {"op": "end_turn", "end_turn_version": 1}):
            with self.subTest(instruction=instruction):
                game, stop = self.time_stop_setup(7252303)
                commander = next(card for card in game.state.cards.values()
                                 if card.zone == "command" and card.is_commander and card.owner == "A")
                self.open_time_stop_priority(game)
                self.cast(game, "A", commander)
                self.cast(game, "B", stop)
                _apply_end_turn(game.engine, instruction, actor="B", operation="end_turn", reason="parity")
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                self.assertEqual("precombat_main", game.state.phase)
                self.assertFalse(game.state.stack)
                self.assertIsNone(game.state.priority_player)
                for card in commander, stop:
                    self.assertEqual("exile", game.state.cards[card.object_id].zone)

    def test_combat_only_text_never_inherits_the_turn_ending_capability(self):
        from quorune.compiler.extra_turn_templates import fixed_end_turn_effect_template

        card = self.db.lookup("Time Stop", fuzzy=False)
        for text in ("End the combat phase.", "End the combat phase. Draw a card."):
            with self.subTest(text=text):
                template = fixed_end_turn_effect_template(text)
                if text == "End the combat phase.":
                    from quorune.rules.extra_turn_shapes import validate_versioned_end_turn
                    effect, = template[1]
                    self.assertEqual(effect, {"op": "end_turn", "end_turn_version": 2})
                    self.assertIn("turn.phase.end_combat", validate_versioned_end_turn(effect))
                else:
                    self.assertIsNone(template)
                # The older turn-only grant cannot authorize combat ending.
                from quorune.rules.capabilities import CapabilityRegistry
                from common import ROOT
                raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
                for row in raw["capabilities"]:
                    if row["id"] == "turn.phase.end_combat":
                        row.update(status="blocked", blockers=["withdrawn for regression"])
                result = compile_oracle_card(replace(card, oracle_text=text),
                                             capability_registry=CapabilityRegistry(raw),
                                             capability_profile="commander_review")
                self.assertNotEqual("exact", result.status)
                self.assertTrue(result.material_residuals)

    def test_apply_end_combat_privacy_expiry_and_mutation_guards(self):
        from quorune.continuous_effect_model import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )
        from quorune.effect_runtime.damage_life_and_turns import _apply_end_combat
        from quorune.errors import GameRuleError
        from quorune.trigger_processing import schedule_delayed_trigger

        game, stop, bear = self.combat_boundary_fixture(7252400)
        private = self.add(game.engine, "Plains", zone="hand", ref="private-end-combat-hand")
        effect = ContinuousEffect(
            effect_id="eoc-buff", source_id=bear.object_id, layer=Layer.POWER_TOUGHNESS,
            sublayer="7c", timestamp=1,
            operations=(ContinuousOperation("modify_power_toughness", (2, 2)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
            origin=ContinuousEffectOrigin.RESOLUTION,
            locked_objects=(ContinuousObjectIdentity(bear.object_id, bear.logical_object_id),),
        )
        game.state.continuous_effects.append(effect)
        delayed = schedule_delayed_trigger(
            game.engine, event_kind="step.begin", controller="A",
            source_object_id=bear.object_id,
            source_logical_object_id=bear.logical_object_id,
            label="at end of combat", condition={"step": "end_combat"},
            stack_template={"kind": "triggered_ability", "label": "at end of combat",
                            "visibility": list(game.engine.seats),
                            "context": {"dynamic_effects": []}},
            expires_turn_sequence=game.state.turn_sequence,
        )
        for bad_op, bad_eff in (("end_turn", {"op": "end_combat"}),
                                ("end_combat", {"op": "end_combat", "extra": 1})):
            before = authoritative_state_hash(game.state)
            with self.subTest(bad_op=bad_op, bad_eff=bad_eff), self.assertRaises(GameRuleError):
                _apply_end_combat(game.engine, bad_eff, actor="B", operation=bad_op, reason="bad")
            self.assertEqual(before, authoritative_state_hash(game.state))

        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.record import checkpoint_envelope

        snapshot = checkpoint_envelope(game.state)
        replayed = CommanderEngine(self.db, GameState.from_dict(snapshot["state"]), game.engine.semantics)
        _apply_end_combat(game.engine, {"op": "end_combat"}, actor="B", operation="end_combat", reason="cr725.2")
        _apply_end_combat(replayed, {"op": "end_combat"}, actor="B", operation="end_combat", reason="cr725.2")
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(replayed.state))
        self.assertEqual(("postcombat_main", "main"), (game.state.phase, game.state.step))
        self.assertFalse(game.state.stack)
        self.assertEqual("exile", game.state.cards[stop.object_id].zone)
        self.assertFalse(any(e.effect_id == "eoc-buff" for e in game.state.continuous_effects))
        self.assertFalse(any(i.label == "at end of combat" for i in game.state.stack))
        self.assertIn(delayed.trigger_id, {row.trigger_id for row in game.state.delayed_triggers})
        event = next(e for e in reversed(game.state.events) if e.code == "combat.ended")
        for seat in "BCD":
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertNotIn(private.ref, json.dumps(packet))
            self.assertNotIn(private.ref, json.dumps(event.details))

        # CR 725.2g: outside combat, _apply_end_combat is a no-op.
        before = authoritative_state_hash(game.state)
        _apply_end_combat(game.engine, {"op": "end_combat"}, actor="B", operation="end_combat", reason="noop")
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Mutation guard: skipping UNTIL_END_OF_COMBAT expiry must fail expiry assertion.
        game2, _, bear2 = self.combat_boundary_fixture(7252401)
        game2.state.continuous_effects.append(
            replace(effect, source_id=bear2.object_id,
                    locked_objects=(ContinuousObjectIdentity(bear2.object_id, bear2.logical_object_id),))
        )
        with patch.object(game2.engine.turn_steps, "_expire_boundary", lambda duration: None):
            _apply_end_combat(game2.engine, {"op": "end_combat"}, actor="B", operation="end_combat", reason="mutant")
            with self.assertRaises(AssertionError):
                self.assertFalse(any(e.effect_id == "eoc-buff" for e in game2.state.continuous_effects))
