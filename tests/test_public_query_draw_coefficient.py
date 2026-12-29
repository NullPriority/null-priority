from __future__ import annotations

"""Public query draw coefficients (CR 121.1 / live opponent comparisons)."""

import json
import unittest

from common import minimal_card_record
from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.compiler.public_query_effect_amounts import (
    PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC,
    public_query_effect_amount_template,
)
from quorune.live_battlefield_quantity_model import FEWER_CREATURES_VERSION
from quorune.oracle_ir import _effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantics import SemanticRegistry
from common import ROOT
import test_public_query_effect_amounts as query_tests


class _NoRulings:
    def rulings(self, card):
        return ()


def _saga_record(text: str, *, suffix: int, name: str = "Generic Comparison Saga"):
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{2}{W}{U}{B}",
        mana_value=5.0,
        type_line="Enchantment — Saga",
        oracle_text=text,
    )


class PublicQueryDrawCoefficientCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_draw_coefficients_parse_exact_positive_counts_and_number_agreement(self):
        compile_fixed = lambda text: _effect_template(text, card_name="Generic Source")
        valid = (
            ("Draw a card for each opponent who controls fewer creatures than you.", 1),
            ("Draw one card for each opponent who controls fewer creatures than you.", 1),
            ("Draw 1 card for each opponent who controls fewer creatures than you.", 1),
            ("Draw two cards for each opponent who controls fewer creatures than you.", 2),
            ("Draw three cards for each creature you control.", 3),
            ("Draw 12 cards for each land you control.", 12),
            ("Draw cards equal to the number of creatures you control.", 1),
        )
        for text, expected in valid:
            with self.subTest(text=text):
                result = public_query_effect_amount_template(
                    text, source_name="Generic Source", compile_fixed=compile_fixed
                )
                self.assertIsNotNone(result)
                template_id, effects, target_schema, mechanics = result
                self.assertEqual("public-query-draw-amount-v1", template_id)
                self.assertIsNone(target_schema)
                self.assertIn(PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC, mechanics)
                self.assertEqual(expected, effects[0]["count"]["coefficient"])

        rejected = (
            "Draw a cards for each creature you control.",
            "Draw one cards for each creature you control.",
            "Draw 1 cards for each creature you control.",
            "Draw an card for each creature you control.",
            "Draw two card for each creature you control.",
            "Draw 0 cards for each creature you control.",
            "Draw X cards for each creature you control.",
            "Draw two cards for each opponent who controls no more creatures than you.",
        )
        for text in rejected:
            with self.subTest(rejected=text):
                self.assertIsNone(
                    public_query_effect_amount_template(
                        text, source_name="Generic Source", compile_fixed=compile_fixed
                    )
                )

    def test_three_chapter_saga_compiles_exact_and_binds_strictly(self):
        record = _saga_record(
            "(As this Saga enters and after your draw step, add a lore counter. Sacrifice after III.)\n"
            "I — Create a 2/2 white Soldier creature token with vigilance for each opponent you have.\n"
            "II — Each opponent sacrifices a creature of their choice.\n"
            "III — Draw two cards for each opponent who controls fewer creatures than you.",
            suffix=2800101,
        )
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        program = _compile_best_available_card_program_from_ir(
            _NoRulings(),
            record,
            ir,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(0, len(program.residuals))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review"
        )
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertEqual("capability_closed", bound["trust_basis"])
        ch3 = next(ability for ability in program.abilities if ability.event == "saga.chapter.3")
        self.assertEqual("draw", ch3.effects[0]["op"])
        self.assertTrue(ch3.effects[0]["private"])
        count = ch3.effects[0]["count"]
        self.assertEqual("public_query_effect_amount", count["kind"])
        self.assertEqual(2, count["coefficient"])
        self.assertEqual(FEWER_CREATURES_VERSION, count["quantity"]["schema_version"])
        self.assertEqual("source_opponents", count["quantity"]["controller_relation"])
        self.assertEqual(
            ("controller_relation", "exclude_source", "kind", "query", "schema_version"),
            tuple(sorted(count["quantity"])),
        )

    def test_withdrawing_live_battlefield_count_blocks_comparison_draw_only(self):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(
            cap
            for cap in raw["capabilities"]
            if cap["id"] == "quantity_expression.live_battlefield_count"
        ).update(status="blocked", blockers=["Withdrawn for negative gate check"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)

        comparison = query_tests.query_amount_record(
            "Draw two cards for each opponent who controls fewer creatures than you.",
            suffix=2800102,
        )
        controlled = query_tests.query_amount_record(
            "Draw two cards for each creature you control.",
            suffix=2800103,
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                comparison, capability_registry=withdrawn, capability_profile="commander_review"
            ).status,
        )
        self.assertEqual(
            "exact",
            compile_oracle_card(
                controlled, capability_registry=withdrawn, capability_profile="commander_review"
            ).status,
        )


class PublicQueryDrawCoefficientRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        query_tests.PublicQueryEffectAmountRuntimeTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "db") and cls.db is not None:
            cls.db.close()
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()
    session = query_tests.PublicQueryEffectAmountRuntimeTests.session
    program = query_tests.PublicQueryEffectAmountRuntimeTests.program
    token = staticmethod(query_tests.PublicQueryEffectAmountRuntimeTests.token)
    stack_program = staticmethod(query_tests.PublicQueryEffectAmountRuntimeTests.stack_program)
    resolve = staticmethod(query_tests.PublicQueryEffectAmountRuntimeTests.resolve)

    def test_multiplayer_coefficient_two_draws_per_qualifying_active_opponent_with_privacy_and_rollback(self):
        session = self.session(28_002_001, players=4)
        engine = session.engine
        # A controls 2; B controls 1 (fewer); C controls 0 (fewer); D controls 2 (tied).
        for index in range(2):
            self.token(engine, "A", name=f"Ally {index}", type_line="Token Creature — Soldier")
            self.token(engine, "D", name=f"Peer {index}", type_line="Token Creature — Soldier")
        self.token(engine, "B", name="Sole", type_line="Token Creature — Soldier")

        draw_program = self.program(
            "Draw two cards for each opponent who controls fewer creatures than you.",
            suffix=28_002_001,
        )
        item = self.stack_program(engine, draw_program, suffix=28_002_001, controller="A", kind="spell")
        hand_before = len(engine.state.players["A"].zones["hand"])
        self.resolve(engine, item, draw_program)
        hand_after = engine.state.players["A"].zones["hand"]
        self.assertEqual(hand_before + 4, len(hand_after))

        # Drawn cards remain hidden from all opponents.
        for seat in "BCD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            for object_id in hand_after[hand_before:]:
                self.assertNotIn(engine.state.cards[object_id].ref, packet)

        # Rollback: an illegal action does not mutate state hash.
        before_hash = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", {"action_id": "invalid:action"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

        # Departed opponent with 0 creatures is excluded on a second resolution.
        engine.state.players["C"].in_game = False
        item_after_departure = self.stack_program(
            engine, draw_program, suffix=28_002_002, controller="A", kind="spell"
        )
        second_before = len(engine.state.players["A"].zones["hand"])
        self.resolve(engine, item_after_departure, draw_program)
        self.assertEqual(second_before + 2, len(engine.state.players["A"].zones["hand"]))

        # Zero qualifying opponents draws zero cards without error.
        for index in range(2):
            self.token(engine, "B", name=f"Catchup {index}", type_line="Token Creature — Soldier")
        item_zero = self.stack_program(
            engine, draw_program, suffix=28_002_003, controller="A", kind="spell"
        )
        zero_before = len(engine.state.players["A"].zones["hand"])
        self.resolve(engine, item_zero, draw_program)
        self.assertEqual(zero_before, len(engine.state.players["A"].zones["hand"]))
