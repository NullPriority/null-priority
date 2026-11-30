"""Committed opponent entries, exact optional tap, and failed-payment token witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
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
from quorune.rules.entry_permanent_results import UNTAPPED_ENTRY_TAP_CAPABILITY
from scripts.build_test_database import build_fixture_database


class UntappedOpponentEntryTapOrTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "untapped-opponent-entry.sqlite3"
        fixture = ROOT / "tests/fixtures/untapped-opponent-entry-tap-or-token-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Entry tap witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Charismatic Conqueror")
        self.assert_closed(game, source)
        self.assertIn("vigilance", game.engine._combat_keywords(source))
        return game, source

    def start(self, game, *, active="B", mana=None):
        self.prepare(game, actor=active, active=active, mana=mana)
        self.checkpoint(game)

    def choose(self, game, choice):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["B"]), (decision.kind, decision.actors))
        schema = decision.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["tap", "decline"], schema["legal_values"])
        result = game.act("pilot:B", {"action_id": "choose", "choice": choice})
        self.assertTrue(result.ok, result.summary)

    def vampires(self, game, count):
        tokens = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.controller == "A"]
        self.assertEqual(count, len(tokens))
        for token in tokens:
            effective = game.engine._effective_card_data(token)
            types, subtypes, _ = game.engine._type_parts(effective["type_line"])
            self.assertEqual(({"creature"}, {"vampire"}), (types, subtypes))
            self.assertEqual(["W"], effective["colors"])
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                          for stat in ("power", "toughness")))
            self.assertIn("lifelink", game.engine._combat_keywords(token))

    def test_actual_conqueror_delegates_one_dual_type_entry_to_its_original_controller(self):
        game, source = self.position(75586301)
        entrant = self.add(game.engine, "Ornithopter", seat="B", zone="hand")
        take = self.add(game.engine, "Act of Treason", zone="hand")
        self.assert_closed(game, take)
        self.assert_closed(game, self.add(game.engine, "Vedalken Orrery"))
        game.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        self.start(game)
        self.cast_for(game, "B", entrant)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        queued = game.state.stack[-1]
        self.assertEqual(([], "B", False), (queued.targets, queued.context["controller"], queued.context["tapped"]))
        self.assertTrue({"artifact", "creature"}.issubset(queued.context["types"]))
        self.cast_for(game, "A", take, [entrant.ref])
        self.resolve_top(game)
        self.assertEqual("A", game.state.cards[entrant.object_id].controller)
        self.resolve(game)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        self.assertNotIn(private, json.dumps(game.packet("pilot:B", full=True)))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "choice": "tap"})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, "tap")
        self.assertTrue(game.state.cards[entrant.object_id].tapped)
        event, = (event for event in game.state.events
                  if event.code == "permanent.tap" and event.details["object"] == entrant.ref)
        self.assertEqual("B", event.actor)
        self.vampires(game, 0)
        self.replay(game, load=True)

    def test_actual_conqueror_excludes_own_and_replacement_tapped_entries(self):
        for mode in ("own", "tapped"):
            with self.subTest(mode=mode):
                game, source = self.position(75586310 + (mode == "tapped"))
                controller = "A" if mode == "own" else "B"
                entrant = self.add(game.engine, "Ornithopter", seat=controller, zone="hand")
                if mode == "tapped":
                    self.assert_closed(game, self.add(game.engine, "Kismet"))
                self.start(game, active=controller)
                self.cast_for(game, controller, entrant)
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
                self.assertEqual(mode == "tapped", game.state.cards[entrant.object_id].tapped)
                self.assertEqual(0, self.trigger_count(game, source))
                self.vampires(game, 0)
                self.replay(game, load=True)

    def test_actual_conqueror_orders_separate_choices_for_simultaneous_creatures(self):
        game, source = self.position(75586320)
        alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        self.assert_closed(game, alarm)
        self.start(game, mana={"C": 1, "W": 1})
        self.cast_for(game, "B", alarm)
        self.resolve_top(game)
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        items = [item for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(items))
        self.assertEqual({source.object_id}, {item.source_object_id for item in items})
        self.assertEqual(2, len({item.event_facts["card_object_identity"] for item in items}))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in items]})
        self.assertTrue(result.ok, result.summary)
        first = next(card for card in game.state.cards.values() if card.ref == game.state.stack[-1].context["card"])
        self.resolve(game)
        self.choose(game, "decline")
        self.vampires(game, 1)
        second = next(card for card in game.state.cards.values() if card.ref == game.state.stack[-1].context["card"])
        self.resolve(game)
        self.choose(game, "tap")
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.assertTrue(game.state.cards[second.object_id].tapped)
        self.vampires(game, 1)
        self.replay(game, load=True)

    def test_actual_conqueror_creates_a_token_when_the_original_entrant_cannot_tap(self):
        for mode in ("already_tapped", "returned"):
            with self.subTest(mode=mode):
                game, source = self.position(75586330 + (mode == "returned"))
                name = "Sol Ring" if mode == "already_tapped" else "Ornithopter"
                entrant = self.add(game.engine, name, seat="B", zone="hand")
                response = self.add(game.engine, "Cloudshift", seat="B", zone="hand") if mode == "returned" else None
                self.start(game, mana={"C": 1, "W": 1})
                self.cast_for(game, "B", entrant)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                original = game.state.stack[-1].context["card_object_identity"]
                if mode == "already_tapped":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer = next(action for action in actions if action.get("source") == entrant.ref)
                    result = game.act("pilot:B", {"action_id": offer["id"]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertTrue(game.state.cards[entrant.object_id].tapped)
                else:
                    self.cast_for(game, "B", response, [entrant.ref])
                    self.resolve_top(game)
                    self.assertEqual(2, self.trigger_count(game, source))
                    self.assertNotEqual(original, game.state.cards[entrant.object_id].logical_object_id)
                    self.resolve(game)
                    self.choose(game, "decline")
                    self.assertFalse(game.state.cards[entrant.object_id].tapped)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.vampires(game, 2 if mode == "returned" else 1)
                self.assertEqual(mode == "already_tapped", game.state.cards[entrant.object_id].tapped)
                self.replay(game, load=True)

    def test_entry_tap_binder_requires_the_original_chooser_condition_and_result(self):
        game, source = self.position(75586340)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if UNTAPPED_ENTRY_TAP_CAPABILITY in program.capability_dependencies)
        choice, = thaw_value(program.effects)
        after = thaw_value(program.event_condition)
        after["all"][-1]["value"] = True
        deps = tuple(cap for cap in program.capability_dependencies if cap != UNTAPPED_ENTRY_TAP_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict()
        invalid = (
            replace(program, capability_dependencies=deps, capability_closure=closure),
            replace(program, effects=({**choice, "player": "$controller"},)),
            replace(program, event_condition=after),
            replace(program, effects=({**choice, "then_by_choice": {"tap": [], "decline": []}},)),
        )
        for mutated in invalid:
            result = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        original = self.db.lookup(source.printed_name)
        with patch("quorune.compiler.tap_state_event_bindings.untapped_opponent_entry_binding", return_value=None):
            ir = compile_oracle_card(original, capability_registry=self.registry)
            self.assertEqual(1, len(ir.material_residuals))
