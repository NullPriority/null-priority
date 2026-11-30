"""Original opponent-entry choices and life-loss witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_result_shapes import OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.optional_effect import OptionalEffectHandler
from scripts.build_test_database import build_fixture_database


class OptionalOpponentCreatureEntryLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "event-optional-entry-life.sqlite3"
        fixture = ROOT / "tests/fixtures/event-player-optional-entry-loss-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Optional entry life loss", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed, name="Suture Priest"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, name)
        self.assert_closed(game, source)
        return game, source

    def start(self, game, *, active="B", mana):
        self.prepare(game, actor=active, active=active, mana=mana)
        self.checkpoint(game)

    def choose(self, game, value, *, actor="A"):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        schema = decision.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["apply", "decline"], schema["legal_values"])
        accepted = game.act("pilot:" + actor, {"action_id": "choose", "choice": value})
        self.assertTrue(accepted.ok, accepted.summary)

    def test_priest_preserves_the_original_opponent_after_control_change_and_source_departure(self):
        game, source = self.position(808222501)
        entrant = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        control = self.add(game.engine, "Act of Treason", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, self.add(game.engine, "Vedalken Orrery"))
        self.assert_closed(game, self.add(game.engine, "Leyline of Sanctity", seat="B"))
        for spell in (control, bounce):
            self.assert_closed(game, spell)
        game.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        self.start(game, mana={"C": 1, "G": 1, "U": 1})
        self.cast_for(game, "B", entrant, reserve={"U": 1})
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual((source.object_id, [], "B", "battlefield"),
                         (trigger.source_object_id, trigger.targets, trigger.context["controller"], trigger.context["to"]))
        self.cast_for(game, "A", control, [entrant.ref])
        self.resolve_top(game)
        self.assertEqual("A", game.state.cards[entrant.object_id].controller)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve(game)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        self.assertNotIn(private, json.dumps(game.packet("pilot:A", full=True)))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:B", {"action_id": "choose", "choice": "apply"})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, "apply")
        self.assertEqual([40, 39, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.assertFalse(any(event.code == "damage.dealt" for event in game.state.events))
        self.replay(game, load=True)

    def test_blood_seeker_uses_one_independent_choice_for_each_simultaneous_creature(self):
        game, source = self.position(808222510, "Blood Seeker")
        ring = self.add(game.engine, "Sol Ring", seat="B", zone="hand")
        alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        self.assert_closed(game, alarm)
        self.start(game, mana={"C": 2, "W": 1})
        self.cast_for(game, "B", ring, reserve={"W": 1})
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.cast_for(game, "B", alarm)
        self.resolve_top(game)
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        pending = [item for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(pending))
        self.assertEqual({source.object_id}, {item.source_object_id for item in pending})
        self.assertEqual({("B", "creature.enter")}, {(item.event_facts["controller"], item.event_facts["event"])
                                                   for item in pending})
        self.assertEqual(2, len({item.event_facts["card_object_identity"] for item in pending}))
        game = self.replay(game, load=True)
        accepted = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in pending]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(game)
        self.choose(game, "decline")
        self.assertEqual(40, game.state.players["B"].life)
        self.resolve(game)
        game = self.replay(game, load=True)
        self.choose(game, "apply")
        self.assertEqual([40, 39, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_priest_preserves_the_other_controlled_creature_gain_choice(self):
        game, source = self.position(808222520)
        entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.start(game, active="A", mana={"C": 1, "G": 1})
        self.cast_for(game, "A", entrant)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve(game)
        self.choose(game, "apply")
        self.assertEqual([41, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_optional_opponent_loss_is_unavailable_when_the_affected_player_cannot_lose_life(self):
        game, source = self.position(808222530)
        entrant = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        self.assert_closed(game, self.add(game.engine, "Platinum Emperion", seat="B"))
        self.start(game, mana={"C": 1, "G": 1})
        self.cast_for(game, "B", entrant)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_optional_entry_loss_requires_its_exact_subject_chooser_recipient_and_capability(self):
        game, source = self.position(808222540)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY in program.capability_dependencies)
        choice, = thaw_value(program.effects)
        deps = tuple(cap for cap in program.capability_dependencies if cap != OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict()
        malformed = (
            replace(program, capability_dependencies=deps, capability_closure=closure),
            replace(program, event_condition=None),
            replace(program, effects=({**choice, "player": "$context.controller"},)),
            replace(program, effects=({**choice, "effects": [{"op": "lose_life", "player": "$controller", "amount": 1}]},)),
        )
        for variant in malformed:
            runtime = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(runtime["strict"], runtime)
        mutation = "quorune.compiler.event_player_results.optional_opponent_creature_entry_loss_result"
        with patch(mutation, return_value=None):
            for name in ("Suture Priest", "Blood Seeker"):
                ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry)
                self.assertEqual(1, len(ir.material_residuals))

    def test_copied_entry_loss_uses_the_copy_controller_and_the_same_original_entry_player(self):
        game, source = self.position(808222550, "Blood Seeker")
        entrant = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        self.assert_closed(game, favor)
        self.start(game, mana={"C": 2, "G": 1, "R": 2})
        self.cast_for(game, "B", entrant, reserve={"C": 1, "R": 2})
        self.resolve_top(game)
        original, = game.state.stack
        self.assertEqual((source.object_id, "A", "B"),
                         (original.source_object_id, original.controller, original.context["controller"]))
        self.priority(game, "B")
        accepted = game.act("pilot:B", {"action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                                       "targets": [original.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual(("triggered_ability", "B", "B", original.ref),
                         (copied.kind, copied.controller, copied.context["controller"], copied.context["copied_from_stack"]))
        self.resolve(game)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        game = self.replay(game, load=True)
        self.choose(game, "apply", actor="B")
        self.assertEqual([40, 39, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.resolve(game)
        self.choose(game, "decline")
        self.assertEqual(39, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_optional_effect_handler_preserves_typed_errors_for_non_mapping_operands(self):
        context = SimpleNamespace(actor="A", stack_controller="A", query=None)
        with self.assertRaisesRegex(SemanticChoiceError, "Optional effect fields are malformed"):
            OptionalEffectHandler().prepare(None, context)
