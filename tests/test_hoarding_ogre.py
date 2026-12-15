"""An actual Ogre attack resolves one retained roll into its Treasure table."""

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
from quorune.rules.die_roll_token_count import ATTACK_TREASURE_CAPABILITY, FIELD, die_token_count_node_capabilities
from scripts.build_test_database import build_fixture_database


OGRE = "Hoarding Ogre"


class HoardingOgreTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "hoarding-ogre-cards.json"]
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
        path = folder / "hoarding-ogre.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(OGRE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_hoarding_ogre_normal_attack_roll_feeds_ordinary_treasure_creation_and_doubling(self):
        for doubled in (False, True):
            with self.subTest(doubled=doubled):
                game = self.session(706200 + int(doubled))
                source = self.add(game.engine, OGRE, ref="hoarding-attack")
                source.acquired_control_turn_count = -1
                if doubled:
                    self.assert_closed(game, self.add(game.engine, "Doubling Season", ref="hoarding-doubling"))
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "C")])
                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                trigger, = tuple(game.state.stack)
                self.assertEqual(("creature.attacks", ()), (trigger.context["event"], tuple(trigger.targets)))
                self.assertFalse(any(event.code == "die.roll" for event in game.state.events))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                roll, = (event for event in game.state.events if event.code == "die.roll")
                result = roll.details["result"]
                self.assertEqual((20, trigger.ref, "A"), (roll.details["sides"], roll.details["stack"], roll.actor))
                self.assertIn(result, range(1, 21))
                quantity = 1 + int(result >= 10) + int(result == 20)
                treasures = [card for card in game.state.cards.values()
                             if card.is_token and card.zone == "battlefield"
                             and "treasure" in game.engine._effective_type_parts(card)[1]]
                self.assertEqual(quantity * (2 if doubled else 1), len(treasures))
                self.assertTrue(all(card.controller == "A" for card in treasures))
                self.replay(game, load=True)

    def test_hoarding_ogre_exact_row_boundaries_and_incomplete_or_mutated_tables(self):
        from _quorune_rules_native import OutcomeTemplates

        results = (0, 1, 9, 10, 19, 20, 21)
        self.assertEqual((0, 1, 1, 2, 2, 3, 0),
                         tuple(OutcomeTemplates.attack_treasure_d20_quantity(value) for value in results))
        card = self.db.lookup(OGRE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertIn(ATTACK_TREASURE_CAPABILITY, node.capability_dependencies)
        self.assertEqual(card.oracle_text.strip(), node.text.strip())
        for old, new in (("1—9", "1—8"), ("two Treasure", "one Treasure"), ("attacks", "blocks")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(ATTACK_TREASURE_CAPABILITY in ability.capability_dependencies
                                 for face in changed.faces for ability in face.nodes))
        effect, = node.effects
        self.assertEqual((), die_token_count_node_capabilities(
            ({**effect, "quantity": {FIELD: True}},), None, node.mechanics, None,
        ))
