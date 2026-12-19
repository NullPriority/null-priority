"""Focused tests for Batch 4 Wave 2 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
from types import SimpleNamespace
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.activated_tap_costs import fixed_activated_tap_cost, fixed_tap_activation_cost_choice
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.optional_counter_capability_shapes import (
    death_object_power_counter_trigger_context,
    optional_fixed_counter_event_trigger_node_capabilities,
)
from quorune.scalar_effect_amounts import resolve_scalar_effect_amount

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch4Wave2CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_grove_of_the_guardian_compound_tap_and_sacrifice_cost(self) -> None:
        record = self.db.lookup("Grove of the Guardian", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for program in programs:
            bound = bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        token_prog = programs[1]
        self.assertEqual(token_prog.provenance.get("template_id"), "create-fixed-creature-token-v2")
        self.assertTrue(token_prog.cost_schema["tap_source"])
        self.assertTrue(token_prog.cost_schema["sacrifice_source"])
        self.assertEqual(len(token_prog.cost_schema["choices"]), 1)
        choice = token_prog.cost_schema["choices"][0]
        self.assertEqual(choice["k"], "tap")
        self.assertEqual(choice["n"], 2)
        self.assertEqual(choice["other"], 1)
        # Because tap_source is True, the tapped creatures choice must exclude $source.
        self.assertEqual(choice["q"]["exclude_ref"], "$source")
        self.assertEqual(
            set(token_prog.capability_dependencies),
            {
                "activation.selected_tap.fixed",
                "activation.source_zone_change.fixed",
                "combat.attack.vigilance",
                "token.creation.fixed_definition",
            },
        )

        # Fail-closed: mana abilities and compound tap versions still refuse sacrifice_source.
        mana_ability = SimpleNamespace(
            zones=("battlefield",), forecast=False, complex_symbols=(),
            untap_source=False, discard_source=False, sacrifice_source=True,
            exile_source=False, life_payment=0, energy_payment=0,
            random_discard_payment=None, loyalty_delta=None, choices=(),
            uncompiled_costs=("Tap two untapped creatures you control",),
            mana_ability=True, tap_source=False,
        )
        self.assertIs(fixed_activated_tap_cost(mana_ability), mana_ability)
        compound_ability = SimpleNamespace(
            **{**mana_ability.__dict__, "mana_ability": False,
               "uncompiled_costs": ("Tap two untapped artifacts and/or creatures you control",)}
        )
        self.assertIsNotNone(fixed_tap_activation_cost_choice(compound_ability.uncompiled_costs[0]).tap_schema_version)
        self.assertIs(fixed_activated_tap_cost(compound_ability), compound_ability)

    def test_kresh_the_bloodbraided_optional_death_power_counters(self) -> None:
        record = self.db.lookup("Kresh the Bloodbraided", fuzzy=False)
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
        self.assertEqual(prog.provenance.get("template_id"), "fixed-counter-creature-death-trigger-optional-v1")
        self.assertEqual(
            set(prog.capability_dependencies),
            {
                "counter.producer.fixed_effect",
                "counter.producer.optional_fixed_event_trigger",
                "quantity_expression.declared_effect_amount",
                "quantity_expression.scalar_effect_amount",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            },
        )
        bound = bind_semantic_program_runtime(
            prog, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(bound["strict"], bound)
        self.assertEqual(bound["blockers"], [])

        # Behavioral: death context seals EVENT_OBJECT snapshot and resolves exact power via native runtime.
        dead = SimpleNamespace(ref="dead-1", object_id="obj-dead", logical_object_id="log-dead")
        ctx = death_object_power_counter_trigger_context(
            prog, "creature.dies",
            {"card": "dead-1", "card_object_identity": "log-dead", "power": 5, "toughness": 3, "mana_value": 4},
            [dead],
        )
        item = SimpleNamespace(controller="A", source_object_id="obj-kresh", context=ctx)
        host = SimpleNamespace(state=SimpleNamespace(cards={}))
        self.assertEqual(resolve_scalar_effect_amount(host, prog.effects[0]["effect"]["amount"], item), 5)

        # Negative: zero-power creature resolves to 0; non-death event or missing power returns empty context.
        zero_ctx = death_object_power_counter_trigger_context(
            prog, "creature.dies",
            {"card": "dead-0", "card_object_identity": "log-0", "power": 0, "toughness": 2, "mana_value": 1},
            [SimpleNamespace(ref="dead-0", object_id="obj-0", logical_object_id="log-0")],
        )
        zero_item = SimpleNamespace(controller="A", source_object_id="obj-kresh", context=zero_ctx)
        self.assertEqual(resolve_scalar_effect_amount(host, prog.effects[0]["effect"]["amount"], zero_item), 0)
        self.assertEqual(
            death_object_power_counter_trigger_context(
                prog, "creature.enter",
                {"card": "dead-1", "card_object_identity": "log-dead", "power": 5},
                [dead],
            ),
            {},
        )
        self.assertEqual(
            death_object_power_counter_trigger_context(
                prog, "creature.dies",
                {"card": "dead-1", "card_object_identity": "log-dead"},
                [dead],
            ),
            {},
        )

        # Fail-closed: altering counter kind, recipient, or characteristic rejects node capabilities.
        bad_child = {**prog.effects[0]["effect"], "counter": "-1/-1"}
        self.assertEqual(
            optional_fixed_counter_event_trigger_node_capabilities(
                effects=({**prog.effects[0], "effect": bad_child},),
                target_schema=None,
                mechanic_ids=prog.coverage,
            ),
            (),
        )
        bad_target = replace(
            prog,
            effects=({**prog.effects[0], "effect": {**prog.effects[0]["effect"], "card": "$target.0"}},),
        )
        self.assertEqual(
            optional_fixed_counter_event_trigger_node_capabilities(
                effects=bad_target.effects, target_schema=None, mechanic_ids=prog.coverage,
            ),
            (),
        )
        # Mutated Oracle text (toughness instead of power, or non-optional wording mismatch) must not match.
        mutated = replace(record, oracle_text=record.oracle_text.replace("that creature's power", "that creature's toughness"))
        self.assertNotEqual(
            compile_oracle_card(mutated, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
