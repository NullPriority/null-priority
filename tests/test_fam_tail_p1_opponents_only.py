"""Opponents-only activation permission (Detention Vortex exact + Oft-Nabbed Goat {1}: exact)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_condition_model import (
    PUBLIC_ACTIVATION_FIELD,
    PublicActivationTiming,
    public_activation_descriptor,
    public_activation_program_timing,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class FamTailP1OpponentsOnlyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-opponents-only.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-opponents-only.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-opponents-only fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Swamp", 15)],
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

    def _offer_for(self, game, seat, card):
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((a for a in actions if str(a.get("id", "")).startswith(f"activate:{card.ref}:")), None)

    def test_fam_tail_p1_opponents_only_compile_exact_and_fail_closed(self):
        vortex = self.db.lookup("Detention Vortex", fuzzy=False)
        ir = compile_oracle_card(vortex, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        progs = generated_programs(
            self.db, vortex, capability_registry=self.registry,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(3, len(progs))
        for p in progs:
            self.assertEqual([], bind_semantic_program_runtime(p, capability_registry=self.registry, profile="commander_review")["blockers"])
        for cap in ("activation.permission.public_battlefield", "permanent.destroy.effect"):
            demoted = self._demoted_registry(cap)
            self.assertNotEqual(
                "exact",
                compile_oracle_card(vortex, capability_registry=demoted, capability_profile="commander_review").status,
                cap,
            )

        from quorune.rules.minus_counter_death import CAPABILITY as GOAT_DEATH_CAP
        goat = self.db.lookup("Oft-Nabbed Goat", fuzzy=False)
        full_goat_ir = compile_oracle_card(goat, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", full_goat_ir.status, full_goat_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != GOAT_DEATH_CAP]
        stripped_goat_reg = CapabilityRegistry(raw)
        stripped_goat_reg.mark_evidence_verified(self.registry.evidence_fingerprint)
        goat_ir = compile_oracle_card(goat, capability_registry=stripped_goat_reg, capability_profile="commander_review")
        self.assertEqual(1, len(goat_ir.material_residuals))
        self.assertEqual("dependency_contract", goat_ir.material_residuals[0].kind)
        ab_nodes = [n for f in goat_ir.faces for n in f.nodes if n.kind == "activated_ability"]
        self.assertEqual(1, len(ab_nodes))
        self.assertTrue(ab_nodes[0].exact)
        self.assertEqual(
            public_activation_descriptor(PublicActivationTiming.OPPONENTS_SORCERY),
            ab_nodes[0].cost[PUBLIC_ACTIVATION_FIELD],
        )

        # Siblings parse public_activation v3 cleanly.
        for sibling, expected_timing in (
            ("Clergy of the Holy Nimbus", PublicActivationTiming.OPPONENTS_PRIORITY),
            ("Knight of the Holy Nimbus", PublicActivationTiming.OPPONENTS_PRIORITY),
            ("Soul Ransom", PublicActivationTiming.OPPONENTS_PRIORITY),
        ):
            s_ir = compile_oracle_card(
                self.db.lookup(sibling, fuzzy=False),
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            ab = next(n for f in s_ir.faces for n in f.nodes if n.kind == "activated_ability")
            self.assertEqual(
                public_activation_descriptor(expected_timing),
                ab.cost[PUBLIC_ACTIVATION_FIELD],
                sibling,
            )

        # Negative: mismatched schema_version fails closed.
        ab_prog = next(p for p in progs if p.event == "activate")
        bad_cost = {**ab_prog.cost_schema, PUBLIC_ACTIVATION_FIELD: {"schema_version": 1, "timing": "opponents_sorcery"}}
        with self.assertRaises(ValueError):
            public_activation_program_timing(replace(ab_prog, cost_schema=bad_cost))

    def test_fam_tail_p1_detention_vortex_live_opponent_only_and_replay(self):
        game = self.session(71301201)
        game.state.config.semantic_policy = "trusted_only"
        vortex = self.add(game.engine, "Detention Vortex", seat="A", ref="vortex")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear")
        game.state.cards[vortex.object_id].attached_to = bear.object_id
        game.state.cards[bear.object_id].attachments.append(vortex.object_id)
        self.assert_closed(game, vortex)

        # Controller A cannot activate even during A's main phase with {3}.
        self.prepare(game, actor="A", active="A", mana={"C": 3})
        self.assertIsNone(self._offer_for(game, "A", vortex))

        # Opponent B activates as a sorcery during B's main phase and destroys A's Aura.
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 3})
        offer = self._offer_for(game, "B", vortex)
        self.assertIsNotNone(offer)
        res = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"]})
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[vortex.object_id].zone)
        self.replay(game, load=True)

    def test_fam_tail_p1_goat_steal_activation_live_flips_controller_and_replays(self):
        game = self.session(71301202)
        game.state.config.semantic_policy = "trusted_only"
        goat = self.add(game.engine, "Goat Steal Witness", seat="A", ref="goat")
        self.assert_closed(game, goat)

        # Controller A cannot activate.
        self.prepare(game, actor="A", active="A", mana={"C": 1})
        self.assertIsNone(self._offer_for(game, "A", goat))

        # Opponent B activates during B's main phase -> draws 1, gains control, places -1/-1 counter.
        self.prepare(game, actor="B", active="B", mana={"C": 1})
        hand_before = len(game.state.players["B"].zones["hand"])
        self.checkpoint(game)
        offer = self._offer_for(game, "B", goat)
        self.assertIsNotNone(offer)
        res = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": offer["id"]})
        self.resolve(game)
        self.assertEqual(hand_before + 1, len(game.state.players["B"].zones["hand"]))
        self.assertEqual("B", game.state.cards[goat.object_id].controller)
        self.assertEqual(1, game.state.cards[goat.object_id].counters.get("-1/-1", 0))
        # Now B controls it, so B can no longer activate it.
        self.assertIsNone(self._offer_for(game, "B", goat))
        self.replay(game, load=True)
