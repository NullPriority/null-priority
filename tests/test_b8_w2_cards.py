"""Focused tests for Batch 8 Wave 2 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_effect_clause_sequences import _source_counter_and_self_prevention_clauses
from quorune.compiler.public_state_fact_queries import fixed_public_fact_condition
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_effect_clause_shapes import fixed_effect_clause_sequence_node_capabilities
from quorune.rules.prevention_component_shapes import fixed_prevention_component_capabilities

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave2CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
        for face in ir.faces:
            self.assertEqual(face.residuals, ())
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), expected_programs)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], f"{name}: {bound}")
            self.assertEqual(bound["blockers"], [])
        return record, ir, programs

    def test_she_hulk_power_up_counter_then_double_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("She-Hulk, Attorney-at-Law", 2)
        power_up = programs[1]
        self.assertEqual(power_up.provenance.get("template_id"), "fixed-effect-clause-sequence-v1")
        self.assertEqual([e["op"] for e in power_up.effects], ["place_counters", "place_counters_on_set"])
        self.assertIn("counter.producer.fixed_effect", power_up.capability_dependencies)
        self.assertIn("counter.producer.named_doubling", power_up.capability_dependencies)
        self.assertIn("activation.power_up.entered_turn_cost", power_up.capability_dependencies)

        # Fail-closed: stripping the doubling component must NOT allow named-counter-doubling on fixed counter.
        self.assertEqual(
            fixed_effect_clause_sequence_node_capabilities(
                effects=(power_up.effects[0], power_up.effects[0]),
                target_schema=None,
                mechanic_ids=power_up.coverage,
            ),
            (),
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("double the number of +1/+1 counters", "triple the number of +1/+1 counters"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_favored_hoplite_heroic_counter_and_self_prevention_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Favored Hoplite", 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "fixed-counter-heroic-spell-cast-trigger-v1")
        self.assertEqual(
            [e["op"] for e in prog.effects],
            ["place_counters", "create_damage_prevention_shield"],
        )
        self.assertEqual(prog.effects[1]["subject"], "$source")
        self.assertIn("damage.prevention.persistent_amount", prog.capability_dependencies)
        self.assertIn("counter.producer.fixed_effect", prog.capability_dependencies)

        # Fail-closed: wrong card name or unknown subject does not match.
        self.assertIsNone(
            _source_counter_and_self_prevention_clauses(
                "Put a +1/+1 counter on Other Creature and prevent all damage that would be dealt to it this turn.",
                lambda t: (None, (), None, ()),
                "Favored Hoplite",
            )
        )
        self.assertEqual(
            fixed_prevention_component_capabilities(
                effects=({**prog.effects[1], "subject": "$target.0"},),
                target_schema=None,
                mechanic_ids=("cr-615-prevention-effects",),
            ),
            (),
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("prevent all damage that would be dealt to it", "prevent all combat damage that would be dealt to another target creature"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_synchronized_eviction_at_least_shared_subtype_exact_and_strict(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Synchronized Eviction", 2)
        reduction = programs[0]
        self.assertEqual(reduction.provenance.get("template_id"), "self-spell-cost-public-reduction-v1")
        self.assertIn("casting.cost.self_public_reduction", reduction.capability_dependencies)
        self.assertIn("casting.cost.self_public_state_condition", reduction.capability_dependencies)

        # Equivalent phrasing produces identical spec; conflicting hybrid phrasing fails closed.
        a = fixed_public_fact_condition("you control two or more creatures that share a creature type", source_name="Synchronized Eviction")
        b = fixed_public_fact_condition("you control at least two creatures that share a creature type", source_name="Synchronized Eviction")
        self.assertIsNotNone(a)
        self.assertEqual(a, b)
        self.assertIsNone(
            fixed_public_fact_condition("you control at least two or more creatures that share a creature type", source_name="Synchronized Eviction")
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("at least two creatures", "exactly two creatures"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
