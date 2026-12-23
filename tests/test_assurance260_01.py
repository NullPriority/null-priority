"""CR 108.3, 109.4b and 113.9 across real four-player state transitions."""
import scenario_protocol_fixture as scenario
from copy import deepcopy
import unittest

from inherited_composition_fixture import InheritedNativeFixture
import test_dungeon_progress as venture
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.game_frame import _fresh
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.intents import CounterStackIntent
from quorune.semantic_runtime.stack_execution import execute_stack_counter
from quorune.targets import TargetGroup


class OriginAndTriggerTests(InheritedNativeFixture, unittest.TestCase):
    # Share the printed dungeon pool and its cleanup without inheriting tests.
    setUpClass = classmethod(venture.DungeonVentureNativeTests.setUpClass.__func__)

    def test_registered_cards_keep_owner_across_theft_rollback_and_frame(self):
        engine = self.session(2600101).engine
        zones = engine.state.players["C"].zones
        commander, = zones["command"]
        land = zones["library"][0]
        self.assertTrue(engine.state.cards[commander].is_commander)
        for uid, destination in ((land, "library"), (commander, "command")):
            with self.subTest(destination=destination):
                self.assertEqual("C", engine.state.cards[uid].owner)
                engine.move_card(uid, "battlefield", controller="C", log=False)
                engine.change_control(uid, "B", reason="Borrow the registered permanent")
                with self.assertRaisesRegex(GameRuleError, "abort return"):
                    with engine.transaction():
                        card = engine.state.cards[uid]
                        selections = ()
                        if uid == commander:
                            selections = (f"decline:rule.commander-zone-replacement:{card.commander_designation_id}:{card.logical_object_id}",)
                        engine.move_card(uid, "hand", log=False, replacement_selections=selections)
                        self.assertIn(uid, engine.state.players["C"].zones["hand"])
                        self.assertNotIn(uid, engine.state.players["B"].zones["hand"])
                        raise GameRuleError("abort return")
                live = engine.state.cards[uid]
                self.assertEqual(("C", "B", "battlefield"), (live.owner, live.controller, live.zone))
                reset = _fresh(live, destination, list(engine.seats))
                self.assertEqual((uid, "C", "C", destination),
                                 (reset.object_id, reset.owner, reset.controller, reset.zone))
                self.assertNotEqual(live.logical_object_id, reset.logical_object_id)
                self.assertEqual("B", live.controller)
                expected = set(engine.seats) if uid == commander else set()
                self.assertEqual(expected, set(reset.known_to))
                self.assertEqual(expected, set(reset.revealed_to))

    def test_venture_introducer_owns_new_dungeon_after_replay(self):
        game = self.session(2600102)
        reversal = self.add(game.engine, "Fates' Reversal", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="C", active="C", mana={"C": 1, "B": 1})
        registered = set(game.state.cards)
        self.cast_for(game, "C", reversal)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (choice.kind, list(choice.actors)))
        command = {"action_id": "choose", "choice": "mad_mage:0"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:C", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for current in (game, self.replay(game, load=True)):
            dungeon, = (card for card in current.state.cards.values() if card.object_kind == "dungeon")
            self.assertNotIn(dungeon.object_id, registered)
            self.assertEqual(("C", "command"), (dungeon.owner, dungeon.zone))
            self.assertEqual(["C"], [seat for seat in "ABCD"
                                     if dungeon.object_id in current.state.players[seat].zones["command"]])

    def _waiting(self, engine, source):
        self.assertFalse(engine.state.stack)
        batch, = engine.state.pending_trigger_batches
        occurrence, = batch.items
        self.assertEqual((source.object_id, "B"), (occurrence.source_object_id, occurrence.controller))
        return occurrence.ref

    def _place_after_reload(self, engine, source, ref):
        restored = CommanderEngine(self.db, GameState.from_dict(engine.state.to_dict()), engine.semantics)
        for current in (engine, restored):
            self.assertEqual(ref, self._waiting(current, source))
            current._stabilize()
            self.assertFalse(current.state.pending_trigger_batches)
            item, = current.state.stack
            self.assertEqual((ref, source.object_id, "B", "triggered_ability"),
                             (item.ref, item.source_object_id, item.controller, item.kind))
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored.state))

    def test_waiting_entry_keeps_actor_when_control_changes_before_placement(self):
        engine = self.session(2600103).engine
        wall = self.add(engine, "Wall of Omens", seat="A", zone="hand")
        engine.move_card(wall.object_id, "battlefield", controller="B", semantic_events=True)
        ref = self._waiting(engine, wall)
        engine.change_control(wall.object_id, "D", reason="Change control before placement")
        live = engine.state.cards[wall.object_id]
        self.assertEqual(("A", "D"), (live.owner, live.controller))
        self._place_after_reload(engine, wall, ref)

    def test_waiting_self_death_uses_last_controller_after_owner_receives_card(self):
        engine = self.session(2600104).engine
        skeletons = self.add(engine, "Clattering Skeletons", seat="C")
        engine.change_control(skeletons.object_id, "B", reason="Borrow before death")
        engine.move_card(skeletons.object_id, "graveyard", semantic_events=True)
        self.assertIn(skeletons.object_id, engine.state.players["C"].zones["graveyard"])
        self.assertEqual("C", engine.state.cards[skeletons.object_id].controller)
        self._place_after_reload(engine, skeletons, self._waiting(engine, skeletons))

    def test_spell_and_ability_domains_and_dispatched_counter_of_trigger_copy(self):
        for protected in (False, True):
            with self.subTest(protected=protected):
                game = self.session(2600105)
                engine = game.engine
                wall = self.add(engine, "Wall of Omens", seat="B", zone="hand")
                spell = self.add(engine, "Grizzly Bears", zone="hand")
                self.prepare(game, mana={"C": 1, "G": 1})
                self.cast_for(game, "A", spell)
                original_spell, = game.state.stack
                engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.priority_player = None
                engine.move_card(wall.object_id, "battlefield", controller="B", semantic_events=True)
                engine._stabilize()
                # Defender does not make an additional counterable object.
                self.assertEqual(["spell", "triggered_ability"], [i.kind for i in game.state.stack])
                trigger = game.state.stack[-1]
                if protected:
                    trigger.context["cant_be_countered"] = True
                copied = engine._copy_stack_item(controller="C", target=trigger, targets=[],
                                                 target_groups={}, reason="Copy entry trigger")
                trigger.context.pop("cant_be_countered", None)
                self.assertEqual((trigger.ref, "C", wall.object_id),
                                 (copied.context["copied_from_stack"], copied.controller, copied.source_object_id))
                self.assertEqual(protected, bool(copied.context.get("cant_be_countered")))
                spells = TargetGroup(zones=("stack",), categories=("spell",))
                abilities = TargetGroup(zones=("stack",), categories=("ability",),
                                        predicate="activated_or_triggered_ability")
                self.assertEqual([original_spell.ref], engine._target_candidates("D", spells))
                self.assertCountEqual([trigger.ref, copied.ref], engine._target_candidates("D", abilities))
                before = deepcopy(game.state.stack)
                execute_stack_counter(engine, CounterStackIntent(
                    actor="D", stack_ref=copied.ref, reason="Counter target ability", countered_by="D",
                ))
                self.assertEqual(before if protected else before[:-1], game.state.stack)
                self.assertEqual("battlefield", game.state.cards[wall.object_id].zone)
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)

    def test_counterspell_rejects_map_activation_without_payment(self):
        game = self.session(2600106)
        source = self.add(game.engine, "Dungeon Map")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        venture.DungeonVentureNativeTests._activate_map(self, game, source)
        self.priority(game, "B")
        activation, = game.state.stack
        self.assertEqual("activated_ability", activation.kind)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:B", {"action_id": "cast:" + counter.ref,
                                      "targets": [activation.ref], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        group = TargetGroup(zones=("stack",), categories=("ability",),
                            predicate="activated_or_triggered_ability")
        self.assertEqual([activation.ref], game.engine._target_candidates("B", group))
        self.assertEqual([], game.engine._target_candidates(
            "B", TargetGroup(zones=("stack",), categories=("spell",))))
