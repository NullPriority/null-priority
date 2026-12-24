"""Complete P1 Oft-Nabbed Goat: opponents-only steal + LKI -1/-1 counter death draw/drain."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.minus_counter_death import CAPABILITY
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _extended_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
    raw["capabilities"].append({
        "id": CAPABILITY,
        "version": 1,
        "status": "trusted",
        "dependencies": [
            "life.change.effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "official_rules": ["119.4", "121.1", "603.4", "608.2h"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "positive_tests": ["test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay"],
        "negative_tests": ["test_fam_tail_p1_goat_death_zero_counters_does_not_trigger"],
        "interaction_tests": ["test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay"],
        "multiplayer_tests": ["test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay"],
        "privacy_tests": ["test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay"],
        "replay_tests": ["test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay"],
        "implementation_components": ["quorune.rules.minus_counter_death.bind"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Default registry omits capability and fails closed.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Zero counters do not trigger; owner draws even when opponent controls Goat.",
        "blockers": [],
        "applicability": {
            "summary": "When this creature dies, if it had one or more -1/-1 counters, owner draws N and each other player loses N life.",
            "inputs": ["LKI -1/-1 counters", "owner"],
            "outputs": ["owner draw", "other players life loss"],
            "exclusions": ["other counter kinds"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(default_registry.evidence_fingerprint)
    return extended


class FamTailP1OftNabbedGoatCompleteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-oft-nabbed-goat.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-opponents-only.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-oft-nabbed-goat fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Swamp", 15)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    @contextmanager
    def _using_extended(self):
        saved = self.registry
        self.registry = self.extended
        try:
            with patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended):
                yield
        finally:
            self.registry = saved

    def _offer_for(self, game, seat, card):
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((a for a in actions if str(a.get("id", "")).startswith(f"activate:{card.ref}:")), None)

    def test_fam_tail_p1_goat_default_fail_closed_extended_exact_and_tamper_closed(self):
        rec = self.db.lookup("Oft-Nabbed Goat", fuzzy=False)
        ir_registered = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir_registered.status, ir_registered.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir_def = compile_oracle_card(rec, capability_registry=stripped, capability_profile="commander_review")
        self.assertEqual("partial", ir_def.status)
        self.assertEqual(1, len(ir_def.material_residuals))
        self.assertEqual("dependency_contract", ir_def.material_residuals[0].kind)
        self.assertIn(f"capability:missing:{CAPABILITY}", ir_def.material_residuals[0].blockers)

        ir_ext = compile_oracle_card(rec, capability_registry=self.extended, capability_profile="commander_review")
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.extended,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(2, len(progs))
        for p in progs:
            self.assertEqual([], bind_semantic_program_runtime(p, capability_registry=self.extended, profile="commander_review")["blockers"])

        trig = next(p for p in progs if p.event == "creature.dies.self")
        rem = tuple(d for d in trig.capability_dependencies if d != CAPABILITY)
        closure = self.extended.closure(rem, profile="commander_review")
        tampered = replace(trig, capability_dependencies=rem, capability_closure=closure.to_dict())
        bound = bind_semantic_program_runtime(tampered, capability_registry=self.extended, profile="commander_review")
        self.assertTrue(bound["blockers"])

    def test_fam_tail_p1_goat_death_minus_counters_owner_draws_others_lose_and_replay(self):
        with self._using_extended():
            game = self.session(71301301)
            game.state.config.semantic_policy = "trusted_only"
            goat = self.add(game.engine, "Oft-Nabbed Goat", seat="A", ref="goat")
            self.assert_closed(game, goat)
            base_toughness = game.engine._numeric_stat(goat.object_id, "toughness")
            for seat in "ABCD":
                game.state.players[seat].life = 40
            hand_a_before = len(game.state.players["A"].zones["hand"])

            # Steal Goat via B, C, D (giving it -1/-1 counters via real {1}: activations),
            # then leave it at 1 remaining toughness before checkpoint so the final steal kills it
            # via SBAs inside the recorded replay window!
            stealers = ("B", "C", "D")
            self.prepare(game, actor="B", active="B", mana={"C": 1})
            expected_counters = 0
            for seat in stealers:
                if game.state.cards[goat.object_id].zone != "battlefield":
                    break
                if game.state.cards[goat.object_id].controller == seat:
                    continue
                self.prepare(game, actor=seat, active=seat, mana={"C": 1})
                offer = self._offer_for(game, seat, goat)
                self.assertIsNotNone(offer, seat)
                res = scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": offer["id"]})
                expected_counters += 1
                self.resolve(game)
            if game.state.cards[goat.object_id].zone == "battlefield":
                remaining = game.engine._numeric_stat(goat.object_id, "toughness")
                if remaining > 1:
                    game.state.cards[goat.object_id].counters["-1/-1"] += remaining - 1
                    expected_counters += remaining - 1
                final_seat = "B" if game.state.cards[goat.object_id].controller != "B" else "C"
                self.prepare(game, actor=final_seat, active=final_seat, mana={"C": 1})
                hand_a_before = len(game.state.players["A"].zones["hand"])
                for seat in "ABCD":
                    game.state.players[seat].life = 40
                self.checkpoint(game)
                offer = self._offer_for(game, final_seat, goat)
                self.assertIsNotNone(offer, final_seat)
                res = scenario.accepted_action(self, game.act, f"pilot:{final_seat}", {"action_id": offer["id"]})
                expected_counters += 1
                self.resolve(game)
            self.assertEqual("graveyard", game.state.cards[goat.object_id].zone)
            self.assertGreaterEqual(expected_counters, base_toughness)
            self.assertEqual(hand_a_before + expected_counters, len(game.state.players["A"].zones["hand"]))
            self.assertEqual(40, game.state.players["A"].life)
            for seat in ("B", "C", "D"):
                self.assertEqual(40 - expected_counters, game.state.players[seat].life, seat)
            self.replay(game, load=True)

    def test_fam_tail_p1_goat_death_zero_counters_does_not_trigger(self):
        with self._using_extended():
            game = self.session(71301302)
            game.state.config.semantic_policy = "trusted_only"
            goat = self.add(game.engine, "Oft-Nabbed Goat", seat="A", ref="goat")
            for seat in "ABCD":
                game.state.players[seat].life = 40
            hand_a_before = len(game.state.players["A"].zones["hand"])
            self.prepare(game, actor="A", active="A")

            game.engine.move_card(goat.object_id, "graveyard", reason="test")
            game.engine._stabilize()
            self.resolve(game)
            self.assertEqual("graveyard", game.state.cards[goat.object_id].zone)
            self.assertEqual(hand_a_before, len(game.state.players["A"].zones["hand"]))
            for seat in "ABCD":
                self.assertEqual(40, game.state.players[seat].life)
