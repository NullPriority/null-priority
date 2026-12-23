"""Complete P1 Ozai, the Phoenix King and bonus Omnath, Locus of the Void (total unspent mana)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.characteristic_fragments import (
    CharacteristicFragmentError,
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
    PowerToughnessCalculation,
    QueryCharacteristicModifierSpec,
)
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class FamTailP1OzaiTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-ozai.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-ozai.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-ozai fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 10), DeckEntry("Mountain", 10), DeckEntry("Swamp", 10)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def _keywords(self, game, card):
        data = game.engine._effective_card_data(game.state.cards[card.object_id])
        return {kw.casefold() for kw in data.get("keywords", ())}

    def test_fam_tail_p1_ozai_and_omnath_void_compile_exact_trusted_and_fail_closed(self):
        for name, expected_count in (("Ozai, the Phoenix King", 5), ("Omnath, Locus of the Void", 3)):
            with self.subTest(card=name):
                rec = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                progs = generated_programs(
                    self.db, rec, capability_registry=self.registry,
                    capability_profile="commander_review", trust_level="trusted",
                )
                self.assertEqual(expected_count, len(progs))
                self.assertTrue(all(p.trust_level == "trusted" for p in progs))
                for cap in ("continuous.characteristics.query_count_modifier", "mana.pool.static_color_retention", "quantity_expression.controller_unspent_green_mana"):
                    demoted = self._demoted_registry(cap)
                    self.assertNotEqual("exact", compile_oracle_card(rec, capability_registry=demoted, capability_profile="commander_review").status)

    def test_fam_tail_p1_ozai_negative_quantity_guards(self):
        q = CharacteristicQuantitySpec(CharacteristicQuantityScope.CONTROLLER_UNSPENT_MANA, schema_version=4)
        with self.assertRaises(CharacteristicFragmentError):
            QueryCharacteristicModifierSpec(
                quantity=q, calculation=PowerToughnessCalculation.PER_MATCHING_OBJECT, power=2, toughness=2,
            )
        with self.assertRaises(CharacteristicFragmentError):
            QueryCharacteristicModifierSpec(
                quantity=q, calculation=PowerToughnessCalculation.FIXED_IF_THRESHOLD,
                power=1, toughness=1, minimum_count=6, add_abilities=("Flying",),
            )
        with self.assertRaises(CharacteristicFragmentError):
            QueryCharacteristicModifierSpec(
                quantity=q, calculation=PowerToughnessCalculation.FIXED_IF_THRESHOLD,
                power=0, toughness=0, minimum_count=0, add_abilities=("Flying",),
            )

    def test_fam_tail_p1_ozai_live_threshold_red_retention_and_replay(self):
        game = self.session(71300701)
        game.state.config.semantic_policy = "trusted_only"
        ozai = self.add(game.engine, "Ozai, the Phoenix King", seat="A", ref="ozai")
        self.assert_closed(game, ozai)
        # Below threshold (5 unspent mana): no flying, no indestructible.
        self.prepare(game, actor="A", active="A", mana={"U": 2, "G": 2, "C": 1})
        self.assertNotIn("flying", self._keywords(game, ozai))
        self.assertNotIn("indestructible", self._keywords(game, ozai))

        # At threshold (6 mixed unspent mana): gains flying and indestructible.
        game.state.players["A"].mana_pool["B"] += 1
        self.assertIn("flying", self._keywords(game, ozai))
        self.assertIn("indestructible", self._keywords(game, ozai))
        self.checkpoint(game)

        # Crossing step boundary converts all 6 mixed mana to red, so Ozai KEEPS flying and indestructible.
        self.until(game, lambda s: s.state.phase == "combat")
        self.assertEqual(6, game.state.players["A"].mana_pool["R"])
        self.assertEqual(6, sum(game.state.players["A"].mana_pool.values()))
        self.assertIn("flying", self._keywords(game, ozai))
        self.assertIn("indestructible", self._keywords(game, ozai))
        self.replay(game, load=True)

        # Spending down below 6 removes both keywords immediately.
        game.state.players["A"].mana_pool["R"] = 5
        self.assertNotIn("flying", self._keywords(game, ozai))
        self.assertNotIn("indestructible", self._keywords(game, ozai))

    def test_fam_tail_omnath_locus_of_the_void_live_stats_and_replay(self):
        game = self.session(71300702)
        game.state.config.semantic_policy = "trusted_only"
        omnath = self.add(game.engine, "Omnath, Locus of the Void", seat="A", ref="omnath-void")
        self.assert_closed(game, omnath)
        base_p = game.engine._numeric_stat(omnath.object_id, "power")
        base_t = game.engine._numeric_stat(omnath.object_id, "toughness")
        self.prepare(game, actor="A", active="A", mana={"G": 1, "R": 2, "C": 1})
        self.assertEqual(base_p + 4, game.engine._numeric_stat(omnath.object_id, "power"))
        self.assertEqual(base_t + 4, game.engine._numeric_stat(omnath.object_id, "toughness"))
        self.checkpoint(game)
        self.until(game, lambda s: s.state.phase == "combat")
        self.assertEqual(4, game.state.players["A"].mana_pool["C"])
        self.assertEqual(base_p + 4, game.engine._numeric_stat(omnath.object_id, "power"))
        self.assertEqual(base_t + 4, game.engine._numeric_stat(omnath.object_id, "toughness"))
        self.replay(game, load=True)
