"""Focused compiler, guard, propagation, behavioral, and replay tests for F2 Wave 4 (Stronghold Arena)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.effect_runtime.life_effects import _apply_life
from quorune.oracle_ir import compile_oracle_card
from quorune.paired_kicker import PAIRED_KICKER_PAID_FIELD, PairedKickerPaid, PairedManaKickerSpec
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_selection_capability_shapes import revealed_top_hand_life_effect
from quorune.rules.paired_kicker_entry_life import (
    PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES,
    PAIRED_KICKER_ENTRY_LIFE_FIELD,
    bind_paired_kicker_entry_life,
    paired_kicker_entry_life_effect,
    paired_kicker_entry_life_node_capabilities,
    validate_paired_kicker_entry_life,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_event_resolution_results
from quorune.semantics import SemanticRegistry
from quorune.zone_object_state import ZoneObjectStateError, mark_paired_kicker_paid, stack_entry_cast_facts
from quorune.deck import DeckDefinition, DeckEntry
from quorune.zone_trigger_events import (
    ZoneChangeOccurrence,
    ZoneTriggerEventError,
    normalized_zone_trigger_events,
)
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class F2Wave4Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "f2-wave4.sqlite3"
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

    def test_stronghold_arena_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Stronghold Arena", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        _, entry_node, combat_node = ir.faces[0].nodes
        self.assertEqual("permanent.enter.self", entry_node.event)
        self.assertEqual((paired_kicker_entry_life_effect(3),), entry_node.effects)
        self.assertEqual({"field": "cast_option", "op": "eq", "value": "kicked"}, entry_node.event_condition)
        for cap in PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES:
            self.assertIn(cap, entry_node.capability_dependencies)
        self.assertEqual(
            ({"op": "offer_optional_effect", "player": "$controller", "effects": [revealed_top_hand_life_effect()]},),
            combat_node.effects,
        )
        for cap in ("effect.choice.optional_fixed", "library.select.fixed_controller", "life.change.effect"):
            self.assertIn(cap, combat_node.capability_dependencies)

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

    def test_paired_kicker_entry_life_guards_and_occurrence_propagation(self):
        effect = paired_kicker_entry_life_effect(3)
        self.assertEqual(3, validate_paired_kicker_entry_life(effect))
        self.assertEqual(
            PAIRED_KICKER_ENTRY_LIFE_CAPABILITIES,
            paired_kicker_entry_life_node_capabilities(effects=(effect,), target_schema=None, mechanic_ids=("kicker",)),
        )
        self.assertEqual(
            (),
            paired_kicker_entry_life_node_capabilities(
                effects=(effect,), target_schema={"zones": ["battlefield"]}, mechanic_ids=("kicker",),
            ),
        )
        for bad in (
            {**effect, "delta": 3},
            {**effect, "player": "A"},
            {**effect, PAIRED_KICKER_ENTRY_LIFE_FIELD: {"schema_version": 2, "per_kick": 3}},
            {**effect, PAIRED_KICKER_ENTRY_LIFE_FIELD: {"schema_version": 1, "per_kick": 0}},
            {**effect, "extra": 1},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_paired_kicker_entry_life(bad)

        spec = PairedManaKickerSpec(("{G}", "{W}"))
        one_kick = PairedKickerPaid(spec.fingerprint, spec.prices, 1).to_dict()
        both_kicks = PairedKickerPaid(spec.fingerprint, spec.prices, 3).to_dict()

        # Non-resolving or non-kicked occurrence must reject paired_kicker_paid.
        with self.assertRaises(ZoneTriggerEventError):
            ZoneChangeOccurrence(
                object_id="o1", card_ref="S1", owner="A", origin="hand", destination="battlefield",
                previous_controller="A", current_controller="A",
                previous_logical_object_id="l1", current_logical_object_id="l2",
                zone_change_counter=1, token=False, card_object=True,
                previous_characteristics={"types": ["enchantment"]},
                current_characteristics={"types": ["enchantment"]},
                cast_option="kicked", paired_kicker_paid=one_kick,
            )
        with self.assertRaises(ZoneTriggerEventError):
            ZoneChangeOccurrence(
                object_id="o1", card_ref="S1", owner="A", origin="stack", destination="battlefield",
                previous_controller="A", current_controller="A",
                previous_logical_object_id="l1", current_logical_object_id="l2",
                zone_change_counter=1, token=False, card_object=True,
                previous_characteristics={"types": ["enchantment"]},
                current_characteristics={"types": ["enchantment"]},
                cast_option=None, paired_kicker_paid=one_kick,
            )

        # Valid occurrence propagates paired_kicker_paid to normalized entry event context.
        occ_one = ZoneChangeOccurrence(
            object_id="o1", card_ref="S1", owner="A", origin="stack", destination="battlefield",
            previous_controller="A", current_controller="A",
            previous_logical_object_id="l1", current_logical_object_id="l2",
            zone_change_counter=1, token=False, card_object=True,
            previous_characteristics={"types": ["enchantment"]},
            current_characteristics={"types": ["enchantment"]},
            cast_option="kicked", paired_kicker_paid=one_kick,
        )
        self.assertEqual(one_kick, occ_one.to_dict()[PAIRED_KICKER_PAID_FIELD])
        events = normalized_zone_trigger_events(occ_one)
        self.assertTrue(any(thaw_value(ev.context.get(PAIRED_KICKER_PAID_FIELD)) == one_kick for ev in events))

        # Historical occurrence without paired_kicker_paid omits the key completely.
        occ_plain = ZoneChangeOccurrence(
            object_id="o2", card_ref="S2", owner="A", origin="stack", destination="battlefield",
            previous_controller="A", current_controller="A",
            previous_logical_object_id="l3", current_logical_object_id="l4",
            zone_change_counter=1, token=False, card_object=True,
            previous_characteristics={"types": ["enchantment"]},
            current_characteristics={"types": ["enchantment"]},
        )
        self.assertNotIn(PAIRED_KICKER_PAID_FIELD, occ_plain.to_dict())

        # Binding computes 0 / 3 / 6 cleanly through stack_effect_binding.
        for ctx, expected in (
            ({}, None),
            ({PAIRED_KICKER_PAID_FIELD: one_kick}, {"op": "life", "player": "A", "delta": 3}),
            ({PAIRED_KICKER_PAID_FIELD: both_kicks}, {"op": "life", "player": "A", "delta": 6}),
        ):
            with self.subTest(ctx=ctx):
                _, bound = _bind_event_resolution_results(
                    SimpleNamespace(state=SimpleNamespace(cards={})),
                    SimpleNamespace(kind="triggered_ability", controller="A", semantic_key=None, context=ctx),
                    effect,
                )
                self.assertEqual(expected, bound)

        # Reject malformed item kind.
        with self.assertRaises(Exception):
            _bind_event_resolution_results(
                SimpleNamespace(state=SimpleNamespace(cards={})),
                SimpleNamespace(kind="spell", controller="A", semantic_key=None, context={PAIRED_KICKER_PAID_FIELD: one_kick}),
                effect,
            )

    def test_paired_kicker_stack_facts_and_replay_checkpoint(self):
        game = self.session(7049911)
        engine = game.engine
        card = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="SA-SRC")
        from copy import copy as _copy
        # Construct an isolated stack-zone copy to verify mark_paired_kicker_paid without touching engine invariants.
        stack_card = _copy(card)
        stack_card.zone = "stack"
        stack_card.annotations = {}
        spec = PairedManaKickerSpec(("{G}", "{W}"))
        both_kicks = PairedKickerPaid(spec.fingerprint, spec.prices, 3).to_dict()
        one_kick = PairedKickerPaid(spec.fingerprint, spec.prices, 1).to_dict()

        mark_paired_kicker_paid(stack_card, {PAIRED_KICKER_PAID_FIELD: both_kicks})
        with self.assertRaises(ZoneObjectStateError):
            mark_paired_kicker_paid(stack_card, {PAIRED_KICKER_PAID_FIELD: one_kick})
        facts = stack_entry_cast_facts(stack_card, include_paired_kicker_result=True)
        self.assertEqual("kicked", facts["cast_option"])
        self.assertEqual(both_kicks, facts[PAIRED_KICKER_PAID_FIELD])
        self.assertNotIn(PAIRED_KICKER_PAID_FIELD, stack_entry_cast_facts(stack_card))

        before_life = game.state.players["A"].life
        bound = bind_paired_kicker_entry_life(
            engine,
            SimpleNamespace(kind="triggered_ability", controller="A", context={PAIRED_KICKER_PAID_FIELD: both_kicks}),
            paired_kicker_entry_life_effect(3),
        )
        _apply_life(engine, bound, actor="A", operation="life", reason="Stronghold Arena")
        self.assertEqual(before_life + 6, game.state.players["A"].life)

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )
