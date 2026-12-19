"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 11 (Grotesque Hybrid)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionSpec, ability_fragment_to_dict
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.source_fixed_protection import source_fixed_protection_template
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.temporary_ability_bundle import apply_temporary_ability_bundle
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_fixed_protection_shapes import source_fixed_protection_capabilities
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch10Wave11GrotesqueTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w11-grotesque.sqlite3"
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

    def test_b10w11_grotesque_hybrid_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Grotesque Hybrid", fuzzy=False)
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

    def test_b10w11_multi_color_protection_guards_fail_closed(self):
        # Duplicate colors must reject.
        self.assertIsNone(source_fixed_protection_template(
            "This creature gains flying and protection from green and from green until end of turn.",
            source_is_permanent=True, source_card_types=("creature",), source_name="Grotesque Hybrid",
        ))
        # Non-flying keyword must stay closed.
        self.assertIsNone(source_fixed_protection_template(
            "This creature gains vigilance and protection from green and from white until end of turn.",
            source_is_permanent=True, source_card_types=("creature",), source_name="Grotesque Hybrid",
        ))
        compiled = source_fixed_protection_template(
            "This creature gains flying and protection from green and from white until end of turn.",
            source_is_permanent=True, source_card_types=("creature",), source_name="Grotesque Hybrid",
        )
        self.assertIsNotNone(compiled)
        _, effects, schema, mechanics = compiled
        self.assertIn("combat.block.flying", source_fixed_protection_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
        # Missing flying mechanic must fail closed.
        self.assertEqual((), source_fixed_protection_capabilities(
            effects=effects, target_schema=schema,
            mechanic_ids=tuple(m for m in mechanics if m != "flying"),
        ))
        # Single-color bundle with extra keywords must fail closed.
        self.assertEqual((), source_fixed_protection_capabilities(
            effects=({
                **effects[0],
                "ability_fragments": effects[0]["ability_fragments"][:1],
            },),
            target_schema=schema, mechanic_ids=mechanics,
        ))

    def test_b10w11_grotesque_hybrid_grants_flying_and_two_protections_and_replays(self):
        game = self.session(20261111)
        engine = game.engine
        hybrid = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="HYBRID")
        other = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="OTHER")

        record = self.pinned_db.lookup("Grotesque Hybrid", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.template_id == "temporary-source-fixed-protection-v1")
        effect = dict(node.effects[0])
        item = StackItem(
            stack_id="stack-gh", ref="STACK-GH", kind="activated_ability", controller="A",
            label="Grotesque Hybrid", source_object_id=hybrid.object_id,
            context={"currently_resolving": True},
        )
        engine.state.stack.append(item)
        apply_temporary_ability_bundle(
            engine,
            {
                **effect,
                "card": hybrid.ref,
                "_runtime_source": ResolutionEffectSource(
                    stack_ref=item.ref, object_id=hybrid.object_id,
                    logical_object_id=hybrid.logical_object_id, card_ref=hybrid.ref,
                ).to_dict(),
            },
            actor="A",
            reason="Grotesque Hybrid",
        )
        engine.state.stack.remove(item)

        data = engine._effective_card_data(hybrid)
        self.assertIn("Flying", data["keywords"])
        self.assertEqual(2, len(data.get("ability_fragments", ())))
        self.assertNotIn("Flying", engine._effective_card_data(other)["keywords"])

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
