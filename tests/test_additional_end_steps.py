"""Native end-step ordering, copied blink and exact Game Record replay."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.additional_end_step_model import (
    ADDITIONAL_END_STEP_CAPABILITY, ADDITIONAL_END_STEPS_FIELD, END_STEP_INSTANCE_FIELD,
    AdditionalEndSteps, current_end_step, decode_additional_end_steps,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


YSHTOLA = "Y'shtola Rhul"


class AdditionalEndStepTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "additional-end-steps.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/additional-end-step-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("End step witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def ready(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana or {})
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase, game.state.step = "postcombat_main", "main"
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        game.state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)

    def choose_target(self, game, seat, card, *, allowed=True):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", [seat]), (decision.kind, decision.actors))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", "targets": [self.current(game, card).ref]})
        self.assertEqual(allowed, result.ok, result.summary)
        if not allowed:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def tap_mana(self, game, card, seat):
        self.priority(game, seat)
        card = self.current(game, card)
        ability, = game.engine._activated_abilities(card)
        result = game.act("pilot:" + seat, {"action_id": f"activate:{card.ref}:{ability.ability_id}"})
        self.assertTrue(result.ok, result.summary)

    def end_step(self, game, ordinal):
        self.until(game, lambda current: (step := current_end_step(current.state)) is not None
                   and step.ordinal == ordinal)

    def settle_end_triggers(self, game, *, target):
        for _ in range(32):
            decision = game.state.pending_decision
            if decision.kind == "semantic.target":
                self.choose_target(game, "A", target)
            elif decision.kind == "trigger.order":
                actor, = decision.actors
                ids = [row["id"] for row in decision.payload_by_actor[actor]["triggers"]]
                result = game.act("pilot:" + actor, {"action_id": "order", "triggers": ids})
                self.assertTrue(result.ok, result.summary)
            else:
                self.assertEqual("priority", decision.kind)
                if not game.state.stack:
                    return
                result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                self.assertTrue(result.ok, result.summary)
        self.fail("The end-step triggers did not settle")

    def test_actual_copied_and_original_blinks_insert_lifo_and_resolve_later_delays(self):
        game = self.session(197211401)
        source = self.add(game.engine, YSHTOLA)
        flicker = self.add(game.engine, "Flickerwisp", seat="C")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        for card in (source, flicker, favor):
            self.assert_closed(game, card)
        own = self.add(game.engine, "Grizzly Bears", ref="later-controlled-creature")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="copy-controlled-creature")
        damaged = self.add(game.engine, "Grizzly Bears", seat="C", ref="retained-damage")
        damaged.marked_damage = 1
        delayed = self.add(game.engine, "Island", seat="D", ref="next-end-step-return")
        islands = [self.add(game.engine, "Island", ref=f"boundary-mana-{i}") for i in range(2)]
        forest = self.add(game.engine, "Forest")
        mountains = [self.add(game.engine, "Mountain", seat="B", ref=f"favor-mana-{i}") for i in range(3)]
        self.ready(game, mana={"R": 3})
        self.assertNotIn(ADDITIONAL_END_STEPS_FIELD, game.state.to_dict())
        turn = game.state.turn_sequence

        self.cast(game, "A", theft, [flicker.ref])
        self.resolve_top(game)
        self.assertEqual("A", self.current(game, flicker).controller)
        self.end_step(game, 1)
        self.choose_target(game, "A", foreign, allowed=False)
        self.choose_target(game, "A", flicker)
        original, = game.state.stack
        self.tap_mana(game, forest, "A")
        self.cast(game, "A", growth, [damaged.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(damaged.object_id, "power"))
        self.tap_mana(game, islands[0], "A")
        for mountain in mountains:
            self.tap_mana(game, mountain, "B")
        result = game.act("pilot:B", {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [original.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        result = game.act("pilot:B", {"action_id": "choose", "targets": [foreign.ref]})
        self.assertTrue(result.ok, result.summary)
        copy = game.state.stack[-1]
        self.assertEqual(("B", original.ref, "A"),
                         (copy.controller, copy.context["copied_from_stack"], copy.context["player"]))
        previous = self.current(game, foreign).logical_object_id
        self.resolve_top(game)
        self.assertNotEqual(previous, self.current(game, foreign).logical_object_id)
        self.assertEqual((1,), game.state.additional_end_steps.pending)
        self.resolve_top(game)
        self.assertEqual(("C", "battlefield"), (self.current(game, flicker).controller, self.current(game, flicker).zone))
        self.choose_target(game, "C", delayed)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self.current(game, delayed).zone)
        self.assertEqual((2, 1), game.state.additional_end_steps.pending)
        game = self.replay(game, load=True)

        logged_insertions = []
        for ordinal, identifiers, remaining in ((2, (0, 2), (1,)), (3, (0, 2, 1), ())):
            self.end_step(game, ordinal)
            self.assertEqual(identifiers, game.state.additional_end_steps.entered)
            event = next(event for event in reversed(game.state.events)
                         if event.code == "step.begin" and END_STEP_INSTANCE_FIELD in event.details)
            logged_insertions.append(event.details[END_STEP_INSTANCE_FIELD]["insertion_id"])
            self.assertFalse(any(event.code == "turn.cleanup" and event.turn_sequence == turn
                                 for event in game.state.events))
            self.assertEqual(0, game.state.players["A"].mana_pool["U"])
            self.assertEqual(1, self.current(game, damaged).marked_damage)
            self.assertEqual(5, game.engine._numeric_stat(damaged.object_id, "power"))
            self.settle_end_triggers(game, target=own)
            self.assertEqual("battlefield", self.current(game, delayed).zone)
            self.assertEqual(remaining, game.state.additional_end_steps.pending)
            if ordinal == 2:
                self.tap_mana(game, islands[1], "A")
                game = self.replay(game, load=True)

        self.assertEqual(turn, game.state.turn_sequence)
        self.assertEqual([2, 1], logged_insertions)
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(0, self.current(game, damaged).marked_damage)
        self.assertEqual(2, game.engine._numeric_stat(damaged.object_id, "power"))
        self.assertIsNone(game.state.additional_end_steps)
        self.replay(game, load=True)

    def test_illegal_target_stops_insertion_while_source_departure_keeps_it(self):
        for remove_target in (True, False):
            with self.subTest(remove_target=remove_target):
                game = self.session(197211410 + int(remove_target))
                source = self.add(game.engine, YSHTOLA)
                target = self.add(game.engine, "Grizzly Bears")
                island = self.add(game.engine, "Island", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.ready(game)
                turn = game.state.turn_sequence
                self.end_step(game, 1)
                self.choose_target(game, "A", target)
                original = self.current(game, target).logical_object_id
                self.tap_mana(game, island, "B")
                self.cast_for(game, "B", bounce, [(target if remove_target else source).ref])
                self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                if remove_target:
                    self.assertIsNone(game.state.additional_end_steps)
                    self.assertEqual("hand", self.current(game, target).zone)
                else:
                    self.assertEqual((1,), game.state.additional_end_steps.pending)
                    self.assertEqual("hand", self.current(game, source).zone)
                    self.assertNotEqual(original, self.current(game, target).logical_object_id)
                OptionalResultFollowupFixture.finish_turn(self, game)
                logged = [event for event in game.state.events if event.code == "step.begin"
                          and event.turn_sequence == turn and (event.phase, event.step) == ("ending", "end_step")]
                self.assertEqual(1 if remove_target else 2, len(logged))
                self.assertNotIn(ADDITIONAL_END_STEPS_FIELD, game.state.to_dict())
                self.replay(game, load=True)

    def test_end_step_schedule_codec_and_blink_require_exact_authority(self):
        queue = AdditionalEndSteps(9).queue_one().queue_one().enter_next().queue_one().enter_next()
        self.assertEqual(((0, 2, 3), (1,)), (queue.entered, queue.pending))
        state = {"phase": "ending", "step": "end_step", "turn_sequence": 9,
                 ADDITIONAL_END_STEPS_FIELD: queue.to_dict()}
        self.assertEqual(queue, decode_additional_end_steps(state))
        for mutant in ({**state, "turn_sequence": 10},
                       {**state, ADDITIONAL_END_STEPS_FIELD: {**queue.to_dict(), "pending": [3]}}):
            with self.assertRaises(ValueError):
                decode_additional_end_steps(mutant)
        game = self.session(197211412)
        card = self.add(game.engine, YSHTOLA)
        self.assert_closed(game, card)
        program, = (row for row in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if ADDITIONAL_END_STEP_CAPABILITY in row.capability_dependencies)
        dependencies = [cap for cap in program.capability_dependencies if cap != ADDITIONAL_END_STEP_CAPABILITY]
        profile = "commander_review"
        for changed in (
            replace(program, target_schema={**program.target_schema, "controller_relation": "any"}),
            replace(program, effects=[program.effects[2], *program.effects[:2]]),
            replace(program, capability_dependencies=dependencies,
                    capability_closure=self.registry.closure(dependencies, profile=profile).to_dict()),
        ):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=profile)["strict"])
        record = self.db.by_oracle_id(card.oracle_id)
        changed = replace(record, oracle_text=record.oracle_text.replace("first end step of the turn", "last end step of the turn"))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
