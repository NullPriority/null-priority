"""Legion's Landing transforms from one qualifying committed attack declaration."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


LANDING = "Legion's Landing"
FORT = "Adanto, the First Fort"
COMMANDER = "Isamaru, Hound of Konda"


class LegionsLandingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER, "Grizzly Bears"},
        }
        files = [ROOT / "tests/fixtures/legions-landing-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "legions-landing.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(LANDING, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_legions_landing_transforms_once_for_three_attackers_across_opponents(self):
        for size in (2, 3):
            with self.subTest(size=size):
                game = self.session(2053280 + size)
                source = self.add(game.engine, LANDING, zone="hand", ref="landing-original")
                attackers = [self.add(game.engine, "Grizzly Bears", ref=f"landing-attacker-{index}")
                             for index in range(3)]
                for attacker in attackers:
                    attacker.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", source)
                self.settle(game)
                original = game.state.cards[source.object_id]
                self.assertEqual(LANDING, game.engine._effective_card_data(original)["name"])
                incarnation = original.logical_object_id
                vampire, = (card for card in game.state.cards.values()
                            if card.zone == "battlefield" and card.is_token)
                self.assertIn("lifelink", game.engine._combat_keywords(vampire))
                self.attack(game, list(zip(attackers[:size], "BCD", strict=False)))
                expected = int(size == 3)
                self.assertEqual(expected, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.settle(game)
                card = game.state.cards[source.object_id]
                self.assertEqual(FORT if expected else LANDING, game.engine._effective_card_data(card)["name"])
                self.assertEqual(("battlefield", incarnation, expected),
                                 (card.zone, card.logical_object_id, card.transform_count))
                self.replay(game, load=True)

    def test_legions_landing_requires_the_original_grouped_declaration_and_self_transform(self):
        import _quorune_rules_native as native

        card = self.db.lookup(LANDING, fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for face in ir.faces for node in face.nodes if node.event == "creature.attacks")
        self.assertEqual({"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "attacker_count", "op": "gte", "value": 3},
        ]}, trigger.event_condition)
        effect, = trigger.effects
        self.assertEqual(("transform", "$source.zone_object", "$source.transform_count"),
                         (effect["op"], effect["card"], effect["expected_transform_count"]))
        native_match = native.native_controller_attack_batch_binding
        self.assertIsNone(native_match("When you attack with two or more creatures, transform this permanent."))
        with patch.object(native, "native_controller_attack_batch_binding", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)
