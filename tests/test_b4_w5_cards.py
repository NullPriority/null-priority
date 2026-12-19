"""Focused tests for Batch 4 Wave 5 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.attack_history_quantity import CAPABILITY as OPPONENTS_ATTACKED_CAPABILITY
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import fixed_damage_effect_template
from quorune.compiler.paid_mana_resolution_templates import independent_paid_mana_results_template
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.self_cost_turn_counts import (
    CAPABILITY as SELF_COST_TURN_COUNT_CAPABILITY,
    self_cost_turn_count,
    self_cost_turn_count_dependencies,
)
from quorune.rules.trigger_participation_queries import participation_rule_matches
from quorune.self_cast_reductions import (
    CastReductionMetric,
    CastReductionMetricKind,
    CastReductionTurnFact,
)
from quorune.spell_mana_conditions import validate_paid_mana_instruction
from quorune.trigger_participation import TriggerMultiplierPredicate, TriggerMultiplierSpec

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch4Wave5CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fast_forward_opponents_attacked_reduction_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Fast Forward", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        reduction = programs[0]
        self.assertEqual(reduction.provenance.get("template_id"), "self-spell-cost-public-reduction-v1")
        self.assertIn(SELF_COST_TURN_COUNT_CAPABILITY, reduction.capability_dependencies)
        self.assertIn(OPPONENTS_ATTACKED_CAPABILITY, reduction.capability_dependencies)

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("opponent you attacked this turn", "opponent you dealt damage to this turn"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Dependency extraction requires both capabilities for opponents_attacked_count.
        metric = CastReductionMetric(
            kind=CastReductionMetricKind.TURN_VALUE,
            turn_fact=CastReductionTurnFact.OPPONENTS_ATTACKED_COUNT,
            schema_version=2,
        )
        self.assertEqual(
            set(self_cost_turn_count_dependencies(metric.to_dict())),
            {SELF_COST_TURN_COUNT_CAPABILITY, OPPONENTS_ATTACKED_CAPABILITY},
        )

        # Behavioral delegation to opponents_attacked.
        fake_host = SimpleNamespace(state=object())
        with patch("quorune.rules.self_cost_turn_counts.opponents_attacked", return_value=3) as mock_fn:
            self.assertEqual(
                self_cost_turn_count(fake_host, "A", CastReductionTurnFact.OPPONENTS_ATTACKED_COUNT),
                3,
            )
            mock_fn.assert_called_once_with(fake_host.state, "A")

    def test_firespout_independent_paid_mana_damage_sets_exact_strict_and_fail_closed(self) -> None:
        record = self.db.lookup("Firespout", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "independent-paid-mana-results-v1")
        self.assertEqual(len(prog.effects), 2)
        self.assertEqual(prog.effects[0]["condition"]["mana_type"], "R")
        self.assertEqual(prog.effects[1]["condition"]["mana_type"], "G")
        self.assertEqual(prog.effects[0]["effects"][0]["op"], "damage_fixed_set")
        self.assertEqual(prog.effects[1]["effects"][0]["op"], "damage_fixed_set")
        bound = bind_semantic_program_runtime(
            prog, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(bound["strict"], bound)
        self.assertEqual(bound["blockers"], [])

        # Duplicate colors or non-matching source dealer fail closed.
        def cc(text):
            compiled = fixed_damage_effect_template(text, card_name="Firespout")
            return compiled.compiled() if compiled is not None else (None, (), None, ())

        self.assertIsNone(
            independent_paid_mana_results_template(
                "Firespout deals 3 damage to each creature without flying if {R} was spent to cast this spell "
                "and 3 damage to each creature with flying if {R} was spent to cast this spell.",
                source_name="Firespout", compile_component=cc,
            )
        )
        self.assertIsNone(
            independent_paid_mana_results_template(
                "Other Spell deals 3 damage to each creature without flying if {R} was spent to cast this spell "
                "and 3 damage to each creature with flying if {G} was spent to cast this spell.",
                source_name="Firespout", compile_component=cc,
            )
        )

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("if {G} was spent", "if {W}{W} was spent"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Tampered child payload fails closed inside validate_paid_mana_instruction.
        bad = dict(prog.effects[0])
        bad_child = {**bad["effects"][0], "amount": 0}
        bad["effects"] = [bad_child]
        with self.assertRaises(ValueError):
            validate_paid_mana_instruction(bad)

    def test_krang_player_draw_trigger_multiplier_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Krang, the All-Powerful", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("a player drawing a card", "an opponent discarding a card"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Behavioral matching across all three draw trigger event families.
        spec = TriggerMultiplierSpec(
            predicate=TriggerMultiplierPredicate.TYPED_SOURCE_EVENT,
            rule="player_draws_card",
            schema_version=2,
        )
        krang = SimpleNamespace(
            object_id="k1", logical_object_id="lk1", ref="k1", printed_name="Krang, the All-Powerful",
            owner="A", controller="A", zone="battlefield", attached_to=None, annotations={},
        )
        my_perm = SimpleNamespace(
            object_id="p1", logical_object_id="lp1", ref="p1", printed_name="Rhystic Study",
            owner="A", controller="A", zone="battlefield", attached_to=None, annotations={},
        )
        opp_perm = SimpleNamespace(
            object_id="p2", logical_object_id="lp2", ref="p2", printed_name="Opp Permanent",
            owner="B", controller="B", zone="battlefield", attached_to=None, annotations={},
        )
        perm_data = {"type_line": "Enchantment", "colors": [], "keywords": []}
        krang_data = {"type_line": "Legendary Artifact Creature — Utrom", "colors": [], "keywords": []}

        for ev in ("card.drawn", "card.second_draw", "card.draw_except_first_draw_step"):
            with self.subTest(event=ev):
                self.assertTrue(
                    participation_rule_matches(spec, krang, krang_data, my_perm, perm_data, ev, {"player": "B"}, "battlefield")
                )
                # Must NOT double opponent-controlled permanents.
                self.assertFalse(
                    participation_rule_matches(spec, krang, krang_data, opp_perm, perm_data, ev, {"player": "B"}, "battlefield")
                )
        # Must NOT double unrelated events or non-battlefield zones.
        self.assertFalse(
            participation_rule_matches(spec, krang, krang_data, my_perm, perm_data, "creature.dies", {}, "battlefield")
        )
        self.assertFalse(
            participation_rule_matches(spec, krang, krang_data, my_perm, perm_data, "card.drawn", {"player": "B"}, "graveyard")
        )


if __name__ == "__main__":
    unittest.main()
