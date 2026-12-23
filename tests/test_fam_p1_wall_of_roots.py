"""P1 unlock owner tests for Wall of Roots (-0/-1 counter once-per-turn mana ability)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT, advance_fixture_turn
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import ActivatedAbility, ActivationLimit
from quorune.activated_ability_descriptor import (
    SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY,
    SOURCE_MINUS_ZERO_MINUS_ONE_COST,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.cumulative_counter_upkeep import CounterPlacementCostSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl = next(c for c in raw["capabilities"] if c["id"] == "activation.source_counter_placement.fixed")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY]
    raw["capabilities"].append({
        **tpl,
        "id": SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY,
        "status": "implemented" if demote == SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY else "trusted",
        "applicability": {
            "summary": "Pay one fixed -0/-1 counter on the original battlefield source for a once-per-turn fixed mana ability.",
            "inputs": ["battlefield permanent", "fixed -0/-1 source counter placement cost", "once-per-turn activation limit", "fixed mana output"],
            "outputs": ["atomic counter placement payment", "stackless mana production", "once-per-turn usage tracking", "exact replay"],
            "exclusions": ["selected recipients", "non-mana abilities", "tap or mana cost combinations"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1WallOfRootsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-wall-of-roots.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-wall-of-roots.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Wall of Roots fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Forest", 15), DeckEntry("Plains", 15)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        rec = self.db.lookup("Wall of Roots", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_wall_of_roots_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Wall of Roots", fuzzy=False)
        # Registered default registry compiles exact; removing the capability must still fail closed.
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY}", blockers)

    def test_fam_p1_wall_of_roots_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Wall of Roots", fuzzy=False)
        ir = compile_oracle_card(
            rec, capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        for cid in (SOURCE_MANA_COUNTER_PLACEMENT_CAPABILITY, "activation.usage.once_per_turn"):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_wall_of_roots_negative_guards(self):
        with self.assertRaises(ValueError):
            CounterPlacementCostSpec("-0/-1", "opponent_creature")
        # -0/-1 cost rejects non-mana ability and missing once-per-turn limit.
        with self.assertRaises(ValueError):
            ActivatedAbility(
                ability_id="ab2", line_index=1,
                oracle_line="Put a -0/-1 counter on this creature: Add {G}. Activate only once each turn.",
                cost_text="Put a -0/-1 counter on this creature",
                effect_text="Add {G}. Activate only once each turn.",
                zones=("battlefield",), mana_ability=False, mana={},
                activation_limit=ActivationLimit.ONCE_PER_TURN,
                source_counter_placement_cost=SOURCE_MINUS_ZERO_MINUS_ONE_COST,
            )
        with self.assertRaises(ValueError):
            ActivatedAbility(
                ability_id="ab2", line_index=1,
                oracle_line="Put a -0/-1 counter on this creature: Add {G}. Activate only once each turn.",
                cost_text="Put a -0/-1 counter on this creature",
                effect_text="Add {G}. Activate only once each turn.",
                zones=("battlefield",), mana_ability=True, mana={},
                activation_limit=None,
                source_counter_placement_cost=SOURCE_MINUS_ZERO_MINUS_ONE_COST,
            )

    def test_fam_p1_wall_of_roots_activates_once_per_turn_adds_g_and_replays(self):
        game = self._extended_session(71400501)
        wall = self.add(game.engine, "Wall of Roots", seat="A", ref="wall")
        scenario.prepare_checkpoint(self, game, actor="A", active="A")

        # Find mana ability action for Wall of Roots.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        wall_action = next(a for a in actions if a.get("id", "").startswith(f"activate:{wall.ref}:"))
        res1 = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": wall_action["id"]})

        wall_card = game.state.cards[wall.object_id]
        self.assertFalse(wall_card.tapped)
        self.assertEqual(1, wall_card.counters.get("-0/-1", 0))
        self.assertEqual(1, game.state.players["A"].mana_pool.get("G", 0))
        self.assertEqual(0, game.engine._numeric_stat(wall.object_id, "power"))
        self.assertEqual(4, game.engine._numeric_stat(wall.object_id, "toughness"))

        # Negative: second activation on the SAME turn must be rejected.
        res_dup = scenario.rejected_action_without_message(self, game.act, "pilot:A", {"action_id": wall_action["id"]})
        self.assertEqual(1, wall_card.counters.get("-0/-1", 0))
        self.assertEqual(1, game.state.players["A"].mana_pool.get("G", 0))

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Next turn resets once-per-turn limit -> can activate again!
        advance_fixture_turn(game.engine)
        scenario.prepare_checkpoint(self, game, actor="A", active="A")
        g_before = game.state.players["A"].mana_pool.get("G", 0)
        actions2 = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        wall_action2 = next(a for a in actions2 if a.get("id", "").startswith(f"activate:{wall.ref}:"))
        res2 = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": wall_action2["id"]})
        wall_card = game.state.cards[wall.object_id]
        self.assertEqual(2, wall_card.counters.get("-0/-1", 0))
        self.assertEqual(g_before + 1, game.state.players["A"].mana_pool.get("G", 0))
        self.assertEqual(0, game.engine._numeric_stat(wall.object_id, "power"))
        self.assertEqual(3, game.engine._numeric_stat(wall.object_id, "toughness"))
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
