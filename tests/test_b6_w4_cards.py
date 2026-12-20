"""Batch 6 Wave 4: Rhoda, Geist Avenger and Shard of the Void Dragon."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.tap_state import dispatch_tap_state_occurrence
from scripts.build_test_database import build_fixture_database


class Batch6Wave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6-w4.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b6-w4-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 6 Wave 4 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_b6_w4_requires_capability(self, record, capability_id):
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

    def test_b6_w4_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Rhoda, Geist Avenger", 4, "trigger.event.normalized_public_action"),
            ("Shard of the Void Dragon", 3, "trigger.event.normalized_zone_change"),
        )
        for name, program_count, required_cap in cases:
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
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_b6_w4_requires_capability(record, required_cap)

    def test_b6_w4_negative_trigger_binding_guards(self):
        self.assertIsNone(
            fixed_counter_trigger_binding(
                "Whenever a creature an opponent controls becomes tapped, if it isn't being declared as an attacker, put two +1/+1 counters on Rhoda.",
                card_name="Rhoda, Geist Avenger",
            )
        )
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "Whenever an artifact is put into a graveyard from anywhere or is put into exile from the battlefield, put two +1/+1 counters on this creature.",
                card_name="Shard of the Void Dragon",
            )
        )

    def test_b6_w4_rhoda_triggers_only_on_nondeclaration_opponent_creature_tap(self):
        game = self.session(76040101)
        game.state.config.semantic_policy = "trusted_only"
        rhoda = self.add(game.engine, "Rhoda, Geist Avenger")
        self.assert_closed(game, rhoda)
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp_ring = self.add(game.engine, "Sol Ring", seat="B", ref="opp-ring")
        self.prepare(game, actor="A", active="A", mana={})

        # Negative 1: declared attacker tap does not trigger Rhoda.
        opp_bear.tapped = True
        dispatch_tap_state_occurrence(game.engine, opp_bear, tapped=True, reason="declare attacker", declared_attacker=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, rhoda))

        # Negative 2: own creature tapped does not trigger Rhoda.
        own_bear.tapped = True
        dispatch_tap_state_occurrence(game.engine, own_bear, tapped=True, reason="test own tap", declared_attacker=False)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, rhoda))

        # Negative 3: opponent noncreature artifact tapped does not trigger Rhoda.
        opp_ring.tapped = True
        dispatch_tap_state_occurrence(game.engine, opp_ring, tapped=True, reason="test opp artifact tap", declared_attacker=False)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, rhoda))

        # Positive: nondeclaration tap on opponent creature triggers and puts +1/+1 counter on Rhoda.
        opp_bear.tapped = False
        opp_bear.tapped = True
        dispatch_tap_state_occurrence(game.engine, opp_bear, tapped=True, reason="test opp tap", declared_attacker=False)
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, rhoda))
        self.checkpoint(game)

        self.resolve(game)
        self.assertEqual(1, game.state.cards[rhoda.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_b6_w4_shard_triggers_on_artifact_to_graveyard_or_exile(self):
        game = self.session(76040102)
        game.state.config.semantic_policy = "trusted_only"
        shard = self.add(game.engine, "Shard of the Void Dragon")
        self.assert_closed(game, shard)
        ring_gy = self.add(game.engine, "Sol Ring", seat="B", ref="ring-gy")
        ring_ex = self.add(game.engine, "Sol Ring", seat="C", ref="ring-ex")
        ring_hand = self.add(game.engine, "Sol Ring", seat="D", ref="ring-hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="non-artifact-bear")
        self.prepare(game, actor="A", active="A", mana={})

        # Negative 1: non-artifact creature dying does not trigger Shard.
        game.engine.move_card(bear.object_id, "graveyard", reason="test bear dies", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, shard))

        # Negative 2: artifact bounced to hand does not trigger Shard.
        game.engine.move_card(ring_hand.object_id, "hand", reason="test bounce", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, shard))

        # Positive 1: artifact put into graveyard from battlefield triggers.
        game.engine.move_card(ring_gy.object_id, "graveyard", reason="test artifact gy", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, shard))

        # Positive 2: artifact put into exile from battlefield triggers.
        game.engine.move_card(ring_ex.object_id, "exile", reason="test artifact exile", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(2, self.trigger_count(game, shard))
        self.checkpoint(game)

        self.resolve(game)
        self.assertEqual(4, game.state.cards[shard.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)
