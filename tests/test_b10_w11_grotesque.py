"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 11 (Grotesque Hybrid)."""

from __future__ import annotations

import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import assert_b10_compiles_exact_strict, setup_bound_effect_program_cls
from quorune.ability_fragments import ProtectionSpec, ability_fragment_to_dict
from quorune.compiler.source_fixed_protection import source_fixed_protection_template
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.effect_runtime.temporary_ability_bundle import apply_temporary_ability_bundle
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.source_fixed_protection_shapes import source_fixed_protection_capabilities
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class Batch10Wave11GrotesqueTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        setup_bound_effect_program_cls(cls, "b10-w11-grotesque.sqlite3", PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=('pinned_db', 'db'))

    def test_b10w11_grotesque_hybrid_compiles_exact_and_binds_strictly(self):
        assert_b10_compiles_exact_strict(self, "Grotesque Hybrid")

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
