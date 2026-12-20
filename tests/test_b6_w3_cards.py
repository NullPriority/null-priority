"""Batch 6 Wave 3: Salt Road Ambushers and Sigil Captain."""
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
from quorune.rules.morph_actions import dispatch_permanent_turn_face_up
from scripts.build_test_database import build_fixture_database


class Batch6Wave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6-w3.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b6-w3-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 6 Wave 3 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_b6_w3_requires_capability(self, record, capability_id):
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

    def test_b6_w3_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Salt Road Ambushers", 2, "trigger.event.normalized_public_action"),
            ("Sigil Captain", 1, "trigger.event.normalized_zone_change"),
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
                self._assert_b6_w3_requires_capability(record, required_cap)

    def test_b6_w3_negative_trigger_binding_guards(self):
        # Other condition / subject variants must stay closed.
        self.assertIsNone(
            fixed_counter_trigger_binding(
                "Whenever another permanent you control is turned face up, if it's an artifact, put two +1/+1 counters on it.",
                card_name="Salt Road Ambushers",
            )
        )
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "Whenever a creature you control enters, if that creature is 2/2, put two +1/+1 counters on it.",
                card_name="Sigil Captain",
            )
        )
        self.assertIsNone(
            fixed_counter_trigger_binding(
                "Whenever a creature you control enters, if that creature is 2/2, put two +1/+1 counters on it.",
                card_name="Sigil Captain",
            )
        )

    def test_b6_w3_salt_road_ambushers_triggers_only_on_other_controlled_creature(self):
        game = self.session(76030101)
        game.state.config.semantic_policy = "trusted_only"
        ambushers = self.add(game.engine, "Salt Road Ambushers")
        self.assert_closed(game, ambushers)
        other_creature = self.add(game.engine, "Grizzly Bears", ref="other-creature")
        noncreature = self.add(game.engine, "Zoetic Cavern", ref="land-morph")
        opp_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-creature")
        self.prepare(game, actor="A", active="A", mana={})

        # Negative 1: turning Salt Road Ambushers itself face up does not trigger.
        dispatch_permanent_turn_face_up(game.engine, ambushers, "A")
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, ambushers))

        # Negative 2: turning a noncreature permanent (Land) face up does not trigger.
        dispatch_permanent_turn_face_up(game.engine, noncreature, "A")
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, ambushers))

        # Negative 3: opponent turning a creature face up does not trigger.
        dispatch_permanent_turn_face_up(game.engine, opp_creature, "B")
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, ambushers))

        # Positive: turning another controlled creature face up queues 1 trigger and adds 2 +1/+1 counters.
        dispatch_permanent_turn_face_up(game.engine, other_creature, "A")
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, ambushers))
        self.checkpoint(game)

        self.resolve(game)
        self.assertEqual(2, game.state.cards[other_creature.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[ambushers.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[noncreature.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[opp_creature.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_b6_w3_sigil_captain_triggers_only_on_controlled_one_one_entry(self):
        game = self.session(76030102)
        game.state.config.semantic_policy = "trusted_only"
        captain = self.add(game.engine, "Sigil Captain")
        self.assert_closed(game, captain)
        elf = self.add(game.engine, "Llanowar Elves", zone="hand", ref="elf-1-1")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand", ref="bear-2-2")
        opp_elf = self.add(game.engine, "Llanowar Elves", seat="B", zone="hand", ref="opp-elf-1-1")
        self.prepare(game, actor="A", active="A", mana={"G": 4, "C": 2})
        game.state.players["B"].mana_pool["G"] = 2
        # Negative 2: opponent's 1/1 entering does not trigger A's Sigil Captain.
        game.engine.move_card(opp_elf.object_id, "battlefield", reason="test opponent entry", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, captain))
        self.assertEqual(0, game.state.cards[opp_elf.object_id].counters.get("+1/+1", 0))
        self.checkpoint(game)

        # Negative 1: 2/2 creature entering does not trigger Sigil Captain.
        self.cast_for(game, "A", bear)
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual(0, game.state.cards[bear.object_id].counters.get("+1/+1", 0))

        # Positive: 1/1 creature entering under A's control triggers and gets two +1/+1 counters.
        self.cast_for(game, "A", elf)
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[elf.object_id].zone)
        self.assertEqual(2, game.state.cards[elf.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)
