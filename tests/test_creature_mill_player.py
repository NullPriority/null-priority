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
from quorune.rules.committed_nonland_mill import CREATURE_MILL_EVENT
from scripts.build_test_database import build_fixture_database


class CreatureMillPlayerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "creature-mill-player.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/each-player-mill-cards.json",
            ROOT / "tests/fixtures/creature-mill-player-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Individual player mill results", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_creature_mill_event_keeps_its_per_player_group_and_fixed_token(self):
        record = self.db.lookup("Zellix, Sanity Flayer", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == CREATURE_MILL_EVENT)
        self.assertIn("zone.mill.committed_public_cards", node.capability_dependencies)
        self.assertEqual(1, node.effects[0]["quantity"])
        for before, after in (("a player mills", "an opponent mills"), ("one or more", "exactly two"),
                              ("creature cards", "land cards")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after, 1))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_simultaneous_mill_creates_one_token_per_qualifying_player_not_per_creature(self):
        for index, seats in enumerate(((), ("B", "B"), ("A", "B", "B"))):
            with self.subTest(seats=seats):
                game = self.session(611813 + index)
                source = self.add(game.engine, "Zellix, Sanity Flayer")
                spell = self.add(game.engine, "Sibsig Host", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, spell)
                self.add(game.engine, "Unsummon", seat="C", zone="library", ref="milled-nonland")
                creatures = [self.add(game.engine, "Grizzly Bears", seat=seat, zone="library", ref=f"milled-{i}")
                             for i, seat in enumerate(seats)]
                self.prepare(game, mana={"B": 1, "C": 4})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.resolve_top(game)
                self.resolve_top(game)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in creatures))
                if len(set(seats)) > 1:
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                    self.assertEqual(len(set(seats)), len(refs))
                    result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual(len(set(seats)), self.trigger_count(game, source))
                self.assertEqual(set(seats), {item.context["player"] for item in game.state.stack})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(len(set(seats)), len(tokens))
                for token in tokens:
                    data = game.engine._effective_card_data(token)
                    self.assertEqual("A", token.controller)
                    self.assertEqual(("Horror Token", "1", "1"), (data["name"], data["power"], data["toughness"]))
                    self.assertEqual(["B"], data["colors"])
                self.replay(game, load=True)
