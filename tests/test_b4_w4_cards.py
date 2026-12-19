"""Focused tests for Batch 4 Wave 4 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
from types import SimpleNamespace
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.direct_target import direct_permanent_target_spec
from quorune.compiler.mill_templates import (
    SELECTED_GRAVEYARD_MILL_MECHANIC,
    SELECTED_GRAVEYARD_MILL_TEMPLATE,
    selected_player_graveyard_mill_template,
)
from quorune.entry_counter_model import (
    DynamicEntryCounterAmountSpec,
    DynamicEntryCounterCalculation,
    DynamicEntryCounterValueSource,
    EntryCounterError,
)
from quorune.entry_counters import dynamic_entry_counter_amount
from quorune.milling import mill_request
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.mill_capability_shapes import (
    fixed_mill_node_capabilities,
    selected_graveyard_mill_payload_dependencies,
)
from quorune.selected_graveyard_mill_count import (
    SELECTED_GRAVEYARD_MILL_CAPABILITY,
    SelectedGraveyardMillCount,
)
from quorune.semantic_runtime.generic import MillHandler
from quorune.semantic_runtime.zone_move_intent import MillCardsIntent
from quorune.spell_mana_counts import MANA_SPENT_COUNTS_CAPABILITY

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch4Wave4CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_hidden_dragonslayer_numeric_controller_order_exact_and_strict(self) -> None:
        record = self.db.lookup("Hidden Dragonslayer", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 3)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        # Both word orders yield the exact same closed target schema.
        a = direct_permanent_target_spec("target creature with power 4 or greater an opponent controls")
        b = direct_permanent_target_spec("target creature an opponent controls with power 4 or greater")
        self.assertIsNotNone(a)
        self.assertEqual(a, b)
        self.assertEqual(a.controller_relation, "opponent")
        self.assertEqual(a.numeric_characteristic.value, 4)

        you = direct_permanent_target_spec("target creature with power 2 or less you control")
        self.assertIsNotNone(you)
        self.assertEqual(you.controller_relation, "you")
        self.assertEqual(you.numeric_characteristic.value, 2)

        # Negative mutation must not parse malformed phrasing.
        self.assertIsNone(
            direct_permanent_target_spec("target creature with power 4 or greater maybe an opponent controls")
        )
        mut = replace(record, oracle_text=record.oracle_text.replace("power 4 or greater", "power 4 or more"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_keening_stone_selected_graveyard_mill_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Keening Stone", fuzzy=False)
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
        self.assertEqual(prog.provenance.get("template_id"), SELECTED_GRAVEYARD_MILL_TEMPLATE)
        self.assertEqual(
            set(prog.capability_dependencies),
            {"target.revalidate_resolution", "zone.mill.fixed", SELECTED_GRAVEYARD_MILL_CAPABILITY},
        )
        # Must NOT mislabel single-target Keening Stone with any_number targeting.
        self.assertNotIn("target.selection.any_number", prog.capability_dependencies)
        bound = bind_semantic_program_runtime(
            prog, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(bound["strict"], bound)
        self.assertEqual(bound["blockers"], [])

        # Negative compiler mutations.
        for bad_text in (
            "Target opponent mills X cards, where X is the number of cards in that player's graveyard.",
            "Target player mills X cards, where X is the number of cards in your graveyard.",
        ):
            self.assertIsNone(selected_player_graveyard_mill_template(bad_text))

        # Fail-closed payload/capability validation.
        effect = {"op": "mill", "player": "$target.0", "count": SelectedGraveyardMillCount().to_dict()}
        with self.assertRaises(ValueError):
            selected_graveyard_mill_payload_dependencies({**effect, "player": "$controller"})
        with self.assertRaises(ValueError):
            selected_graveyard_mill_payload_dependencies(
                effect,
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "opponent"},
            )
        self.assertEqual(
            fixed_mill_node_capabilities(
                effects=(effect,),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=("mill", SELECTED_GRAVEYARD_MILL_MECHANIC),
            ),
            (),
        )

        # Single-target MillCardsIntent and mill_request count only real cards in target's graveyard.
        intent = MillCardsIntent(
            actor="A", player="B", count=SelectedGraveyardMillCount(), reason="keening_stone",
        )
        self.assertEqual(intent.batch_players, ())
        host = SimpleNamespace(
            _require_seat=lambda seat, in_game=True: None,
            state=SimpleNamespace(
                players={
                    "A": SimpleNamespace(zones={"graveyard": ["a1"]}),
                    "B": SimpleNamespace(zones={"graveyard": ["b1", "b2", "t1"]}),
                },
                cards={
                    "a1": SimpleNamespace(object_kind="card"),
                    "b1": SimpleNamespace(object_kind="card"),
                    "b2": SimpleNamespace(object_kind="card"),
                    "t1": SimpleNamespace(object_kind="token"),
                },
            ),
        )
        req = mill_request(host, actor="A", player="B", count=SelectedGraveyardMillCount(), reason="keening_stone")
        self.assertEqual(req.count, 2)

        # MillHandler rejects missing both player and players.
        ctx = SimpleNamespace(
            actor="A",
            default_reason="keening_stone",
            query=SimpleNamespace(apnap_order=("A", "B"), require_active_seat=lambda s: s),
        )
        handler = MillHandler()
        with self.assertRaises(Exception):
            handler.lower({"op": "mill", "count": SelectedGraveyardMillCount().to_dict()}, ctx)
        plan = handler.lower({"op": "mill", "player": "B", "count": SelectedGraveyardMillCount().to_dict()}, ctx)
        self.assertEqual(plan.intents[0].player, "B")
        self.assertEqual(plan.intents[0].batch_players, ())
        self.assertIsInstance(plan.intents[0].count, SelectedGraveyardMillCount)

    def test_kurbis_mana_spent_entry_counters_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Kurbis, Harvest Celebrant", fuzzy=False)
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

        entry = programs[0]
        self.assertEqual(entry.provenance.get("template_id"), "dynamic-self-entry-counter-v1")
        self.assertIn(MANA_SPENT_COUNTS_CAPABILITY, entry.capability_dependencies)
        self.assertIn("counter.producer.dynamic_self_entry", entry.capability_dependencies)

        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("mana spent to cast it", "colors of mana spent to cast it"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Fail-closed amount spec rejects modified coefficient/offset.
        with self.assertRaises(EntryCounterError):
            DynamicEntryCounterAmountSpec(
                value_source=DynamicEntryCounterValueSource.MANA_SPENT_TOTAL,
                calculation=DynamicEntryCounterCalculation.MULTIPLY,
                coefficient=2,
            )

        # Behavioral resolution: MANA_SPENT_TOTAL returns exact mana spent (5), MANA_WAS_SPENT keeps boolean semantics.
        card = SimpleNamespace(object_id="k1", logical_object_id="l1", ref="k1", owner="A", zone="stack")
        item = SimpleNamespace(
            kind="spell", card_object_id="k1", stack_ref="s1",
            context={"mana_spent_total": 5}, mana_spent_counts=None,
        )
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"k1": card}, stack=[item]),
        )
        spec_total = DynamicEntryCounterAmountSpec(
            value_source=DynamicEntryCounterValueSource.MANA_SPENT_TOTAL,
            calculation=DynamicEntryCounterCalculation.MULTIPLY,
        )
        spec_bool = DynamicEntryCounterAmountSpec(
            value_source=DynamicEntryCounterValueSource.MANA_WAS_SPENT,
            calculation=DynamicEntryCounterCalculation.FIXED_IF_BELOW,
            coefficient=1, minimum=1,
        )
        from unittest.mock import patch

        with patch("quorune.rules.stack_controller_payment_cost.live_spell_for_card", return_value=item), \
             patch("quorune.rules.entry_cast_information.resolving_spell_payment", return_value=None):
            self.assertEqual(
                dynamic_entry_counter_amount(host, card=card, destination_controller="A", amount_spec=spec_total),
                5,
            )
            # FIXED_IF_BELOW with total=5 -> int(5>0)=1 >= minimum=1 -> 0 counters.
            self.assertEqual(
                dynamic_entry_counter_amount(host, card=card, destination_controller="A", amount_spec=spec_bool),
                0,
            )
        # Non-cast entry (not on stack) gets 0 counters under MULTIPLY.
        bf_card = SimpleNamespace(object_id="k1", logical_object_id="l1", ref="k1", owner="A", zone="battlefield")
        self.assertEqual(
            dynamic_entry_counter_amount(host, card=bf_card, destination_controller="A", amount_spec=spec_total),
            0,
        )


if __name__ == "__main__":
    unittest.main()
