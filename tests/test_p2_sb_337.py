"""Focused Stage B unit tests for P2 Batch 7 ``p2-sb-337`` (``p2-b7-37``).

Covers:
1. Momir Vig, Simic Visionary (``6202d1cf-5359-4783-846d-7f35460e42b4``)
2. Orzhov Pontiff (``3620ef25-d9e2-4460-b25f-592ff7df681b``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_06_runtime import (
    MOMIR_VIG_BLUE_OP,
    MOMIR_VIG_BLUE_STATS_KEY,
    MOMIR_VIG_GREEN_OP,
    MOMIR_VIG_GREEN_STATS_KEY,
    ORZHOV_PONTIFF_HAUNT_OP,
    ORZHOV_PONTIFF_HAUNT_STATS_KEY,
    ORZHOV_PONTIFF_MODAL_OP,
    ORZHOV_PONTIFF_MODAL_STATS_KEY,
    ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS,
    ORZHOV_PONTIFF_MODE_PUMP_OWN,
    P2_B7_37_OPS,
    bind_p2_b7_37_effect,
    get_haunted_creature_ref,
    is_blue_creature_spell,
    is_green_creature_spell,
)
from tests.common import resolve_pinned_card_db
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card
from runtime_assertion_support import make_basic_state
from fake_runtime_support import FakeSeededLoggedSink

MOMIR_OID = "6202d1cf-5359-4783-846d-7f35460e42b4"
PONTIFF_OID = "3620ef25-d9e2-4460-b25f-592ff7df681b"
SPEC_PATH = Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_37.json"


class _FakeSink(FakeSeededLoggedSink):
    """Minimal sink mirroring GameState + logging + deterministic RNG."""

    def __init__(self, state: GameState, card_db: CardDatabase, seed: int = 17) -> None:
        super().__init__(state, card_db, seed=seed)


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    return make_basic_state('test-p2-sb-337', seats=seats, active_player=None, seed=None, turn_sequence=None, zones=('stack',))


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    colors: list[str] | None = None,
) -> CardInstance:
    anns: dict = {}
    if type_line:
        anns["type_line"] = type_line
    if colors is not None:
        anns["colors"] = list(colors)
    card = _build_card_instance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=printed_name,
        zone=zone,
        owner=owner,
        controller=controller or owner,
        annotations=anns,
    )
    return place_zone_card(state, card, seat=card.owner, dedup=True)


def _make_trigger_item(
    *,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_effect: dict | None = None,
) -> StackItem:
    effect = {"op": op, "p2_b7_37_version": 1, "controller": controller}
    if extra_effect:
        effect.update(extra_effect)
    return StackItem(
        ref=stack_id,
        stack_id=stack_id,
        label=label,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context={"effects": [effect]},
    )


class TestP2Sb337(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_337(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            self.assertEqual(handler["expected_node_count"], len(handler["nodes"]))

        registry = default_semantic_choice_registry()
        for op in P2_B7_37_OPS:
            choice_handler = registry.handler_for_operation(op)
            self.assertIsNotNone(choice_handler, f"Missing handler for {op}")
            self.assertEqual(choice_handler.operation, op)
            self.assertEqual(choice_handler.schema_version, 1)
            self.assertTrue(choice_handler.capability)
            self.assertTrue(choice_handler.capability_dependencies)
            self.assertTrue(choice_handler.rule_references)

    def test_momir_vig_and_orzhov_pontiff_db_oracle_text_p2_sb_337(self) -> None:
        momir = self.card_db.by_oracle_id(MOMIR_OID)
        pontiff = self.card_db.by_oracle_id(PONTIFF_OID)
        self.assertIsNotNone(momir)
        self.assertIsNotNone(pontiff)
        self.assertEqual(momir.name, "Momir Vig, Simic Visionary")
        self.assertEqual(pontiff.name, "Orzhov Pontiff")
        self.assertIn("green creature spell", momir.oracle_text)
        self.assertIn("blue creature spell", momir.oracle_text)
        self.assertIn("Haunt", pontiff.oracle_text)

    def test_momir_vig_green_tutor_top_and_decline_p2_sb_337(self) -> None:
        state = _make_state()
        momir = _add_card(
            state,
            object_id="momir-1",
            oracle_id=MOMIR_OID,
            printed_name="Momir Vig, Simic Visionary",
            zone="battlefield",
            owner="p1",
        )
        # Library bottom -> top: [land-1, crit-a, crit-b, land-2]
        _add_card(state, object_id="land-1", oracle_id="00000000-0000-0000-0000-000000000001", printed_name="Forest", zone="library", owner="p1", type_line="Basic Land — Forest", colors=[])
        _add_card(state, object_id="crit-a", oracle_id="00000000-0000-0000-0000-000000000002", printed_name="Bear A", zone="library", owner="p1", type_line="Creature — Bear", colors=["G"])
        _add_card(state, object_id="crit-b", oracle_id="00000000-0000-0000-0000-000000000003", printed_name="Bear B", zone="library", owner="p1", type_line="Creature — Bear", colors=["G"])
        _add_card(state, object_id="land-2", oracle_id="00000000-0000-0000-0000-000000000004", printed_name="Island", zone="library", owner="p1", type_line="Basic Land — Island", colors=[])

        sink = _FakeSink(state, self.card_db, seed=9)
        self.assertTrue(is_green_creature_spell(sink, momir))
        self.assertTrue(is_blue_creature_spell(sink, momir))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MOMIR_VIG_GREEN_OP)
        item = _make_trigger_item(
            stack_id="trig-g-1",
            label="Momir Vig Green Trigger",
            controller="p1",
            source_object_id="momir-1",
            op=MOMIR_VIG_GREEN_OP,
            extra_effect={"spell_ref": "spell-g-1"},
        )
        _, bound = ("", bind_p2_b7_37_effect(sink, item, item.context["effects"][0]))
        prep = handler.prepare(sink, item, bound)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("crit-a", "crit-b"))

        # Reject non-creature ref
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, "land-1")

        # Decline search -> no shuffle, library order untouched
        orig_order = list(state.players["p1"].zones["library"])
        comp_decline = handler.complete(sink, item, prep.continuation_effect, "decline")
        execute_creation_intent(sink, comp_decline.intents[0])
        self.assertEqual(state.players["p1"].zones["library"], orig_order)
        self.assertFalse(state.players["p1"].stats[MOMIR_VIG_GREEN_STATS_KEY][-1]["shuffled"])

        # Search and choose crit-a -> shuffled and placed on top (index -1)
        comp = handler.complete(sink, item, prep.continuation_effect, "crit-a")
        execute_creation_intent(sink, comp.intents[0])
        lib = state.players["p1"].zones["library"]
        self.assertEqual(lib[-1], "crit-a")
        self.assertEqual(len(lib), 4)
        rec = state.players["p1"].stats[MOMIR_VIG_GREEN_STATS_KEY][-1]
        self.assertTrue(rec["searched"])
        self.assertTrue(rec["shuffled"])
        self.assertEqual(rec["found_ref"], "crit-a")
        self.assertEqual(rec["revealed_refs"], ["crit-a"])
        self.assertTrue(rec["placed_on_top"])

    def test_momir_vig_blue_reveal_creature_and_noncreature_p2_sb_337(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="momir-2",
            oracle_id=MOMIR_OID,
            printed_name="Momir Vig, Simic Visionary",
            zone="battlefield",
            owner="p1",
        )
        # Library bottom -> top: [noncrit-top-next, crit-top]
        _add_card(state, object_id="noncrit-1", oracle_id="00000000-0000-0000-0000-000000000010", printed_name="Island", zone="library", owner="p1", type_line="Basic Land — Island", colors=[])
        _add_card(state, object_id="crit-top", oracle_id="00000000-0000-0000-0000-000000000011", printed_name="Merfolk", zone="library", owner="p1", type_line="Creature — Merfolk", colors=["U"])

        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(MOMIR_VIG_BLUE_OP)
        item = _make_trigger_item(
            stack_id="trig-u-1",
            label="Momir Vig Blue Trigger",
            controller="p1",
            source_object_id="momir-2",
            op=MOMIR_VIG_BLUE_OP,
            extra_effect={"spell_ref": "spell-u-1"},
        )
        bound = bind_p2_b7_37_effect(sink, item, item.context["effects"][0])

        # First reveal: creature -> moved to hand
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        execute_creation_intent(sink, comp.intents[0])
        self.assertIn("crit-top", state.players["p1"].zones["hand"])
        self.assertEqual(state.cards["crit-top"].zone, "hand")
        self.assertTrue(state.players["p1"].stats[MOMIR_VIG_BLUE_STATS_KEY][-1]["moved_to_hand"])

        # Second reveal: noncreature -> stays on top of library
        prep2 = handler.prepare(sink, item, bound)
        comp2 = handler.complete(sink, item, prep2.continuation_effect, None)
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(state.players["p1"].zones["library"][-1], "noncrit-1")
        self.assertNotIn("noncrit-1", state.players["p1"].zones["hand"])
        self.assertFalse(state.players["p1"].stats[MOMIR_VIG_BLUE_STATS_KEY][-1]["moved_to_hand"])

        # Empty library handled cleanly
        state.players["p1"].zones["library"].clear()
        comp3 = handler.complete(sink, item, prep2.continuation_effect, None)
        execute_creation_intent(sink, comp3.intents[0])
        self.assertTrue(state.players["p1"].stats[MOMIR_VIG_BLUE_STATS_KEY][-1]["empty_library"])

    def test_orzhov_pontiff_haunt_exile_and_fizzle_p2_sb_337(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="pontiff-1",
            oracle_id=PONTIFF_OID,
            printed_name="Orzhov Pontiff",
            zone="graveyard",
            owner="p1",
        )
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(ORZHOV_PONTIFF_HAUNT_OP)
        item = _make_trigger_item(
            stack_id="trig-haunt-1",
            label="Orzhov Pontiff Haunt",
            controller="p1",
            source_object_id="pontiff-1",
            op=ORZHOV_PONTIFF_HAUNT_OP,
        )

        # No creatures on battlefield -> auto_continue
        prep_empty = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        # Add legal target creature on p2's battlefield
        _add_card(
            state,
            object_id="host-1",
            oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Target Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            colors=["G"],
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("host-1",))

        comp = handler.complete(sink, item, prep.continuation_effect, "host-1")
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(state.cards["pontiff-1"].zone, "exile")
        self.assertIn("pontiff-1", state.players["p1"].zones["exile"])
        self.assertEqual(get_haunted_creature_ref(sink, "p1", "trig-haunt-1"), "host-1")
        self.assertEqual(state.cards["pontiff-1"].annotations["haunting_ref"], "host-1")
        self.assertIn("trig-haunt-1", state.cards["host-1"].annotations["haunted_by_refs"])

        # Fizzle when haunted target is no longer on battlefield
        state.cards["host-1"].zone = "graveyard"
        comp_fizzle = handler.complete(sink, item, prep.continuation_effect, "host-1")
        execute_creation_intent(sink, comp_fizzle.intents[0])
        self.assertTrue(state.players["p1"].stats[ORZHOV_PONTIFF_HAUNT_STATS_KEY][-1]["fizzled"])

    def test_orzhov_pontiff_modal_pump_and_debuff_p2_sb_337(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="pontiff-2",
            oracle_id=PONTIFF_OID,
            printed_name="Orzhov Pontiff",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="p1-ally",
            oracle_id="00000000-0000-0000-0000-000000000030",
            printed_name="Soldier",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Soldier",
            colors=["W"],
        )
        _add_card(
            state,
            object_id="p2-foe",
            oracle_id="00000000-0000-0000-0000-000000000031",
            printed_name="Goblin",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Goblin",
            colors=["R"],
        )
        sink = _FakeSink(state, self.card_db)
        handler = default_semantic_choice_registry().handler_for_operation(ORZHOV_PONTIFF_MODAL_OP)
        item = _make_trigger_item(
            stack_id="trig-modal-1",
            label="Orzhov Pontiff Modal",
            controller="p1",
            source_object_id="pontiff-2",
            op=ORZHOV_PONTIFF_MODAL_OP,
        )

        # Choice request offers both modes
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(
            prep.request.choice.legal_values,
            (ORZHOV_PONTIFF_MODE_PUMP_OWN, ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS),
        )

        # Mode 1: pump own creatures +1/+1
        comp_pump = handler.complete(sink, item, prep.continuation_effect, ORZHOV_PONTIFF_MODE_PUMP_OWN)
        execute_creation_intent(sink, comp_pump.intents[0])
        self.assertEqual(state.cards["pontiff-2"].annotations.get("power_mod"), 1)
        self.assertEqual(state.cards["p1-ally"].annotations.get("power_mod"), 1)
        self.assertEqual(state.cards["p1-ally"].annotations.get("toughness_mod"), 1)
        self.assertEqual(state.cards["p2-foe"].annotations.get("power_mod", 0), 0)

        # Mode 2: debuff opponent creatures -1/-1 (with pre-bound mode auto_continue)
        bound_debuff = bind_p2_b7_37_effect(
            sink,
            item,
            {**item.context["effects"][0], "mode": "debuff"},
        )
        prep_debuff = handler.prepare(sink, item, bound_debuff)
        self.assertIsNone(prep_debuff.request)
        self.assertIsNotNone(prep_debuff.auto_continue)
        comp_debuff = handler.complete(sink, item, prep_debuff.continuation_effect, None)
        execute_creation_intent(sink, comp_debuff.intents[0])
        self.assertEqual(state.cards["p2-foe"].annotations.get("power_mod"), -1)
        self.assertEqual(state.cards["p2-foe"].annotations.get("toughness_mod"), -1)
        self.assertEqual(state.cards["p1-ally"].annotations.get("power_mod"), 1)
        self.assertEqual(len(state.players["p1"].stats[ORZHOV_PONTIFF_MODAL_STATS_KEY]), 2)

    def test_single_line_haunt_effect_nodes_compile_and_fail_closed(self) -> None:
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.carddb import CardRecord
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules import haunt
        from quorune.rules.capabilities import load_default_capability_registry

        registry = load_default_capability_registry()
        for name, oracle_id, mana_cost, mana_value, power, toughness, type_line, oracle_text in (
            (
                "Orzhov Euthanist",
                "3cc82a02-2906-4411-aebf-474b0735bb53",
                "{2}{B}",
                3,
                "2",
                "2",
                "Creature \u2014 Human Assassin",
                "Haunt (When this creature dies, exile it haunting target creature.)\nWhen this creature enters or the creature it haunts dies, destroy target creature that was dealt damage this turn.",
            ),
            (
                "Blind Hunter",
                "a731f5bc-892c-4857-9590-4fa31c1caf00",
                "{2}{W}{B}",
                4,
                "2",
                "2",
                "Creature \u2014 Bat",
                "Flying\nHaunt (When this creature dies, exile it haunting target creature.)\nWhen this creature enters or the creature it haunts dies, target player loses 2 life and you gain 2 life.",
            ),
            (
                "Absolver Thrull",
                "a9002245-0f33-48cb-96d3-fde884236eb5",
                "{3}{W}",
                4,
                "2",
                "3",
                "Creature \u2014 Thrull Cleric",
                "Haunt (When this creature dies, exile it haunting target creature.)\nWhen this creature enters or the creature it haunts dies, destroy target enchantment.",
            ),
            (
                "Belfry Spirit",
                "c171065f-7947-4161-a481-1ea2d3ce8422",
                "{3}{W}{W}",
                5,
                "1",
                "1",
                "Creature \u2014 Spirit",
                "Flying\nHaunt (When this creature dies, exile it haunting target creature.)\nWhen this creature enters or the creature it haunts dies, create two 1/1 black Bat creature tokens with flying.",
            ),
            (
                "Exhumer Thrull",
                "cd2ae326-1a74-4b67-9718-92b6a209303b",
                "{5}{B}",
                6,
                "3",
                "3",
                "Creature \u2014 Thrull",
                "Haunt (When this creature dies, exile it haunting target creature.)\nWhen this creature enters or the creature it haunts dies, return target creature card from your graveyard to your hand.",
            ),
        ):
            with self.subTest(card=name):
                record = CardRecord(
                    oracle_id=oracle_id, name=name, mana_cost=mana_cost, mana_value=mana_value,
                    type_line=type_line, oracle_text=oracle_text, power=power, toughness=toughness,
                    loyalty=None, defense=None, colors=(), color_identity=(),
                    keywords=("Flying",) if "Flying\n" in oracle_text else (),
                    produced_mana=(), layout="normal", released_at="2006-02-01",
                    legalities={"commander": "legal"}, faces=(), raw={},
                )
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                nodes = [n for n in ir.faces[0].nodes if n.template_id in (haunt.HAUNT_TEMPLATE, haunt.HAUNT_EFFECT_TEMPLATE)]
                self.assertEqual(3, len(nodes), name)
                haunt_node = next(n for n in nodes if n.template_id == haunt.HAUNT_TEMPLATE)
                entry_node = next(n for n in nodes if n.template_id == haunt.HAUNT_EFFECT_TEMPLATE and n.active_zone == "battlefield")
                exile_node = next(n for n in nodes if n.template_id == haunt.HAUNT_EFFECT_TEMPLATE and n.active_zone == "exile")
                self.assertEqual(haunt.HAUNT_EVENT, haunt_node.event)
                self.assertEqual("permanent.enter.self", entry_node.event)
                self.assertEqual("permanent.graveyard", exile_node.event)
                self.assertEqual(haunt.haunted_departure_condition(), exile_node.event_condition)
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, entry_node.runtime_coverage)
                self.assertIn(haunt.EXILE_LINK_COVERAGE, exile_node.runtime_coverage)
                self.assertNotIn(haunt.HAUNT_CAPABILITY, entry_node.capability_dependencies)
                self.assertNotIn(haunt.HAUNT_CAPABILITY, exile_node.capability_dependencies)
                # Verify haunt_program_dependencies validates both entry and exile programs.
                for node in (entry_node, exile_node):
                    program = SimpleNamespace(
                        ability_id="trigger:test", handlers=(), cost_schema=None, trigger_limit=None,
                        provenance={"template_id": node.template_id},
                        capability_dependencies=node.capability_dependencies,
                        event_condition=node.event_condition,
                        effects=node.effects, target_schema=node.target_schema,
                        coverage=(*node.mechanics, *node.runtime_coverage),
                        event=node.event, active_zone=node.active_zone,
                    )
                    deps = haunt.haunt_program_dependencies(program)
                    self.assertTrue(deps)
                # Negative control: swapping exile coverage onto battlefield fails closed.
                bad_program = SimpleNamespace(
                    ability_id="trigger:test", handlers=(), cost_schema=None, trigger_limit=None,
                    provenance={"template_id": entry_node.template_id},
                    capability_dependencies=entry_node.capability_dependencies,
                    event_condition=None,
                    effects=entry_node.effects, target_schema=entry_node.target_schema,
                    coverage=(*entry_node.mechanics, haunt.EXILE_LINK_COVERAGE),
                    event="permanent.enter.self", active_zone="battlefield",
                )
                with self.assertRaises(ValueError):
                    haunt.haunt_program_dependencies(bad_program)
                # Negative control: mixing HAUNT_CAPABILITY into linked effect fails closed.
                mixed_program = SimpleNamespace(
                    ability_id="trigger:test", handlers=(), cost_schema=None, trigger_limit=None,
                    provenance={"template_id": exile_node.template_id},
                    capability_dependencies=(*exile_node.capability_dependencies, haunt.HAUNT_CAPABILITY),
                    event_condition=exile_node.event_condition,
                    effects=exile_node.effects, target_schema=exile_node.target_schema,
                    coverage=(*exile_node.mechanics, *exile_node.runtime_coverage),
                    event=exile_node.event, active_zone=exile_node.active_zone,
                )
                with self.assertRaises(ValueError):
                    haunt.haunt_program_dependencies(mixed_program)


if __name__ == "__main__":
    unittest.main()
