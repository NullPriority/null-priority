"""P1 unlock owner tests for Nyxborn Hydra (variable-mana Bestow {X}{G}{G})."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.bestow import (
    BESTOW_CAST_OPTION_ID,
    VARIABLE_BESTOW_CAPABILITY_ID,
    BestowError,
    VariableManaBestowSpec,
    compile_variable_mana_bestow,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _extended_registry(base: CapabilityRegistry, *, status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    tpl = next(c for c in raw["capabilities"] if c["id"] == "casting.bestow.fixed_mana")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != VARIABLE_BESTOW_CAPABILITY_ID]
    raw["capabilities"].append({
        **tpl,
        "id": VARIABLE_BESTOW_CAPABILITY_ID,
        "status": status,
        "applicability": {
            "summary": "Compile one ordinary variable-mana Bestow ({X} plus ordinary mana) ability into a creature-targeted Aura spell alternative priced at X times x_symbols plus its non-X mana vector.",
            "inputs": ["normal-layout creature card", "one source-spanned Bestow line containing {X} and ordinary mana", "announced X integer"],
            "outputs": ["typed Bestow cost option with x_symbols", "Aura spell resolution attaching to target creature or reverting unattached", "exact replay"],
            "exclusions": ["hybrid, Phyrexian, snow, or nonmana Bestow costs", "multiface cards and tokens"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1NyxbornHydraTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-nyxborn-hydra.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-nyxborn-hydra.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Nyxborn Hydra fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Forest", 15), DeckEntry("Plains", 15)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        rec = self.db.lookup("Nyxborn Hydra", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_nyxborn_hydra_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Nyxborn Hydra", fuzzy=False)
        # Registered default registry compiles exact; removing the capability must still fail closed.
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != VARIABLE_BESTOW_CAPABILITY_ID]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertIn(f"capability:missing:{VARIABLE_BESTOW_CAPABILITY_ID}", blockers)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=stripped, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=stripped, profile="commander_duel",
        )
        self.assertFalse(binding["strict_capability_ready"])

    def test_fam_p1_nyxborn_hydra_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Nyxborn Hydra", fuzzy=False)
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

        demoted = _extended_registry(self.default_registry, status="implemented")
        demoted_ir = compile_oracle_card(rec, capability_registry=demoted, capability_profile="commander_duel")
        self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_nyxborn_hydra_negative_guards(self):
        spec = compile_variable_mana_bestow(
            material_line="Bestow {X}{G}{G}",
            oracle_line="Bestow {X}{G}{G}",
            line_index=0,
        )
        self.assertIsNotNone(spec)
        self.assertEqual(1, spec.x_symbols)
        self.assertEqual(2, spec.mana_cost["G"])
        self.assertIsNone(compile_variable_mana_bestow(
            material_line="Bestow {2}{G}", oracle_line="Bestow {2}{G}", line_index=0,
        ))
        self.assertIsNone(compile_variable_mana_bestow(
            material_line="Bestow {X}{G/W}", oracle_line="Bestow {X}{G/W}", line_index=0,
        ))
        for bad in (
            {**spec.to_dict(), "x_symbols": 2},
            {**spec.to_dict(), "schema_version": 1},
            {**spec.to_dict(), "mana_cost": {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0}},
        ):
            with self.assertRaises(BestowError):
                VariableManaBestowSpec.from_dict(bad)

    def test_fam_p1_nyxborn_hydra_bestow_x3_charges_xgg_buffs_creature_reverts_and_replays(self):
        game = self._extended_session(71400401)
        hydra = self.add(game.engine, "Nyxborn Hydra", seat="A", zone="hand", ref="hydra")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="hydra-bear")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="hydra-bolt")
        # Only {2}{G}{G} available -> X=3 MUST be rejected (cost is {3}{G}{G}!).
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"G": 2, "C": 2})
        underpaid = scenario.rejected_action_without_message(self, game.act,
            "pilot:A",
            {"action": "cast", "card": hydra.ref, "cost_option": BESTOW_CAST_OPTION_ID, "x": 3, "targets": [bear.ref]},
        )

        # Fund full {3}{G}{G} for X=3 and cast Bestow targeting Grizzly Bears.
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"G": 2, "C": 3})
        cast = scenario.accepted_action(self, game.act,
            "pilot:A",
            {"action_id": f"cast:{hydra.ref}", "cost_option": BESTOW_CAST_OPTION_ID, "x": 3, "targets": [bear.ref], "pay": "auto"},
        )
        self.assertIsNone(self.resolve(game))

        hydra_card = game.state.cards[hydra.object_id]
        bear_card = game.state.cards[bear.object_id]
        self.assertEqual("battlefield", hydra_card.zone)
        self.assertEqual(bear.object_id, hydra_card.attached_to)
        self.assertEqual(3, hydra_card.counters.get("+1/+1", 0))
        # Mana spent completely (0 left).
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        # Grizzly Bears gets +3/+3 (2+3=5 / 2+3=5) and has reach & trample.
        bear_stats = game.engine._effective_card_data(bear_card)
        self.assertEqual("5", str(bear_stats["power"]))
        self.assertEqual("5", str(bear_stats["toughness"]))
        self.assertIn("Reach", bear_stats.get("keywords", ()))
        self.assertIn("Trample", bear_stats.get("keywords", ()))
        # Bestowed Hydra is an Aura, not a creature.
        hydra_stats = game.engine._effective_card_data(hydra_card)
        self.assertNotIn("Creature", hydra_stats.get("type_line", ""))
        self.assertIn("Aura", hydra_stats.get("type_line", ""))

        # Detach via killing enchanted creature (deal 5 via bolt+marked damage) -> Hydra reverts to creature!
        bear_card.marked_damage = 2
        scenario.prepare_checkpoint(self, game, actor="B", active="A", mana={"R": 1})
        bolt_cast = game.act("pilot:B", {"action": "cast", "card": bolt.ref, "targets": [bear.ref]})
        self.assertTrue(bolt_cast.ok, bolt_cast.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", hydra_card.zone)
        self.assertIsNone(hydra_card.attached_to)
        reverted = game.engine._effective_card_data(hydra_card)
        self.assertIn("Creature", reverted.get("type_line", ""))
        self.assertEqual(3, hydra_card.counters.get("+1/+1", 0))
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
