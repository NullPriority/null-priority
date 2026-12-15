"""Sunfall incubates once using its actual creature exiles, including zero."""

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
from quorune.rules.public_exile_result_model import CREATURE_EXILE_INCUBATE_CAPABILITY, PublicExileFollowup
from scripts.build_test_database import build_fixture_database


SUNFALL = "Sunfall"


class SunfallIncubationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "sunfall-incubation-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "sunfall.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SUNFALL, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_sunfall_counts_creature_tokens_and_still_creates_an_incubator_at_zero(self):
        for with_creatures in (False, True):
            with self.subTest(with_creatures=with_creatures):
                game = self.session(311780 + int(with_creatures))
                sunfall = self.add(game.engine, SUNFALL, zone="hand", ref="sunfall-card")
                ring = self.add(game.engine, "Sol Ring", seat="C", ref="sunfall-noncreature")
                if with_creatures:
                    physical = self.add(game.engine, "Grizzly Bears", seat="B", ref="sunfall-physical-creature")
                    alarm = self.add(game.engine, "Raise the Alarm", zone="hand", ref="sunfall-prelude")
                self.assert_closed(game, sunfall)
                self.prepare(game, mana={"C": 4, "W": 3})
                self.checkpoint(game)
                if with_creatures:
                    self.cast_for(game, "A", alarm)
                    self.assertIsNone(self.resolve(game))
                    soldiers = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                    self.assertEqual(2, len(soldiers))
                self.cast_for(game, "A", sunfall)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                token, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual("Incubator Token", game.engine.display_name(token.object_id))
                self.assertEqual("A", token.controller)
                self.assertEqual({"+1/+1": 3} if with_creatures else {}, token.counters)
                self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
                if with_creatures:
                    self.assertEqual("exile", game.state.cards[physical.object_id].zone)
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in soldiers))
                self.replay(game, load=True)

    def test_sunfall_rejects_altered_exile_scope_and_uses_an_incubate_instruction_at_zero(self):
        row = self.db.lookup(SUNFALL, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertIn(CREATURE_EXILE_INCUBATE_CAPABILITY, node.capability_dependencies)
        changed = replace(row, oracle_text=row.oracle_text.replace("Exile all creatures", "Exile all artifacts"))
        self.assertNotEqual("exact", compile_card(changed).status)
        followup = PublicExileFollowup.from_dict(node.effects[0]["followup"])
        (instruction,) = followup.from_committed_count(0).effects
        self.assertEqual(("incubate", 0, 1), (instruction["op"], instruction["amount"], instruction["repetitions"]))
        with self.assertRaises(ValueError):
            followup.from_committed_count(True)
