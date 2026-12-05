from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import PublicQueryAmountSpec
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TreasureAttackDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests" / "fixtures"
        database = Path(cls.temporary.name) / "source-attack-treasure.sqlite3"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "smaug-treasure-damage-cards.json"],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Controlled Treasure damage",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_original_treasure_count_requires_the_source_attack(self):
        card = self.db.lookup("Smaug the Magnificent", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(card, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        trigger, = (node for node in compiled.faces[0].nodes if node.event == "creature.attacks")
        damage, = trigger.effects
        quantity = PublicQueryAmountSpec.from_dict(damage["amount"]).quantity
        self.assertEqual(("battlefield",), quantity.query.zones)
        self.assertEqual(("artifact",), quantity.query.types_all)
        self.assertEqual(("treasure",), quantity.query.subtypes_all)
        self.assertIsNone(quantity.query.token)
        self.assertEqual(("damage", "$source", "$target.0"),
                         (damage["op"], damage["source"], damage["target"]))
        for changed in ("Whenever a creature you control attacks", "Whenever another creature attacks"):
            other = replace(card, oracle_text=card.oracle_text.replace("Whenever Smaug attacks", changed))
            self.assertNotEqual("exact", compile_oracle_card(other, **options).status)
        with patch("_quorune_rules_native.native_attack_treasure_damage_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_treasures_are_counted_at_resolution_with_ordinary_targeting_and_replay(self):
        for survive in (False, True):
            with self.subTest(surviving_nontoken=survive):
                game = self.session(7960100 + survive)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Smaug the Magnificent")
                removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                for index in range(2):
                    self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"disenchant-plains-{index}")
                if survive:
                    self.add(game.engine, "Goldhound")
                treasure, = game.engine.create_token(
                    "A", name="Treasure", characteristics={"type_line": "Token Artifact — Treasure"},
                )
                game.engine.create_token("B", name="Treasure", characteristics={"type_line": "Token Artifact — Treasure"})
                game.engine.create_token("A", name="Treasure", characteristics={"type_line": "Token Artifact — Food"})
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)

                self.attack(game, [(source, "C")])
                self.target(game, "A", ["D"])
                self.cast(game, "B", removal, [treasure])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 - int(survive), game.state.players["D"].life)
                self.assertEqual(40, game.state.players["C"].life)
                self.replay(game, load=True)
