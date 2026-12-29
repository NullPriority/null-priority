"""Unit, contract, and copy-preparation tests for neutral counter-kind cast copies."""

from __future__ import annotations

import copy
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.compiler.commander_cast_copy_nodes import (
    cast_source_copy_node,
    counter_kinds_cast_copy_node,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.model import StackItem
from quorune.rules import all_kind_counter_shapes as shapes
from quorune.rules.all_kind_counter_shapes import (
    COUNTER_KINDS_CAST_COPY_CAPABILITY,
    COUNTER_KINDS_CAST_COPY_COUNT_FIELD,
    COUNTER_KINDS_CAST_COPY_DEPENDENCIES,
    COUNTER_KINDS_CAST_COPY_FIELD,
    COUNTER_KINDS_CAST_COPY_MECHANIC,
    COUNTER_KINDS_CAST_COPY_TEMPLATE_ID,
    all_kind_counter_component_capabilities,
    all_kind_counter_payload_dependencies,
    bind_counter_kinds_cast_copy_instruction,
    capture_counter_kinds_cast_copy_source,
    controller_permanent_counter_kind_count,
    controller_permanent_counter_kinds,
    counter_kinds_cast_copy_condition,
    counter_kinds_cast_copy_instruction,
    counter_kinds_cast_copy_node_capabilities,
    counter_kinds_cast_copy_payload_dependencies,
    counter_kinds_cast_copy_program_dependencies,
    decode_resolving_counter_kinds_cast_copy,
)
from quorune.rules.event_spell_copy_source import EventSpellCopySource
from quorune.semantic_choices.gravestorm import prepare_cast_occurrence_copies


PROFILE = "commander_review"
ORACLE_ID = "e9a08492-3d2c-4c7a-8198-ef4193f5758a"
TRIGGER_LINE = (
    "When you cast this spell, copy it for each kind of counter among permanents you control. "
    "You may choose new targets for the copies."
)
PINNED_DB = Path(r"F:\NullPriority-development\night-1221\pinned-bulk.sqlite3")


def _card(
    object_id: str,
    controller: str,
    *,
    zone: str = "battlefield",
    counters: dict | None = None,
    phased_out: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        ref=object_id,
        controller=controller,
        zone=zone,
        counters={} if counters is None else counters,
        phased_out=phased_out,
    )


def _state(cards: list[SimpleNamespace], *, seats: tuple[str, ...] = ("A", "B", "C", "D")) -> SimpleNamespace:
    return SimpleNamespace(
        players={seat: SimpleNamespace(in_game=True) for seat in seats},
        cards={card.object_id: card for card in cards},
        stack=[],
    )


def _spell_copy_fixture(
    cards: list[SimpleNamespace],
    *,
    spell_controller: str = "A",
    trigger_controller: str = "A",
) -> tuple[SimpleNamespace, SimpleNamespace, dict, SimpleNamespace]:
    spell = StackItem(
        stack_id="original-spell-id",
        ref="SPELL-1",
        kind="spell",
        controller=spell_controller,
        label="Original Bounce Spell",
        card_object_id="spell-card-1",
        semantic_key="test:bounce",
        targets=["PERM-1"],
        modes=[],
        context={
            "target_groups": {},
            "target_snapshots": {},
        },
    )
    source = EventSpellCopySource(
        spell.to_dict(),
        {
            "name": "Original Bounce Spell",
            "type_line": "Instant",
            "mana_cost": "{3}{U}",
        },
        None,
        "spell-card-1@1",
    )
    state = _state(cards)
    state.stack.append(spell)
    effect = {
        **counter_kinds_cast_copy_instruction(),
        "player": trigger_controller,
        "stack": spell.ref,
        "copy_source": source.to_dict(),
    }
    trigger_item = SimpleNamespace(controller=trigger_controller, ref="TRIGGER-1")
    choice_context = SimpleNamespace(
        actor=trigger_controller,
        stack_controller=trigger_controller,
        stack_ref=trigger_item.ref,
        query=SimpleNamespace(active_seats=("A", "B", "C", "D")),
    )
    return SimpleNamespace(state=state), trigger_item, effect, choice_context


class CounterKindsCountTests(unittest.TestCase):
    def test_zero_one_and_three_distinct_kinds_with_duplicates_counted_once(self) -> None:
        empty = _state([])
        self.assertEqual((), controller_permanent_counter_kinds(empty, "A"))
        self.assertEqual(0, controller_permanent_counter_kind_count(empty, "A"))

        one_kind = _state([
            _card("c1", "A", counters={"+1/+1": 3}),
            _card("c2", "A", counters={"+1/+1": 1}),
            _card("c3", "A", counters={}),
        ])
        self.assertEqual(("+1/+1",), controller_permanent_counter_kinds(one_kind, "A"))
        self.assertEqual(1, controller_permanent_counter_kind_count(one_kind, "A"))

        three_kinds = _state([
            _card("c1", "A", counters={"+1/+1": 2, "charge": 4}),
            _card("c2", "A", counters={"+1/+1": 5, "shield": 1}),
            _card("c3", "A", counters={"charge": 1}),
        ])
        self.assertEqual(("+1/+1", "charge", "shield"), controller_permanent_counter_kinds(three_kinds, "A"))
        self.assertEqual(3, controller_permanent_counter_kind_count(three_kinds, "A"))

    def test_opponent_zero_phased_out_and_off_battlefield_counters_are_ignored(self) -> None:
        state = _state([
            _card("mine-1", "A", counters={"+1/+1": 1, "zero": 0}),
            _card("mine-zero", "A", counters={"time": 0, "loyalty": 0}),
            _card("mine-phased", "A", counters={"flying": 1}, phased_out=True),
            _card("mine-gy", "A", zone="graveyard", counters={"finality": 1}),
            _card("mine-exile", "A", zone="exile", counters={"suspend": 2}),
            _card("mine-hand", "A", zone="hand", counters={"fake": 1}),
            _card("opp-b", "B", counters={"charge": 2, "loyalty": 5}),
            _card("opp-c", "C", counters={"stun": 1, "oil": 3}),
            _card("opp-d", "D", counters={"lore": 2}),
        ])
        self.assertEqual(("+1/+1",), controller_permanent_counter_kinds(state, "A"))
        self.assertEqual(1, controller_permanent_counter_kind_count(state, "A"))
        self.assertEqual(("charge", "loyalty"), controller_permanent_counter_kinds(state, "B"))
        self.assertEqual(2, controller_permanent_counter_kind_count(state, "B"))

    def test_malformed_controller_and_counter_maps_fail_closed(self) -> None:
        state = _state([])
        for bad_controller in ("UNKNOWN", "", None, True, 1):
            with self.subTest(controller=bad_controller), self.assertRaises(ValueError):
                controller_permanent_counter_kinds(state, bad_controller)

        bad_cards = [
            _card("non-map", "A", counters=["+1/+1"]),  # type: ignore[arg-type]
            _card("empty-key", "A", counters={"": 1}),
            _card("non-str-key", "A", counters={1: 1}),  # type: ignore[dict-item]
            _card("bool-val", "A", counters={"+1/+1": True}),  # type: ignore[dict-item]
            _card("neg-val", "A", counters={"+1/+1": -1}),
            _card("float-val", "A", counters={"+1/+1": 1.0}),  # type: ignore[dict-item]
            _card("str-val", "A", counters={"+1/+1": "2"}),  # type: ignore[dict-item]
        ]
        for bad in bad_cards:
            with self.subTest(card=bad.object_id), self.assertRaises(ValueError):
                controller_permanent_counter_kinds(_state([bad]), "A")

    def test_total_counter_mutant_is_killed_by_duplicate_kind_witness(self) -> None:
        def total_counters_mutant(state, controller):
            total = 0
            for card in state.cards.values():
                if card.zone == "battlefield" and not card.phased_out and card.controller == controller:
                    total += sum(v for v in card.counters.values() if v > 0)
            return tuple(f"k{i}" for i in range(total))

        witness = CounterKindsCountTests("test_zero_one_and_three_distinct_kinds_with_duplicates_counted_once")
        baseline = unittest.TestResult()
        witness.run(baseline)
        self.assertEqual((0, 0), (len(baseline.failures), len(baseline.errors)))

        mutated = unittest.TestResult()
        with patch.object(shapes, "controller_permanent_counter_kinds", total_counters_mutant):
            CounterKindsCountTests(
                "test_zero_one_and_three_distinct_kinds_with_duplicates_counted_once"
            ).run(mutated)
        self.assertEqual([], mutated.errors)
        self.assertGreaterEqual(len(mutated.failures), 1)


class CounterKindsCompilerTests(unittest.TestCase):
    def test_exact_line_compiles_via_node_and_cast_source_copy_dispatcher(self) -> None:
        span = SourceSpan(0, len(TRIGGER_LINE), 1)
        residuals: list = []
        node = counter_kinds_cast_copy_node(
            node_id="n1",
            line=TRIGGER_LINE,
            material_line=TRIGGER_LINE,
            span=span,
            capability_registry=None,
            capability_profile=PROFILE,
            residuals=residuals,
            printed_card_types=("Instant",),
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertEqual(span, node.span)
        self.assertEqual("spell.cast", node.event)
        self.assertEqual("stack", node.active_zone)
        self.assertEqual(COUNTER_KINDS_CAST_COPY_TEMPLATE_ID, node.template_id)
        self.assertEqual((counter_kinds_cast_copy_instruction(),), node.effects)
        self.assertEqual(counter_kinds_cast_copy_condition(), node.event_condition)
        self.assertIn(COUNTER_KINDS_CAST_COPY_MECHANIC, node.mechanics)
        self.assertEqual(tuple(sorted(COUNTER_KINDS_CAST_COPY_DEPENDENCIES)), node.capability_dependencies)
        self.assertFalse(node.exact)
        self.assertTrue(node.lowerable)
        self.assertTrue(residuals)

        routed = cast_source_copy_node(
            printed_card_types=("Instant",),
            source_name="Synthetic Instant",
            node_id="n1",
            line=f"  {TRIGGER_LINE}  ",
            material_line=" ".join(TRIGGER_LINE.split()),
            span=span,
            capability_registry=None,
            capability_profile=PROFILE,
            residuals=[],
        )
        self.assertIsNotNone(routed)
        assert routed is not None
        self.assertEqual(COUNTER_KINDS_CAST_COPY_TEMPLATE_ID, routed.template_id)

    def test_nearby_non_matching_wordings_and_land_only_fail_closed(self) -> None:
        span = SourceSpan(0, 10, 1)
        bad_lines = (
            "When you cast this spell, copy it for each kind of counter among permanents you control.",
            "When you cast this spell, copy it for each kind of counter among creatures you control. You may choose new targets for the copies.",
            "When you cast this spell, copy it for each kind of counter among artifacts you control. You may choose new targets for the copies.",
            "When you cast this spell, copy it for each kind of counter among permanents. You may choose new targets for the copies.",
            "When you cast this spell, copy it for each counter among permanents you control. You may choose new targets for the copies.",
            "When you cast this spell, copy target spell for each kind of counter among permanents you control. You may choose new targets for the copies.",
            "Whenever you cast a spell, copy it for each kind of counter among permanents you control. You may choose new targets for the copies.",
            f"{TRIGGER_LINE} Draw a card.",
        )
        for line in bad_lines:
            with self.subTest(line=line):
                node = counter_kinds_cast_copy_node(
                    node_id="n1",
                    line=line,
                    material_line=line,
                    span=span,
                    capability_registry=None,
                    capability_profile=PROFILE,
                    residuals=[],
                    printed_card_types=("Instant",),
                )
                self.assertIsNone(node)

        land_node = counter_kinds_cast_copy_node(
            node_id="n1",
            line=TRIGGER_LINE,
            material_line=TRIGGER_LINE,
            span=span,
            capability_registry=None,
            capability_profile=PROFILE,
            residuals=[],
            printed_card_types=("Land",),
        )
        self.assertIsNone(land_node)

    def test_pinned_catalog_line_matches_oracle_text(self) -> None:
        db_env = os.environ.get("QUORUNE_CARD_DB")
        db_path = Path(db_env) if db_env else PINNED_DB
        if not db_path.is_file():
            self.skipTest(f"Card database not found: {db_path}")
        con = sqlite3.connect(str(db_path))
        try:
            row = con.execute(
                "SELECT oracle_text, type_line FROM cards WHERE oracle_id = ?",
                (ORACLE_ID,),
            ).fetchone()
        finally:
            con.close()
        if row is None:
            self.skipTest(f"Oracle ID {ORACLE_ID} not present in subset {db_path.name}")
        oracle_text, type_line = row
        first_line = oracle_text.splitlines()[0].strip()
        self.assertEqual(TRIGGER_LINE, first_line)
        node = counter_kinds_cast_copy_node(
            node_id="n1",
            line=first_line,
            material_line=first_line,
            span=SourceSpan(0, len(first_line), 1),
            capability_registry=None,
            capability_profile=PROFILE,
            residuals=[],
            printed_card_types=tuple(type_line.split()),
        )
        self.assertIsNotNone(node)


class CounterKindsContractAndBindingTests(unittest.TestCase):
    def test_payload_component_and_program_dependencies_fail_closed(self) -> None:
        effect = counter_kinds_cast_copy_instruction()
        self.assertEqual(COUNTER_KINDS_CAST_COPY_DEPENDENCIES, counter_kinds_cast_copy_payload_dependencies(effect))
        self.assertEqual(COUNTER_KINDS_CAST_COPY_DEPENDENCIES, all_kind_counter_payload_dependencies(effect))
        self.assertEqual(
            COUNTER_KINDS_CAST_COPY_DEPENDENCIES,
            counter_kinds_cast_copy_node_capabilities(effects=(effect,), target_schema=None),
        )
        self.assertEqual(
            COUNTER_KINDS_CAST_COPY_DEPENDENCIES,
            all_kind_counter_component_capabilities(
                effects=(effect,),
                target_schema=None,
                mechanic_ids=(COUNTER_KINDS_CAST_COPY_MECHANIC,),
            ),
        )
        program = SimpleNamespace(
            effects=(effect,),
            event="spell.cast",
            active_zone="stack",
            target_schema=None,
            cost_schema=None,
            handlers=(),
            trigger_limit=None,
            event_condition=counter_kinds_cast_copy_condition(),
        )
        self.assertEqual(COUNTER_KINDS_CAST_COPY_DEPENDENCIES, counter_kinds_cast_copy_program_dependencies(program))
        self.assertEqual((), counter_kinds_cast_copy_payload_dependencies({"op": "draw", "player": "$controller", "count": 1}))

        for mutation in (
            {COUNTER_KINDS_CAST_COPY_FIELD: {"schema_version": True}},
            {COUNTER_KINDS_CAST_COPY_FIELD: {"schema_version": 2}},
            {"player": "B"},
            {"stack": "$source"},
            {"copy_source": {}},
            {"extra": 1},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                counter_kinds_cast_copy_payload_dependencies({**effect, **mutation})

        for prog_mutation in (
            {"event": "spell.cast_or_copy"},
            {"active_zone": "battlefield"},
            {"event_condition": None},
            {"target_schema": {"kind": "permanent"}},
            {"cost_schema": {"mana": "{1}"}},
            {"handlers": ({"handler_id": "x"},)},
            {"trigger_limit": {"per_turn": 1}},
        ):
            with self.subTest(prog_mutation=prog_mutation), self.assertRaises(ValueError):
                counter_kinds_cast_copy_program_dependencies(SimpleNamespace(**{**vars(program), **prog_mutation}))

    def test_resolution_time_snapshot_and_copy_preparation_with_zero_one_three(self) -> None:
        # Start with 1 counter kind at cast time; add 2 more before trigger resolves.
        host, trigger, effect, ctx = _spell_copy_fixture([
            _card("p1", "A", counters={"+1/+1": 2}),
            _card("opp", "B", counters={"charge": 9, "oil": 9}),
        ])
        host.state.cards["p2"] = _card("p2", "A", counters={"charge": 1})
        host.state.cards["p3"] = _card("p3", "A", counters={"+1/+1": 4, "shield": 1})
        host.state.cards["p4"] = _card("p4", "A", counters={"flying": 0})
        bound = bind_counter_kinds_cast_copy_instruction(host, trigger, effect)
        self.assertEqual(3, bound[COUNTER_KINDS_CAST_COPY_COUNT_FIELD])

        # Later mutation after snapshot does not change prepared copy count.
        host.state.cards.clear()
        prepared = prepare_cast_occurrence_copies(
            bound,
            ctx,
            decode_resolving_counter_kinds_cast_copy(effect, actor="A", trigger_ref=trigger.ref),
            bound[COUNTER_KINDS_CAST_COPY_COUNT_FIELD],
            reason="Copy spell per distinct counter kind",
        )
        self.assertIsNone(prepared.request)
        copies = prepared.auto_continue.prepend_effects
        self.assertEqual(3, len(copies))
        for row in copies:
            self.assertEqual(("copy_stack_item", "A", "SPELL-1"), (row["op"], row["player"], row["stack"]))
            self.assertNotIn("targets", row)
            decoded = EventSpellCopySource.from_dict(row["copy_source"])
            self.assertEqual("A", decoded.item().controller)
            self.assertEqual(["PERM-1"], decoded.item().targets)

        # Reverse change: 3 kinds at cast time -> 0 kinds at resolution = 0 copies.
        host0, trigger0, effect0, ctx0 = _spell_copy_fixture([
            _card("p1", "A", counters={"+1/+1": 1, "charge": 1, "shield": 1}),
        ])
        host0.state.cards["p1"].counters = {"+1/+1": 0, "charge": 0}
        bound0 = bind_counter_kinds_cast_copy_instruction(host0, trigger0, effect0)
        self.assertEqual(0, bound0[COUNTER_KINDS_CAST_COPY_COUNT_FIELD])
        prepared0 = prepare_cast_occurrence_copies(
            bound0,
            ctx0,
            decode_resolving_counter_kinds_cast_copy(effect0, actor="A", trigger_ref=trigger0.ref),
            bound0[COUNTER_KINDS_CAST_COPY_COUNT_FIELD],
            reason="Copy spell per distinct counter kind",
        )
        self.assertEqual((), prepared0.auto_continue.prepend_effects)

        # Single kind = 1 copy.
        host1, trigger1, effect1, ctx1 = _spell_copy_fixture([
            _card("p1", "A", counters={"charge": 2}),
            _card("p2", "A", counters={"charge": 5}),
        ])
        bound1 = bind_counter_kinds_cast_copy_instruction(host1, trigger1, effect1)
        self.assertEqual(1, bound1[COUNTER_KINDS_CAST_COPY_COUNT_FIELD])
        prepared1 = prepare_cast_occurrence_copies(
            bound1,
            ctx1,
            decode_resolving_counter_kinds_cast_copy(effect1, actor="A", trigger_ref=trigger1.ref),
            bound1[COUNTER_KINDS_CAST_COPY_COUNT_FIELD],
            reason="Copy spell per distinct counter kind",
        )
        self.assertEqual(1, len(prepared1.auto_continue.prepend_effects))

    def test_binding_rejects_rebind_wrong_actor_and_leaves_unrelated_effects(self) -> None:
        host, trigger, effect, _ = _spell_copy_fixture([_card("p1", "A", counters={"+1/+1": 1})])
        bound = bind_counter_kinds_cast_copy_instruction(host, trigger, effect)
        with self.assertRaises(ValueError):
            bind_counter_kinds_cast_copy_instruction(host, trigger, bound)
        with self.assertRaises(ValueError):
            decode_resolving_counter_kinds_cast_copy(effect, actor="B", trigger_ref=trigger.ref)
        with self.assertRaises(ValueError):
            decode_resolving_counter_kinds_cast_copy(effect, actor="A", trigger_ref="SPELL-1")
        unrelated = {"op": "draw", "player": "A", "amount": 1}
        self.assertIs(unrelated, bind_counter_kinds_cast_copy_instruction(host, trigger, unrelated))

    def test_capture_source_validates_zone_card_controller_and_incarnation(self) -> None:
        spell = StackItem(
            stack_id="s1",
            ref="SPELL-1",
            kind="spell",
            controller="A",
            label="Bounce",
            card_object_id="obj-1",
            semantic_key="test:bounce",
            targets=[],
            modes=[],
        )
        host = SimpleNamespace(
            state=SimpleNamespace(stack=[spell]),
            _stack_target_schema=lambda item, program: None,
            semantics={},
            _copyable_characteristics=lambda card: {"name": "Bounce", "type_line": "Instant"},
        )
        host.state.cards = {"obj-1": SimpleNamespace(object_id="obj-1", zone="stack", controller="A")}
        source = SimpleNamespace(
            zone="stack",
            ref="card-1",
            controller="A",
            object_id="obj-1",
            logical_object_id="obj-1@1",
        )
        event = {
            "card": "card-1",
            "controller": "A",
            "stack": "SPELL-1",
            "logical_object_id": "obj-1@1",
        }
        with patch(
            "quorune.rules.event_spell_copy.capture_event_spell_copy_source",
            return_value=SimpleNamespace(to_dict=lambda: {"ok": True}),
        ) as mocked:
            captured = capture_counter_kinds_cast_copy_source(host, source, event)
            self.assertEqual({"ok": True}, captured.to_dict())
            mocked.assert_called_once_with(host, spell)

        for bad_event in (
            {**event, "card": "other"},
            {**event, "controller": "B"},
            {**event, "stack": "MISSING"},
            {**event, "logical_object_id": "obj-1@2"},
        ):
            with self.subTest(event=bad_event), self.assertRaises(ValueError):
                capture_counter_kinds_cast_copy_source(host, source, bad_event)

        wrong_zone = SimpleNamespace(**{**vars(source), "zone": "battlefield"})
        with self.assertRaises(ValueError):
            capture_counter_kinds_cast_copy_source(host, wrong_zone, event)

    def test_failed_bind_preserves_state_snapshot_and_hash_shape(self) -> None:
        host, trigger, effect, _ = _spell_copy_fixture([
            _card("p1", "A", counters={"+1/+1": 2}),
        ])
        snapshot_before = copy.deepcopy(host.state.cards["p1"].counters)
        bad_card = _card("bad", "A", counters={"+1/+1": -3})
        host.state.cards["bad"] = bad_card
        with self.assertRaises(ValueError):
            bind_counter_kinds_cast_copy_instruction(host, trigger, effect)
        self.assertEqual(snapshot_before, host.state.cards["p1"].counters)
        self.assertEqual(1, len(host.state.stack))


class CounterKindsRegistryAwarenessTests(unittest.TestCase):
    def test_capability_id_is_neutral_and_well_formed(self) -> None:
        self.assertEqual("stack.copy.controller_permanent_counter_kinds", COUNTER_KINDS_CAST_COPY_CAPABILITY)
        self.assertNotIn("storm_of_forms", COUNTER_KINDS_CAST_COPY_CAPABILITY)
        self.assertNotIn("p2_wire", COUNTER_KINDS_CAST_COPY_CAPABILITY)
        self.assertIn(COUNTER_KINDS_CAST_COPY_CAPABILITY, COUNTER_KINDS_CAST_COPY_DEPENDENCIES)
        self.assertIn("stack.copy.cast_event_spell", COUNTER_KINDS_CAST_COPY_DEPENDENCIES)


if __name__ == "__main__":
    unittest.main()
