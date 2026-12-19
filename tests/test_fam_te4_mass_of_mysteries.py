"""Focused compiler, guard, behavioral, and replay tests for Mass of Mysteries (P1, fam_trigger_effect Wave 4)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.objects_stack_and_tokens import apply_effect
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_ability_grant import (
    TEMPORARY_QUOTED_GRANT_CAPABILITY,
    TEMPORARY_QUOTED_GRANT_MECHANIC,
    temporary_quoted_grant_node_capabilities,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave4MassOfMysteriesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te4-mass-of-mysteries.sqlite3"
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

    def test_fam_te4_mass_of_mysteries_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Mass of Mysteries", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        outer = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        child = next(n for n in ir.faces[0].nodes if n.kind == "granted_triggered_ability")
        self.assertEqual("creature.attacks.self", child.event)
        self.assertEqual(1, len(outer.effects))
        effect = outer.effects[0]
        self.assertEqual("apply_source_characteristics_until_end_of_turn", effect["op"])
        self.assertEqual(7, effect["schema_version"])
        self.assertEqual(["elemental"], outer.target_schema["subtypes_any"])
        self.assertIs(True, outer.target_schema["source_exclusion"])
        self.assertEqual("you", outer.target_schema["controller_relation"])
        self.assertIn(TEMPORARY_QUOTED_GRANT_CAPABILITY, outer.capability_dependencies)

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

    def test_fam_te4_mass_of_mysteries_noncreature_subtype_fails_closed(self):
        record = self.pinned_db.lookup("Mass of Mysteries", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        outer = next(n for n in ir.faces[0].nodes if n.event == "step.begin")
        # Non-creature subtypes (land, enchantment, invalid) must NOT pass creature_subtype_target.
        for bad_subtype in ("forest", "aura", "not_a_type"):
            with self.subTest(subtype=bad_subtype):
                schema = {
                    "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                    "subtypes_any": [bad_subtype], "controller_relation": "you", "source_exclusion": True,
                }
                deps = temporary_quoted_grant_node_capabilities(
                    effects=outer.effects, target_schema=schema,
                    mechanic_ids=(TEMPORARY_QUOTED_GRANT_MECHANIC, "cr-611-continuous-effects", "cr-115-targets"),
                )
                self.assertEqual((), deps)

    def test_fam_te4_mass_of_mysteries_grants_myriad_fragment_and_replays(self):
        record = self.pinned_db.lookup("Mass of Mysteries", fuzzy=False)
        game = self.session(20261611)
        engine = game.engine
        orig_card_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            from quorune.compiler.program_generation import register_generated_programs

            register_generated_programs(
                self.pinned_db,
                engine.semantics,
                (record,),
                capability_registry=self.registry,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
            outer_prog = engine.semantics.get(f"{record.oracle_id}:trigger:front:n2")
            self.assertIsNotNone(outer_prog)
            effect = dict(outer_prog.effects[0])
            child_key = effect["ability_fragments"][0]["value"]["semantic_key"]
            self.assertTrue(engine.semantic_program_is_current_trusted(engine.semantics.get(child_key)))
            src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="MASS")
            target = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ELEM")
            from quorune.continuous_effect_state import ResolutionEffectSource
            from quorune.model import StackItem

            item = StackItem(
                stack_id="stack-mass", ref="STACK-MASS", kind="triggered_ability", controller="A",
                label="Mass of Mysteries", source_object_id=src.object_id,
                context={"event": "step.begin", "currently_resolving": True},
            )
            engine.state.stack.append(item)
            apply_effect(
                engine,
                {
                    **effect,
                    "card": target.ref,
                    "_runtime_source": ResolutionEffectSource(
                        stack_ref=item.ref, object_id=src.object_id,
                        logical_object_id=src.logical_object_id, card_ref=src.ref,
                    ).to_dict(),
                },
                actor="A",
                operation="apply_source_characteristics_until_end_of_turn",
                reason="Mass of Mysteries",
            )
            engine.state.stack.remove(item)
        finally:
            engine.card_db = orig_card_db

        self.assertTrue(any(
            op.op == "add_ability_fragment"
            and isinstance(op.value, Mapping)
            and op.value.get("kind") == "granted_triggered"
            and op.value.get("value", {}).get("label") == "Myriad"
            for eff in engine.state.continuous_effects
            for op in eff.operations
        ))
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
