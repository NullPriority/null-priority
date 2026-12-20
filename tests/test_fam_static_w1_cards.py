"""Family D Wave 1: plural 'with counters on them' continuous query (Winged Hive Tyrant + siblings)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.public_state_queries import fixed_characteristic_battlefield_query_subject
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamilyStaticWave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-w1.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-w1-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D Wave 1 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_fam_static_w1_requires_capability(self, record, capability_id):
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
        self.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_fam_static_w1_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Winged Hive Tyrant", 2, "state_query.permanent.any_counter"),
            ("Tyrant Guard", 2, "state_query.permanent.any_counter"),
            ("Bulwark Ox", 2, "state_query.permanent.any_counter"),
            ("Kulrath Knight", 2, "state_query.permanent.any_counter"),
        )
        for name, min_programs, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertGreaterEqual(len(programs), min_programs)
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_fam_static_w1_requires_capability(record, required_cap)

    def test_fam_static_w1_negative_query_guards(self):
        parsed = fixed_characteristic_battlefield_query_subject(
            "Other creatures you control with counters on them"
        )
        self.assertIsNotNone(parsed)
        relation, query, exclude_source = parsed
        self.assertEqual("source_controller", relation)
        self.assertTrue(exclude_source)
        self.assertEqual(1, query.state_predicate.minimum_total_counter_count)
        self.assertIsNone(
            fixed_characteristic_battlefield_query_subject(
                "Other creatures you control with two or more counters on them"
            )
        )
        self.assertIsNone(
            fixed_characteristic_battlefield_query_subject(
                "Other creatures you control with no counters on them"
            )
        )

    def test_fam_static_w1_winged_hive_tyrant_grants_flying_and_haste_to_other_countered_own_creatures_and_replays(self):
        game = self.session(71610101)
        game.state.config.semantic_policy = "trusted_only"
        tyrant = self.add(game.engine, "Winged Hive Tyrant", seat="A", ref="tyrant")
        self.assert_closed(game, tyrant)
        own_ctr = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-ctr")
        own_plain = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-plain")
        opp_ctr = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-ctr")
        tyrant.counters["+1/+1"] = 1
        own_ctr.counters["+1/+1"] = 1
        opp_ctr.counters["+1/+1"] = 1
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        def kws(card):
            return {k.casefold() for k in game.engine._combat_keywords(game.state.cards[card.object_id])}

        # Positive: other own creature with a counter gains flying and haste.
        self.assertIn("flying", kws(own_ctr))
        self.assertIn("haste", kws(own_ctr))
        # Negative 1: other own creature with 0 counters does not gain either.
        self.assertNotIn("flying", kws(own_plain))
        self.assertNotIn("haste", kws(own_plain))
        # Negative 2: Winged Hive Tyrant's static grant excludes itself ("Other creatures").
        tyrant_programs = generated_programs(
            self.db,
            self.db.lookup("Winged Hive Tyrant", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        grant = next(p for p in tyrant_programs if p.handlers)
        self.assertTrue(grant.handlers[0]["condition"]["exclude_source"])
        # Negative 3: opponent creature with a counter does not gain either.
        self.assertNotIn("flying", kws(opp_ctr))
        self.assertNotIn("haste", kws(opp_ctr))
        # Dynamic removal: removing the counter removes flying and haste immediately.
        game.state.cards[own_ctr.object_id].counters.clear()
        self.assertNotIn("flying", kws(own_ctr))
        self.assertNotIn("haste", kws(own_ctr))
        game.state.cards[own_ctr.object_id].counters["+1/+1"] = 1
        self.assertIn("flying", kws(own_ctr))
        self.assertIn("haste", kws(own_ctr))

        self.replay(game, load=True)
