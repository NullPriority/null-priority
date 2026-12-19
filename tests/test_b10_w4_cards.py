"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 4 (Choking Sands)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.destroy_nonbasic_land_damage import (
    DestroyNonbasicLandDamage,
    destroy_nonbasic_land_damage_dependencies,
    destroy_nonbasic_land_damage_program_dependencies,
)
from quorune.semantic_runtime.executor import _destroy_permanent_with_result
from quorune.semantic_runtime.intents import DestroyPermanentIntent
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch10Wave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w4.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_choking_sands_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Choking Sands", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_non_basic_land_direct_target_and_guards_fail_closed(self):
        spec = direct_permanent_target_spec("target non-Swamp land")
        self.assertIsNotNone(spec)
        self.assertEqual(
            {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
             "types_any": ["land"], "subtypes_none": ["swamp"]},
            spec.to_target_schema(),
        )
        self.assertIsNone(direct_permanent_target_spec("target non-Desert land"))

        followup = DestroyNonbasicLandDamage(amount=2)
        self.assertEqual(followup, DestroyNonbasicLandDamage.from_dict(followup.to_dict()))
        deps = destroy_nonbasic_land_damage_dependencies(followup.effect(), spec.to_target_schema())
        self.assertIn("damage.result.player_life", deps)
        self.assertIn("permanent.destroy.effect", deps)
        self.assertEqual((), followup.committed_result(nonbasic=False, controller="B").effects)
        dmg = followup.committed_result(nonbasic=True, controller="B").effects
        self.assertEqual(1, len(dmg))
        self.assertEqual("damage", dmg[0]["op"])
        self.assertEqual("B", dmg[0]["target"])
        self.assertEqual(2, dmg[0]["amount"])
        self.assertEqual("$source", dmg[0]["source"])

        for bad in ({"amount": 0}, {"amount": 11}, {"amount": 2, "schema_version": 2}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                DestroyNonbasicLandDamage(**bad)
        with self.assertRaises(ValueError):
            DestroyNonbasicLandDamage.from_dict({**followup.to_dict(), "extra": 1})
        with self.assertRaises(ValueError):
            destroy_nonbasic_land_damage_dependencies(followup.effect(), {**spec.to_target_schema(), "subtypes_none": ["forest"]})
        with self.assertRaises(ValueError):
            destroy_nonbasic_land_damage_program_dependencies(SimpleNamespace(
                effects=(followup.effect(),), handlers=(), cost_schema=None, event_condition=None,
                event="permanent.enter.self", active_zone="battlefield", ability_id="trigger:front:n1",
                target_schema=spec.to_target_schema(),
            ))

    def test_choking_sands_cr608_2h_basic_nonbasic_and_indestructible_runtime(self):
        game = self.session(20261031)
        engine = game.engine
        followup = DestroyNonbasicLandDamage(amount=2)
        basic_land = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="BASIC")
        nonbasic_land = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="NONBASIC")
        ind_nonbasic = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="IND_NB")
        ind_nonbasic.counters["indestructible"] = 1
        original_effective = engine._effective_card_data

        def patched_effective(card, *args, **kwargs):
            if card.object_id == basic_land.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Basic Land — Forest"}
            if card.object_id == nonbasic_land.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Land"}
            if card.object_id == ind_nonbasic.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Land", "keywords": ("Indestructible",)}
            return original_effective(card, *args, **kwargs)

        engine._effective_card_data = patched_effective
        try:
            # 1) Basic Forest: destroyed, NO damage
            r1 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="BASIC", reason="choking-1", followup=followup),
            )
            self.assertEqual("graveyard", engine.state.cards[basic_land.object_id].zone)
            self.assertEqual((), r1.effects)

            # 2) Nonbasic Land: destroyed, 2 damage to seat B
            r2 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="NONBASIC", reason="choking-2", followup=followup),
            )
            self.assertEqual("graveyard", engine.state.cards[nonbasic_land.object_id].zone)
            self.assertEqual(1, len(r2.effects))
            self.assertEqual(("damage", "B", 2), (r2.effects[0]["op"], r2.effects[0]["target"], r2.effects[0]["amount"]))

            # 3) Indestructible Nonbasic Land: NOT destroyed, still 2 damage to seat B (CR 608.2h)
            r3 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="IND_NB", reason="choking-3", followup=followup),
            )
            self.assertEqual("battlefield", engine.state.cards[ind_nonbasic.object_id].zone)
            self.assertEqual(1, len(r3.effects))
            self.assertEqual(("damage", "B", 2), (r3.effects[0]["op"], r3.effects[0]["target"], r3.effects[0]["amount"]))
        finally:
            engine._effective_card_data = original_effective

        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
