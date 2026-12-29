"""Focused tests for Batch 4 Wave 1 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.declaration_costs import normalized_oracle_line
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.per_player_query_life_model import (
    OPPONENT_POISON_THRESHOLD_LIFE_VERSION,
    PerPlayerQueryLifeLossSpec,
    PlayerLifeLossRelation,
    PoisonCounterThresholdLifeLoss,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.per_player_query_life import (
    is_closed_per_player_query_life_program,
    per_player_query_life_program_dependencies,
)
from quorune.semantic_runtime.per_player_query_life import resolve_per_player_query_life
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class Batch4Wave1CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_hexmark_destroyer_hyphenated_ability_word_and_blocker_count(self) -> None:
        # Hyphenated ability words strip cleanly via normalized_oracle_line;
        # intrinsic minimum blockers supports counts four through ten.
        self.assertEqual(
            normalized_oracle_line(
                "Multi-threat Eliminator — This creature can't be blocked except by six or more creatures."
            ),
            "multi-threat eliminator — this creature can't be blocked except by six or more creatures.",
        )
        parsed = parse_declaration_restriction_line(
            "This creature can't be blocked except by six or more creatures."
        )
        self.assertTrue(parsed.exact)
        self.assertEqual(parsed.template.template_id, "intrinsic-minimum-blockers-v1")
        self.assertEqual(parsed.template.mode, "minimum_option_uses")
        self.assertEqual(parsed.template.count, 6)
        self.assertEqual(parsed.declarations, ("block",))
        self.assertEqual(parsed.scope, "source_option")

        # Counts four through ten work for both "except by" and "by more than".
        for word, expected in (("four", 4), ("five", 5), ("seven", 7), ("ten", 10)):
            with self.subTest(word=word):
                p_exc = parse_declaration_restriction_line(
                    f"This creature can't be blocked except by {word} or more creatures."
                )
                self.assertTrue(p_exc.exact)
                self.assertEqual(p_exc.template.count, expected)
                p_max = parse_declaration_restriction_line(
                    f"This creature can't be blocked by more than {word} creatures."
                )
                self.assertTrue(p_max.exact)
                self.assertEqual(p_max.template.count, expected)

        # Negative: out-of-range word rejects cleanly.
        self.assertFalse(
            parse_declaration_restriction_line(
                "This creature can't be blocked except by eleven or more creatures."
            ).exact
        )

        # Full card compiles exact with zero residuals.
        record = self.db.lookup("Hexmark Destroyer", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 2)
        self.assertEqual(programs[1].provenance.get("template_id"), "ordinary-fixed-mana-unearth-v1")

    def test_geordi_la_forge_controller_conditional_unblockable(self) -> None:
        parsed = parse_declaration_restriction_line(
            "Geordi La Forge can't be blocked if you control a Spacecraft.",
            card_name="Geordi La Forge, Innovator",
        )
        self.assertTrue(parsed.exact)
        self.assertEqual(parsed.template.template_id, "intrinsic-public-state-evasion-if-v1")
        self.assertEqual(parsed.scope, "source_option")
        self.assertEqual(parsed.declarations, ("block",))
        self.assertTrue(parsed.template.applies_when_condition)
        condition = parsed.template.condition
        self.assertEqual(condition.kind.value, "query_count_at_least")
        self.assertEqual(condition.amount, 1)
        self.assertEqual(condition.quantity.scope.value, "controller_zone")
        self.assertEqual(condition.quantity.query.zones, ("battlefield",))
        self.assertEqual(condition.quantity.query.types_all, ("artifact",))
        self.assertEqual(condition.quantity.query.subtypes_all, ("spacecraft",))

        # The same board query must apply with opposite polarity for "unless".
        inverse = parse_declaration_restriction_line(
            "This creature can't be blocked unless you control a Spacecraft."
        )
        self.assertTrue(inverse.exact)
        self.assertEqual(inverse.template.template_id, "intrinsic-public-state-evasion-unless-v1")
        self.assertEqual(inverse.template.condition, condition)
        self.assertFalse(inverse.template.applies_when_condition)
        self.assertFalse(parse_declaration_restriction_line(
            "This creature can't be blocked if you control a Spacecraft with an unknown quality."
        ).exact)
        # Defending-player condition also keeps applies_when_condition=True (restriction applies while condition holds).
        def_parsed = parse_declaration_restriction_line(
            "This creature can't be blocked as long as defending player controls an Island."
        )
        self.assertTrue(def_parsed.exact)
        self.assertTrue(def_parsed.template.applies_when_condition)
        self.assertEqual(def_parsed.template.condition.player, "defending_player")

        # Full card compiles exact with zero residuals.
        record = self.db.lookup("Geordi La Forge, Innovator", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 2)
        self.assertEqual(
            programs[0].capability_dependencies,
            ["combat.declaration.public_state_conditions", "combat.declaration.typed_components"],
        )

    def test_feed_the_infection_corrupted_poison_threshold_spell(self) -> None:
        record = self.db.lookup("Feed the Infection", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 1)
        composed = programs[0]
        self.assertEqual(composed.provenance.get("template_id"), "composed-spell-effect-sequence-v1")
        self.assertEqual(len(composed.effects), 3)
        self.assertEqual(composed.effects[2]["op"], "lose_life_each_opponent")
        self.assertIn("life.loss.opponent_poison_counter_threshold", composed.capability_dependencies)
        self.assertIn("life.loss.per_player_public_quantity", composed.capability_dependencies)

        # Standalone poison-threshold spell program passes closure and fails closed on mutations.
        poison_deps = (
            "life.change.effect",
            "life.loss.opponent_poison_counter_threshold",
            "life.loss.per_player_public_quantity",
        )
        poison_prog = replace(
            composed,
            effects=(composed.effects[2],),
            capability_dependencies=list(poison_deps),
            capability_closure=self.registry.closure(poison_deps, profile=composed.capability_closure["profile"]).to_dict(),
        )
        self.assertTrue(is_closed_per_player_query_life_program(poison_prog))
        self.assertTrue(is_closed_per_player_query_life_program(composed))

        # Fail-closed: wrong event, unexpected target_schema, or unexpected cost_schema rejects.
        for bad in (
            replace(poison_prog, event="creature.attacks"),
            replace(poison_prog, target_schema={"count": 1}),
            replace(poison_prog, cost_schema={"text": "{T}"}),
        ):
            with self.assertRaises(ValueError):
                per_player_query_life_program_dependencies(bad)

        # Negative compiler mutation: different threshold prose must not corrupt unrelated text.
        mutated = replace(
            record,
            oracle_text=record.oracle_text.replace("three or more poison counters loses 3 life", "cards in hand loses 3 life"),
        )
        self.assertNotEqual(compile_oracle_card(mutated, capability_registry=self.registry).status, "exact")

        # Behavioral resolution: only opponents with >= 3 poison counters lose 3 life; controller is exempt.
        spec = PerPlayerQueryLifeLossSpec(
            PoisonCounterThresholdLifeLoss(3, 3),
            PlayerLifeLossRelation.OPPONENTS,
            schema_version=OPPONENT_POISON_THRESHOLD_LIFE_VERSION,
        )
        host = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            apnap_order=lambda: ("A", "B", "C", "D"),
            state=SimpleNamespace(
                players={
                    "A": SimpleNamespace(poison=4),  # controller: immune
                    "B": SimpleNamespace(poison=2),  # below threshold
                    "C": SimpleNamespace(poison=3),  # exact threshold
                    "D": SimpleNamespace(poison=7),  # above threshold
                }
            ),
        )
        bound = resolve_per_player_query_life(host, spec.to_dict(), SimpleNamespace(controller="A"))
        self.assertEqual(
            bound["changes"],
            [{"player": "C", "amount": -3}, {"player": "D", "amount": -3}],
        )

    def test_kvort_class_raider_turn_source_and_creatures_hexproof(self) -> None:
        record = self.db.lookup("K'Vort-Class Raider", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        static = next(n for n in ir.faces[0].nodes if n.kind == "static_ability" and n.template_id == "controller-turn-source-and-creatures-keyword-v1")
        self.assertTrue(static.exact)
        self.assertEqual(
            set(static.capability_dependencies),
            {
                "continuous.ability.fixed_query_keyword_grant",
                "continuous.characteristics.fixed_public_state",
                "target.protection.hexproof_permanent",
            },
        )
        self.assertEqual(len(static.handlers), 2)
        self.assertEqual(static.handlers[0]["target"]["kind"], "source")
        self.assertEqual(static.handlers[1]["target"]["kind"], "fixed_query")
        self.assertEqual(static.handlers[1]["target"]["predicate"]["types_all"], ["creature"])
        for handler in static.handlers:
            self.assertEqual(handler["source_condition"]["kind"], "controller_turn")
            self.assertEqual(handler["modifier"]["add_abilities"], ["Hexproof"])

        # Negative compiler mutation: opponent's turn or non-creature groups must not match.
        for old, new in (
            ("During your turn", "During each opponent's turn"),
            ("creatures you control", "artifacts you control"),
        ):
            with self.subTest(mutation=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry)
                self.assertNotEqual(mut_ir.status, "exact")


if __name__ == "__main__":
    unittest.main()
