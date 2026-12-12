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
from quorune.rules.announced_x_damage_protection import CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BanefireTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "banefire.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "banefire-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Banefire", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_banefire_announced_x_protects_the_spell_and_its_damage(self):
        for x, counter in ((4, True), (4, False), (5, True)):
            with self.subTest(x=x, counter=counter):
                game = self.session(61512680 + x)
                spell = self.add(game.engine, "Banefire", zone="hand")
                ward = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
                self.add(game.engine, "Generic Bound Plains", seat="B", ref="banefire-ward-mana")
                if counter:
                    counterspell = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                    for i in range(2):
                        self.add(game.engine, "Island", seat="B", ref=f"banefire-counter-mana-{i}")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": x, "R": 1})
                self.checkpoint(game)
                self.priority(game, "A")
                result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "x": x, "targets": ["B"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                original, = game.state.stack
                if counter:
                    self.cast_for(game, "B", counterspell, [original.ref])
                    self.resolve_top(game)
                    surviving = any(item.ref == original.ref for item in game.state.stack)
                    self.assertEqual(x >= 5, surviving)
                    if not surviving:
                        self.assertEqual(40, game.state.players["B"].life)
                        self.replay(game, load=True)
                        continue
                self.cast_for(game, "B", ward, ["B"])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(40 if x < 5 else 35, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_banefire_requires_the_exact_announced_x_protection_capability(self):
        record = self.db.by_oracle_id("5eff8a06-e0d6-435a-a7c0-db9f9d98636a")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_banefire_ignoring_high_x_is_detected(self):
        test = type(self)("test_banefire_announced_x_protects_the_spell_and_its_damage")
        with patch("_quorune_rules_native.native_protected_announced_x_is_high", return_value=False):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
