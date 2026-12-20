"""Family D Wave 4: total source-counter threshold (source_total_counters_at_least)
for Ezio, Brash Novice (exact) + Warden of the Inner Sky, Hero of Bretagard,
and Gavel of the Righteous static abilities.
"""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_characteristic_settings import fixed_characteristic_setting_handler
from quorune.compiler.program_generation import generated_programs
from quorune.continuous_conditions import (
    FixedPublicStateConditionError,
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamilyStaticWave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-w4.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-w4-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D Wave 4 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_fam_static_w4_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual(
            "exact",
            ir.status,
            f"{record.name} should fail closed without {capability_id}",
        )
        self.assertTrue(ir.material_residuals)

    def test_fam_static_w4_ezio_exact_and_three_siblings_trusted_and_fail_closed(self):
        ezio = self.db.lookup("Ezio, Brash Novice", fuzzy=False)
        ir = compile_oracle_card(
            ezio,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db,
            ezio,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        self._assert_fam_static_w4_requires_capability(
            ezio, "continuous.characteristics.fixed_public_setting"
        )
        self._assert_fam_static_w4_requires_capability(
            ezio, "continuous.characteristics.fixed_public_state"
        )

        # Siblings: static abilities compile trusted with source_total_counters_at_least.
        def static_conds(name):
            rec = self.db.lookup(name, fuzzy=False)
            progs = generated_programs(
                self.db,
                rec,
                capability_registry=self.registry,
                capability_profile="commander_review",
                trust_level="trusted",
            )
            return [
                (p.trust_level, p.handlers[0]["source_condition"])
                for p in progs
                if p.event == "characteristics.evaluate"
                and p.handlers[0].get("source_condition")
            ]

        warden_conds = static_conds("Warden of the Inner Sky")
        self.assertEqual(1, len(warden_conds))
        self.assertEqual("trusted", warden_conds[0][0])
        self.assertEqual("source_total_counters_at_least", warden_conds[0][1]["kind"])
        self.assertEqual(3, warden_conds[0][1]["amount"])
        self.assertIsNone(warden_conds[0][1]["counter_name"])

        hero_conds = static_conds("Hero of Bretagard")
        self.assertEqual(2, len(hero_conds))
        self.assertTrue(all(t == "trusted" for t, _ in hero_conds))
        self.assertEqual({5, 10}, {c["amount"] for _, c in hero_conds})
        self.assertTrue(
            all(c["kind"] == "source_total_counters_at_least" and c["counter_name"] is None for _, c in hero_conds)
        )

        gavel_conds = static_conds("Gavel of the Righteous")
        self.assertEqual(1, len(gavel_conds))
        self.assertEqual("trusted", gavel_conds[0][0])
        self.assertEqual("source_total_counters_at_least", gavel_conds[0][1]["kind"])
        self.assertEqual(4, gavel_conds[0][1]["amount"])
        self.assertIsNone(gavel_conds[0][1]["counter_name"])

    def test_fam_static_w4_negative_total_counter_guards(self):
        spec = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST,
            amount=2,
        )
        self.assertEqual(spec, FixedPublicStateConditionSpec.from_dict(spec.to_dict()))
        # Zero threshold fails closed.
        with self.assertRaises(FixedPublicStateConditionError):
            FixedPublicStateConditionSpec(
                FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST,
                amount=0,
            )
        # Named counter cannot be attached to total-counter condition.
        with self.assertRaises(FixedPublicStateConditionError):
            FixedPublicStateConditionSpec(
                FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST,
                amount=2,
                counter_name="+1/+1",
            )
        # Existing named-counter condition still requires counter_name.
        with self.assertRaises(FixedPublicStateConditionError):
            FixedPublicStateConditionSpec(
                FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
                amount=2,
                counter_name=None,
            )
        # Parser rejects zero threshold.
        self.assertIsNone(
            fixed_characteristic_setting_handler(
                "As long as Ezio has 0 counters on it, it has first strike and is an Assassin in addition to its other types.",
                source_name="Ezio, Brash Novice",
            )
        )

    def test_fam_static_w4_ezio_mixed_counters_live_and_replay(self):
        game = self.session(71640101)
        game.state.config.semantic_policy = "trusted_only"
        ezio = self.add(game.engine, "Ezio, Brash Novice", seat="A", ref="ezio")
        self.assert_closed(game, ezio)
        self.prepare(game, actor="A", active="A", mana={})

        def read_ezio():
            _, subtypes, _ = game.engine._effective_type_parts(
                game.state.cards[ezio.object_id]
            )
            kws = {
                k.casefold()
                for k in game.engine._combat_keywords(game.state.cards[ezio.object_id])
            }
            return ({s.casefold() for s in subtypes}, kws)

        # 0 counters: Human only, no first strike.
        subtypes_0, kws_0 = read_ezio()
        self.assertIn("human", subtypes_0)
        self.assertNotIn("assassin", subtypes_0)
        self.assertNotIn("first strike", kws_0)

        # 1 counter: still below threshold (2).
        game.state.cards[ezio.object_id].counters["+1/+1"] = 1
        subtypes_1, kws_1 = read_ezio()
        self.assertNotIn("assassin", subtypes_1)
        self.assertNotIn("first strike", kws_1)

        # 2 MIXED counters (1 +1/+1 + 1 charge = 2 total): Assassin + first strike!
        game.state.cards[ezio.object_id].counters["charge"] = 1
        subtypes_2, kws_2 = read_ezio()
        self.assertTrue({"human", "assassin"} <= subtypes_2)
        self.assertIn("first strike", kws_2)

        self.checkpoint(game)
        self.replay(game, load=True)

    def test_fam_static_w4_warden_hero_gavel_thresholds_and_replay(self):
        game = self.session(71640202)
        game.state.config.semantic_policy = "trusted_only"
        warden = self.add(game.engine, "Warden of the Inner Sky", seat="A", ref="warden")
        hero = self.add(game.engine, "Hero of Bretagard", seat="A", ref="hero")
        gavel = self.add(game.engine, "Gavel of the Righteous", seat="A", ref="gavel")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", ref="bears")
        attach_objects(
            game.state.cards,
            game.state.cards[gavel.object_id],
            game.state.cards[bears.object_id],
            source_timestamp=game.engine._next_zone_timestamp(),
        )
        self.prepare(game, actor="A", active="A", mana={})

        def kws_of(card):
            return {
                k.casefold()
                for k in game.engine._combat_keywords(game.state.cards[card.object_id])
            }

        def subtypes_of(card):
            _, subtypes, _ = game.engine._effective_type_parts(
                game.state.cards[card.object_id]
            )
            return {s.casefold() for s in subtypes}

        # Warden: 2 mixed -> plain; 3 mixed -> flying + vigilance.
        game.state.cards[warden.object_id].counters.update({"charge": 1, "oil": 1})
        self.assertFalse({"flying", "vigilance"} & kws_of(warden))
        game.state.cards[warden.object_id].counters["+1/+1"] = 1
        self.assertTrue({"flying", "vigilance"} <= kws_of(warden))

        # Hero: 4 mixed -> plain; 5 mixed -> flying + Angel; 10 mixed -> + indestructible + God.
        game.state.cards[hero.object_id].counters.update({"charge": 2, "oil": 2})
        self.assertNotIn("flying", kws_of(hero))
        self.assertNotIn("angel", subtypes_of(hero))
        game.state.cards[hero.object_id].counters["+1/+1"] = 1
        self.assertIn("flying", kws_of(hero))
        self.assertIn("angel", subtypes_of(hero))
        self.assertNotIn("indestructible", kws_of(hero))
        self.assertNotIn("god", subtypes_of(hero))
        game.state.cards[hero.object_id].counters["+1/+1"] = 6
        self.assertTrue({"flying", "indestructible"} <= kws_of(hero))
        self.assertTrue({"angel", "god"} <= subtypes_of(hero))

        # Gavel on Grizzly Bears: 3 mixed -> no double strike; 4 mixed -> double strike!
        game.state.cards[gavel.object_id].counters.update({"charge": 2, "oil": 1})
        self.assertNotIn("double strike", kws_of(bears))
        game.state.cards[gavel.object_id].counters["charge"] = 3
        self.assertIn("double strike", kws_of(bears))

        self.checkpoint(game)
        self.replay(game, load=True)
