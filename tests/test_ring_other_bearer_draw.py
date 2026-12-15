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


class RingOtherBearerDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "ring-other-bearer-draw.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/ring-original-cards.json",
            ROOT / "tests/fixtures/ring-other-bearer-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("RingOtherBearerDrawTests", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_only_the_printed_source_and_completed_choice_qualify(self):
        record = self.db.lookup("Gandalf, Friend of the Shire", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "player.ring_tempted")
        self.assertEqual({"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "creature_chosen", "op": "eq", "value": True},
            {"field": "chosen_bearer", "op": "ne", "value": "$source.ref"},
        ]}, trigger.event_condition)
        for before, after in (("Gandalf", "Another Wizard"), ("you chose", "you control"),
                              ("draw a card", "draw two cards")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_birthday_escape_draws_one_additional_card_only_for_another_chosen_creature(self):
        for choose_source in (False, True):
            with self.subTest(choose_source=choose_source):
                game = self.session(701054271 + int(choose_source))
                source = self.add(game.engine, "Gandalf, Friend of the Shire")
                other = self.add(game.engine, "Grizzly Bears")
                spell = self.add(game.engine, "Birthday Escape", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"U": 3})
                self.checkpoint(game)
                before = len(game.state.players["A"].draw_history)
                self.cast(game, "A", spell)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
                game = self.replay(game, load=True)
                choice = source if choose_source else other
                result = game.act("pilot:A", {"action_id": "choose", "objects": [choice.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + (1 if choose_source else 2), len(game.state.players["A"].draw_history))
                self.replay(game, load=True)
