"""Focused compiler and runtime coverage for Dreadhound's multi-event trigger."""

from __future__ import annotations

import unittest

from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_multi_event_bindings import graveyard_creature_transition_binding
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_subscriptions import (
    CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_TEMPLATE,
    creature_death_or_library_graveyard_condition,
    creature_death_or_library_graveyard_loss_effect,
)
from quorune.semantics import SemanticRegistry
from quorune.trigger_discovery import semantic_event_condition_matches
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()


class DreadhoundTriggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_dreadhound_compiles_exact_and_binds_strictly(self):
        record = self.db.lookup("Dreadhound", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        mill_node, life_node = nodes
        self.assertEqual("mill-fixed-controller-v1", mill_node.template_id)
        self.assertEqual(
            CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1),
            life_node.template_id,
        )
        self.assertEqual(
            (creature_death_or_library_graveyard_loss_effect(),),
            life_node.effects,
        )
        self.assertIn("life.change.effect", life_node.capability_dependencies)
        self.assertIn("trigger.subscription.fixed_multi_event", life_node.capability_dependencies)

        program = compile_best_available_card_program(
            self.db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_binding_rejects_mismatched_event_or_amount(self):
        self.assertIsNotNone(
            graveyard_creature_transition_binding(
                "Whenever a creature dies or a creature card is put into a graveyard from a library, each opponent loses 1 life.",
                card_name="Dreadhound",
            )
        )
        for text in (
            "Whenever a creature dies or a creature card is put into a graveyard from a library, each opponent loses 2 life.",
            "Whenever a creature dies or a creature card is put into a graveyard from a hand, each opponent loses 1 life.",
            "Whenever a creature dies or a card is put into a graveyard from a library, each opponent loses 1 life.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(graveyard_creature_transition_binding(text, card_name="Dreadhound"))

    def test_subscription_conditions_match_only_deaths_and_library_creatures(self):
        condition = creature_death_or_library_graveyard_condition()
        subscriptions = condition["event_subscriptions"]
        death_sub = next(s for s in subscriptions if s["event"] == "creature.dies")
        gy_sub = next(s for s in subscriptions if s["event"] == "card.enter_graveyard")
        self.assertIsNone(death_sub["condition"])
        self.assertTrue(
            semantic_event_condition_matches(
                None, gy_sub["condition"], source=None,
                context={"from": "library", "types": ["creature"]},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                None, gy_sub["condition"], source=None,
                context={"from": "library", "types": ["instant"]},
            )
        )
        self.assertFalse(
            semantic_event_condition_matches(
                None, gy_sub["condition"], source=None,
                context={"from": "hand", "types": ["creature"]},
            )
        )
