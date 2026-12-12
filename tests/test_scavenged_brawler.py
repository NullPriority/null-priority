import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.graveyard_counter_batch import CAPABILITY
from quorune.semantic_runtime.intents import PlaceCounterBatchIntent
from scripts.build_test_database import build_fixture_database


class ScavengedBrawlerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "scavenged-brawler.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "scavenged-brawler-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Scavenged Brawler", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_brawler_pays_from_graveyard_and_places_all_five_counter_kinds(self):
        for scales in (False, True):
            with self.subTest(scales=scales):
                game = self.session(70442300 + scales)
                brawler = self.add(game.engine, "Scavenged Brawler", zone="graveyard")
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                if scales:
                    self.add(game.engine, "Hardened Scales", seat="B")
                self.assert_closed(game, brawler)
                self.prepare(game, mana={"C": 5})
                self.checkpoint(game)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in actions if row["id"].startswith("activate:" + brawler.ref + ":"))
                result = game.act("pilot:A", {"action_id": action["id"], "targets": [creature.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("exile", game.state.cards[brawler.object_id].zone)
                self.assertFalse(game.state.cards[creature.object_id].counters)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                actual = game.state.cards[creature.object_id]
                self.assertEqual({"+1/+1": 5 if scales else 4, "flying": 1, "vigilance": 1, "trample": 1, "lifelink": 1},
                                 dict(actual.counters))
                self.assertTrue({"flying", "vigilance", "trample", "lifelink"} <= set(game.engine._combat_keywords(actual)))
                self.replay(game, load=True)

    def test_brawler_five_kind_result_requires_the_graveyard_exile_capability(self):
        record = self.db.by_oracle_id("d895863e-a3c5-4e1f-bd28-e47a8717bbd0")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_brawler_losing_the_five_kind_scope_is_detected(self):
        original = PlaceCounterBatchIntent.__post_init__

        def reject_extended(intent):
            if intent.graveyard_cost:
                raise ValueError("Five-kind graveyard scope omitted")
            return original(intent)

        test = type(self)("test_brawler_pays_from_graveyard_and_places_all_five_counter_kinds")
        with patch.object(PlaceCounterBatchIntent, "__post_init__", reject_extended):
            result = test.run()
        self.assertEqual(2, len(result.failures), result.errors)
        self.assertFalse(result.errors)
