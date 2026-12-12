from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class GroupedSubtypeArrivalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "grouped-subtype-arrival.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/second-ability-resolution-draw-cards.json",
            ROOT / "tests/fixtures/grouped-subtype-arrival-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("GroupedSubtypeArrivalTests", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_subtype_union_is_pinned_and_other_controlled_only(self):
        record = self.db.lookup("Valley Questcaller", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter")
        self.assertEqual({"all": [
            {"field": "subtypes", "op": "contains_any", "value": ["bat", "bird", "mouse", "rabbit"]},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]}, trigger.event_condition)
        for before, after in (("Mice", "Widgets"), ("Mice", "Bats"), ("and/or", "and"),
                              ("you control", "you own")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_source_and_unrelated_entry_do_nothing_then_three_simultaneous_rabbits_scry_once(self):
        game = self.session(61083428)
        source = self.add(game.engine, "Valley Questcaller", zone="hand")
        other = self.add(game.engine, "Expedition Envoy", zone="hand")
        rabbits = self.add(game.engine, "Hop to It", zone="hand")
        for card in (source, other, rabbits):
            self.assert_closed(game, card)
        self.prepare(game, mana={"W": 9, "C": 8})
        self.checkpoint(game)
        for spell in (source, other):
            self.cast(game, "A", spell)
            self.resolve_top(game)
            self.assertFalse(game.state.stack)
        self.cast(game, "A", rabbits)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        top = game.state.cards[game.state.players["A"].zones["library"][-1]]
        self.assertEqual([top.ref], decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        before = sum(event.code == "library.scry" for event in game.state.events)
        result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": [], "bottom": [top.ref]}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, sum(event.code == "library.scry" for event in game.state.events))
        self.replay(game, load=True)
