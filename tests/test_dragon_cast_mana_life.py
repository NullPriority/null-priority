"""The original mana unit triggers life only when spent on a Dragon creature spell."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_spend_rules import DRAGON_LIFE_GAIN_MANA_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Scaled Nurturer"


class DragonCastManaLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "dragon-cast-mana-life.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/dragon-cast-mana-life-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Dragon cast mana", [DeckEntry(commander, 1, "commander"),
                                                       DeckEntry("Plains", 30)], [commander])

    def test_exact_delayed_mana_spend_tail_under_each_profile(self):
        record = self.db.lookup(CARD, fuzzy=False)
        traditional = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="traditional",
        )
        self.assertNotEqual("exact", traditional.status)
        self.assertTrue(traditional.material_residuals)
        for profile in ("commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn(DRAGON_LIFE_GAIN_MANA_CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.is_dragon_cast_life_gain_mana_tail", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_mana_payment_only_triggers_on_dragon_and_keeps_departed_producer(self):
        for dragon in (False, True):
            with self.subTest(dragon=dragon):
                game = self.session(62948900 + int(dragon))
                source = self.add(game.engine, CARD, ref="dragon-mana-source")
                creature = self.add(game.engine, "Shivan Dragon" if dragon else "Grizzly Bears",
                                    zone="hand", ref="dragon-mana-paid-spell")
                murder = self.add(game.engine, "Murder", zone="hand", seat="B", ref="dragon-mana-source-removal")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3, "R": 2} if dragon else {"C": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)

                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = [row for row in rows if row["id"].startswith(f"activate:{source.ref}:")]
                result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                self.assertEqual(40, game.state.players["A"].life)
                self.assertFalse(game.state.stack)
                original = source.logical_object_id
                if dragon:
                    self.cast_for(game, "B", murder, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.cast(game, "A", creature)
                self.assertEqual(0, game.state.players["A"].mana_pool.get("G", 0))
                paid_triggers = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(int(dragon), len(paid_triggers))
                if dragon:
                    self.assertEqual(original, paid_triggers[0].context["source_logical_object_id"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(42 if dragon else 40, game.state.players["A"].life)
                self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
                self.replay(game, load=True)
