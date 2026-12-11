"""The new object returned by Splash Portal determines its one private draw."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_return_subtype_draw import CAPABILITY, FIELD, linked_subtype_draw_node_capabilities
from scripts.build_test_database import build_fixture_database


PORTAL = "Splash Portal"


class SplashPortalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "splash-portal-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "splash-portal.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(PORTAL, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_splash_portal_draws_for_the_returned_bird_but_not_the_former_frog(self):
        for turn_to_frog in (False, True):
            with self.subTest(turn_to_frog=turn_to_frog):
                game = self.session(311900 + int(turn_to_frog))
                portal = self.add(game.engine, PORTAL, zone="hand", ref="portal-source")
                subject = self.add(game.engine, "Grizzly Bears" if turn_to_frog else "Storm Crow", ref="portal-subject")
                transmute = self.add(game.engine, "Turn to Frog", zone="hand", ref="portal-transmute")
                self.assert_closed(game, portal)
                self.prepare(game, mana={"C": 1, "U": 2})
                self.checkpoint(game)
                if turn_to_frog:
                    self.cast_for(game, "A", transmute, [subject.ref], reserve={"U": 1})
                    self.assertIsNone(self.resolve(game))
                    self.assertIn("frog", game.engine._effective_type_parts(game.state.cards[subject.object_id])[1])
                original = subject.logical_object_id
                hand = len(game.state.players["A"].zones["hand"])
                self.cast_for(game, "A", portal, [subject.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                returned = game.state.cards[subject.object_id]
                self.assertEqual("battlefield", returned.zone)
                self.assertNotEqual(original, returned.logical_object_id)
                self.assertEqual(hand - int(turn_to_frog), len(game.state.players["A"].zones["hand"]))
                if turn_to_frog:
                    self.assertIn("bear", game.engine._effective_type_parts(returned)[1])
                    self.assertNotIn("frog", game.engine._effective_type_parts(returned)[1])
                self.replay(game, load=True)

    def test_splash_portal_rejects_a_changed_subtype_or_different_draw_receipt(self):
        card = self.db.lookup(PORTAL, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertIn(CAPABILITY, node.capability_dependencies)
        altered = replace(card, oracle_text=card.oracle_text.replace("Bird, Frog, Otter, or Rat", "Bird, Frog, Otter, or Bat"))
        self.assertNotEqual("exact", compile_card(altered).status)
        exile, returned, draw = node.effects
        self.assertEqual((), linked_subtype_draw_node_capabilities(
            (exile, returned, {**draw, FIELD: "blink:other-result"}), node.target_schema, node.mechanics,
        ))
