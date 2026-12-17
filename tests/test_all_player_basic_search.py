"""CR 608.2b, 608.2c and the printed all-player search ruling."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import all_player_basic_search as search
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AllPlayerBasicSearchTests(InheritedNativeFixture, unittest.TestCase):
    oracle = "f825c98f-a327-440b-8c0d-ebe02e23bfb7"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "all-player-search.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "artifact-mana-or-basic-land-search-cards.json",
            fixtures / "precons-finish-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Search round", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_collective_search_withdrawal_and_mutation(self):
        ir = self.assert_requires_capability(self.oracle, search.CAPABILITY)
        node, = [n for face in ir.faces for n in face.nodes if n.target_schema]
        self.assertEqual(node.target_schema["controller_relation"], "opponent")
        self.assertEqual(list(node.target_schema["supertypes_none"]), ["basic"])
        with patch.object(search, "template", return_value=None):
            denied = compile_oracle_card(self.db.by_oracle_id(self.oracle),
                                         capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", denied.status)
        for value in (True, 2, None):
            with self.assertRaises(ValueError):
                search.payload_dependencies({"op": "search", search.FIELD: value})

    def scene(self, name="Field of Ruin"):
        game = self.session(817825)
        source = self.add(game.engine, "Field of Ruin", ref="SOURCE")
        victim = self.add(game.engine, name, ref="VICTIM", seat="B")
        basic = self.add(game.engine, "Generic Bound Plains", seat="B", ref="BASIC")
        other = self.add(game.engine, "Skyline Cascade", seat="C", ref="OTHER")
        program = compile_best_available_card_program(
            self.db, self.db.by_oracle_id(self.oracle),
            semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(source.oracle_id, program.oracle_id)
        self.assertFalse(program.trust_closure["blockers"], program.trust_closure["blockers"])
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="A", active="A", mana={"C": 2})
        game.state.players["B"].mana_pool["C"] = 2
        self.checkpoint(game)
        return game, source, victim, basic, other

    def activate_land(self, game, source, target, *, legal=True):
        ability, = (a for a in game.engine._activated_abilities(source) if not a.mana_ability)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + source.controller, {
            "action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": [target.ref], "pay": "auto",
        })
        self.assertEqual(legal, result.ok, result.summary)
        if not legal:
            self.assertEqual(before, authoritative_state_hash(game.state))
        else:
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)

    def search_round(self, game):
        chosen = {}
        for seat in "ABCD":
            principal = "pilot:" + seat
            self.assertEqual([principal], list(game.pending_principals()))
            action, = game.packet(principal, full=True)["decision"]["legal_actions"]
            ref = action["choice_schema"]["legal_refs"][0]
            other = "pilot:D" if seat != "D" else "pilot:A"
            self.assertNotIn(json.dumps(ref), json.dumps(game.packet(other, full=True)))
            command = {"action_id": "choose", "search_cards": [] if seat == "C" else [ref]}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act(other, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            if seat != "C":
                chosen[seat] = next(card.object_id for card in game.state.cards.values() if card.ref == ref)
            result = game.act(principal, command)
            self.assertTrue(result.ok, result.summary)
            if seat != "D":
                self.assertTrue(all(game.state.cards[oid].zone == "library" for oid in chosen.values()))
            if seat == "B":
                game = self.replay(game, load=True)
        for seat, oid in chosen.items():
            card = game.state.cards[oid]
            self.assertEqual(("battlefield", seat, False), (card.zone, card.controller, card.tapped))
        return game

    def test_collective_search_private_round_and_replay(self):
        for name, zone in (("Field of Ruin", "graveyard"), ("Darksteel Citadel", "battlefield")):
            with self.subTest(name=name):
                game, source, victim, basic, _ = self.scene(name)
                self.activate_land(game, source, basic, legal=False)
                self.activate_land(game, source, source, legal=False)
                before = sum(event.code == "library.shuffle" for event in game.state.events)
                self.activate_land(game, source, victim)
                self.assertEqual(0, game.state.players["A"].mana_pool["C"])
                self.assertEqual("semantic.search", self.resolve(game).kind)
                self.assertEqual(zone, game.state.cards[victim.object_id].zone)
                game = self.search_round(game)
                self.assertEqual(before + 4, sum(event.code == "library.shuffle" for event in game.state.events))
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_collective_search_lost_target_skips_every_search(self):
        game, source, victim, _, other = self.scene()
        self.activate_land(game, source, victim)
        if game.pending_principals()[0] == "pilot:A":
            self.assertTrue(game.act("pilot:A", {"action_id": "pass"}).ok)
        self.activate_land(game, victim, other)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        game = self.search_round(game)
        before = sum(e.code in {"library.search", "library.shuffle"} for e in game.state.events)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, sum(e.code in {"library.search", "library.shuffle"} for e in game.state.events))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)
