"""A Spacecraft's fixed damage follows its ordinary targeted destruction."""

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
from scripts.build_test_database import build_fixture_database


BATTLESHIP = "Extinguisher Battleship"


class ExtinguisherBattleshipTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "extinguisher-battleship-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "extinguisher-battleship.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(BATTLESHIP, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_extinguisher_battleship_follows_legal_destruction_with_its_ordinary_creature_damage(self):
        for respond in (False, True):
            with self.subTest(respond=respond):
                game = self.session(120608 + int(respond))
                source = self.add(game.engine, BATTLESHIP, zone="hand", ref="battleship-original")
                artifact = self.add(game.engine, "Sol Ring", seat="B", ref="battleship-artifact-target")
                bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="battleship-opposing-creature")
                own = self.add(game.engine, "Grizzly Bears", ref="battleship-controlled-creature")
                response = self.add(game.engine, "Shatter", seat="B", zone="hand", ref="battleship-response")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 12})
                game.state.players["B"].mana_pool.update({"C": 1, "R": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", source)
                self.target(game, "A", [artifact.ref])
                if respond:
                    self.cast_for(game, "B", response, [artifact.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                for creature in (bear, own):
                    self.assertEqual("battlefield" if respond else "graveyard", game.state.cards[creature.object_id].zone)
                self.replay(game, load=True)

    def test_extinguisher_battleship_keeps_the_original_damage_source_and_required_target(self):
        from _quorune_rules_native import OutcomeTemplates

        self.assertEqual("artifact", OutcomeTemplates.fixed_damage_source_kind("this Spacecraft"))
        self.assertIsNone(OutcomeTemplates.fixed_damage_source_kind("this planet"))
        card = self.db.lookup(BATTLESHIP, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
        self.assertEqual(("destroy", "damage_fixed_set"), tuple(effect["op"] for effect in trigger.effects))
        self.assertIn("resolution.effect_sequence.fixed_clauses", trigger.capability_dependencies)
        self.assertIn("permanent.destroy.effect", trigger.capability_dependencies)
        self.assertIn("damage.batch.fixed_set", trigger.capability_dependencies)
        self.assertEqual(("$source", 4, ("creature",)),
                         (trigger.effects[1]["source"], trigger.effects[1]["amount"],
                          tuple(trigger.effects[1]["groups"][0]["query"]["types_all"])))
        self.assertEqual((1, ("creature",)), (trigger.target_schema["count"], tuple(trigger.target_schema["types_none"])))
        mutation = replace(card, oracle_text=card.oracle_text.replace("Then this Spacecraft deals", "Then this planet deals"))
        changed = compile_oracle_card(mutation, **options)
        self.assertNotEqual("exact", changed.status)
