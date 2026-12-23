"""Exact first-combat provenance and the complete set of current attackers."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.extra_combat_model import EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class HexplateWallbreakerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="hexplate-wallbreaker.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "hexplate-wallbreaker-cards.json",
        ),
        deck_name="Hexplate",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_hexplate_untaps_all_current_attackers_in_the_first_combat_only(self):
        for attacker_leaves in (False, True):
            with self.subTest(attacker_leaves=attacker_leaves):
                session = self.session(572351 + attacker_leaves)
                equipment = self.add(session.engine, "Hexplate Wallbreaker")
                original = self.add(session.engine, "Grizzly Bears", ref="hexplate-original")
                other = self.add(session.engine, "Grizzly Bears", ref="hexplate-other-attacker")
                reserve = self.add(session.engine, "Grizzly Bears", ref="hexplate-reserve")
                for creature in (original, other):
                    creature.acquired_control_turn_count = -1
                reserve.tapped = True
                away = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                self.add(session.engine, "Island", seat="B", ref="hexplate-unsummon-land")
                attach_objects(session.state.cards, equipment, original,
                               source_timestamp=equipment.zone_timestamp, players=session.state.players)
                scenario.prepare_checkpoint(self, session, equipment)
                self.attack(session, [(original, "B"), (other, "C")])
                self.assertEqual(1, self.trigger_count(session, equipment))
                self.assertTrue(session.state.cards[original.object_id].tapped)
                self.assertTrue(session.state.cards[other.object_id].tapped)
                if attacker_leaves:
                    self.cast_for(session, "B", away, [original.ref])
                    self.resolve_top(session)
                    self.assertEqual("hand", session.state.cards[original.object_id].zone)
                session = self.replay(session, load=True)
                self.resolve_top(session)
                self.assertFalse(session.state.cards[other.object_id].tapped)
                self.assertTrue(session.state.cards[reserve.object_id].tapped)
                self.assertEqual(1, session.state.extra_combat_phases)
                if not attacker_leaves:
                    self.assertFalse(session.state.cards[original.object_id].tapped)
                    self.attack(session, [(session.state.cards[original.object_id], "B")])
                    self.assertEqual(2, session.state.turn_history.combat_phases_begun)
                    self.assertEqual(0, self.trigger_count(session, equipment))
                    self.assertTrue(session.state.cards[original.object_id].tapped)
                self.replay(session, load=True)

    def test_hexplate_attack_result_requires_its_exact_capability(self):
        record = self.db.by_oracle_id("f7f78825-10d6-441a-ae26-51b77cc271cd")
        options = {"capability_profile": "commander_review"}
        original = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", original.status, original.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [entry for entry in raw["capabilities"]
                               if entry["id"] != EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", denied.status)

    def test_hexplate_all_attackers_mutation_is_killed(self):
        test = type(self)("test_hexplate_untaps_all_current_attackers_in_the_first_combat_only")
        with patch("quorune.semantic_runtime.extra_combat.resolve_public_tap_state_set"):
            self.assert_mutation_detected(test, failures=2)
