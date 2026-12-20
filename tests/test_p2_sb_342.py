"""Tests for P2 Stage B batch ``p2-sb-342`` (bundle ``p2-b7-42``).

Covers:
- Dimir Charm (modal: counter sorcery / destroy power <= 2 / look 3 put 1 back)
- Drown in Filth (mill 4, target creature gets -1/-1 EOT per land in graveyard)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.modal_spells_dimir_drown_runtime import (
    DIMIR_CHARM_CAPABILITY,
    DIMIR_CHARM_MODE_COUNTER,
    DIMIR_CHARM_MODE_DESTROY,
    DIMIR_CHARM_MODE_LOOK,
    DIMIR_CHARM_OP,
    DROWN_IN_FILTH_CAPABILITY,
    DROWN_IN_FILTH_OP,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

OID_DIMIR_CHARM = "4d99e786-585d-4026-9253-19741fb357de"
OID_DROWN_IN_FILTH = "59af03ba-28d0-4f15-b877-2cf3c81d66e1"
OID_SWAMP = "56719f6a-1a6c-4c0a-8d21-18f7d7350b68"
OID_FOREST = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
OID_ISLAND = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
OID_BEARS = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
OID_GIANT = "342199e0-15b6-4824-83da-25caef2592b3"
OID_DIVINATION = "273b339c-964b-4a18-8eb5-ceb8abcdfd9e"
OID_OPT = "713332c1-5bd8-400f-bfff-c1ca0697a043"

DEFAULT_ZONES = ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack")


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {}
    for seat in seats:
        ps = PlayerState(seat=seat, name=seat, in_game=True)
        ps.zones = {z: [] for z in DEFAULT_ZONES}
        players[seat] = ps
    return GameState(
        game_id="test-p2-sb-342",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    effects: list[dict],
    *,
    kind: str = "spell",
    context: dict | None = None,
) -> StackItem:
    ctx = dict(context) if context is not None else {}
    ctx["effects"] = effects
    return StackItem(
        ref=stack_id,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        context=ctx,
    )


class TestP2Sb342(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_342(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b7_42.json")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        dc_db = self.db.by_oracle_id(OID_DIMIR_CHARM)
        dif_db = self.db.by_oracle_id(OID_DROWN_IN_FILTH)
        self.assertEqual(
            spec["handlers"][0]["nodes"][0]["match"]["exact_material"],
            dc_db.oracle_text,
        )
        self.assertEqual(
            spec["handlers"][1]["nodes"][0]["match"]["exact_material"],
            dif_db.oracle_text,
        )

        dc_handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)
        dif_handler = self.registry.handler_for_operation(DROWN_IN_FILTH_OP)
        self.assertIsNotNone(dc_handler)
        self.assertIsNotNone(dif_handler)
        self.assertEqual(dc_handler.capability, DIMIR_CHARM_CAPABILITY)
        self.assertEqual(dif_handler.capability, DROWN_IN_FILTH_CAPABILITY)

    def test_stack_effect_binding_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        dc_card = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        item = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc_card.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": "look", "target_player": "p2"}],
        )
        _bound_item, bound = _bind_original_occurrence_result(
            sink, item, {"op": DIMIR_CHARM_OP, "mode": "look", "target_player": "p2"}
        )
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["mode"], DIMIR_CHARM_MODE_LOOK)
        self.assertEqual(bound["target_player"], "p2")

        dif_card = _add_card(state, "dif1", OID_DROWN_IN_FILTH, "Drown in Filth", "stack", "p1")
        dif_item = _make_stack_item(
            "s-dif1",
            "Drown in Filth",
            "p1",
            dif_card.object_id,
            [{"op": DROWN_IN_FILTH_OP, "target_ref": "bear1"}],
        )
        _bound_item2, bound2 = _bind_original_occurrence_result(
            sink, dif_item, {"op": DROWN_IN_FILTH_OP, "target_ref": "bear1"}
        )
        self.assertEqual(bound2["controller"], "p1")
        self.assertEqual(bound2["target_ref"], "bear1")

    def test_dimir_charm_counter_sorcery_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        sorc = _add_card(state, "div1", OID_DIVINATION, "Divination", "stack", "p2")
        sorc_item = _make_stack_item("s-div1", "Divination", "p2", sorc.object_id, [])
        sorc_item.card_object_id = sorc.object_id
        state.stack.append(sorc_item)

        dc = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        dc_item = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_COUNTER, "target_ref": "s-div1"}],
        )
        handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)
        prep = handler.prepare(sink, dc_item, dc_item.context["effects"][0])
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, dc_item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["countered"])
        self.assertFalse(details["fizzled"])
        self.assertEqual(state.stack, [])
        self.assertIn("div1", state.players["p2"].zones["graveyard"])
        self.assertEqual(sorc.zone, "graveyard")

    def test_dimir_charm_counter_rejects_instant_and_respects_uncounterable_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        inst = _add_card(state, "opt1", OID_OPT, "Opt", "stack", "p2")
        inst_item = _make_stack_item("s-opt1", "Opt", "p2", inst.object_id, [])
        inst_item.card_object_id = inst.object_id
        state.stack.append(inst_item)

        dc = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        dc_item = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_COUNTER, "target_ref": "s-opt1"}],
        )
        handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)
        prep = handler.prepare(sink, dc_item, dc_item.context["effects"][0])
        comp = handler.complete(sink, dc_item, prep.continuation_effect, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["countered"])
        self.assertEqual(len(state.stack), 1)

        # Uncounterable sorcery stays on stack.
        sorc = _add_card(
            state,
            "div2",
            OID_DIVINATION,
            "Divination",
            "stack",
            "p2",
            annotations={"cant_be_countered": True},
        )
        sorc_item = _make_stack_item("s-div2", "Divination", "p2", sorc.object_id, [])
        sorc_item.card_object_id = sorc.object_id
        state.stack.append(sorc_item)
        dc_item2 = _make_stack_item(
            "s-dc2",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_COUNTER, "target_ref": "s-div2"}],
        )
        prep2 = handler.prepare(sink, dc_item2, dc_item2.context["effects"][0])
        comp2 = handler.complete(sink, dc_item2, prep2.continuation_effect, None)
        _actor2, details2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(details2["countered"])
        self.assertTrue(details2["uncounterable"])
        self.assertIn(sorc_item, state.stack)

    def test_dimir_charm_destroy_power_le_2_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        bear = _add_card(state, "bear1", OID_BEARS, "Grizzly Bears", "battlefield", "p2")
        giant = _add_card(state, "giant1", OID_GIANT, "Hill Giant", "battlefield", "p2")
        ind_bear = _add_card(
            state,
            "bear2",
            OID_BEARS,
            "Grizzly Bears",
            "battlefield",
            "p2",
            annotations={"indestructible": True},
        )
        dc = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)

        # Destroys 2/2.
        item1 = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_DESTROY, "target_ref": bear.object_id}],
        )
        prep1 = handler.prepare(sink, item1, item1.context["effects"][0])
        comp1 = handler.complete(sink, item1, prep1.continuation_effect, None)
        _a1, d1 = execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(d1["destroyed"])
        self.assertEqual(bear.zone, "graveyard")

        # Fizzles on 3/3.
        item2 = _make_stack_item(
            "s-dc2",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_DESTROY, "target_ref": giant.object_id}],
        )
        prep2 = handler.prepare(sink, item2, item2.context["effects"][0])
        comp2 = handler.complete(sink, item2, prep2.continuation_effect, None)
        _a2, d2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertTrue(d2["fizzled"])
        self.assertFalse(d2["destroyed"])
        self.assertEqual(giant.zone, "battlefield")

        # Respects indestructible on 2/2.
        item3 = _make_stack_item(
            "s-dc3",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_DESTROY, "target_ref": ind_bear.object_id}],
        )
        prep3 = handler.prepare(sink, item3, item3.context["effects"][0])
        comp3 = handler.complete(sink, item3, prep3.continuation_effect, None)
        _a3, d3 = execute_creation_intent(sink, comp3.intents[0])
        self.assertFalse(d3["destroyed"])
        self.assertTrue(d3["indestructible"])
        self.assertEqual(ind_bear.zone, "battlefield")

    def test_dimir_charm_look_three_put_one_back_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        # Library bottom -> top: lib0, lib1, lib2, lib3
        _add_card(state, "lib0", OID_SWAMP, "Swamp", "library", "p2")
        _add_card(state, "lib1", OID_FOREST, "Forest", "library", "p2")
        _add_card(state, "lib2", OID_ISLAND, "Island", "library", "p2")
        _add_card(state, "lib3", OID_OPT, "Opt", "library", "p2")
        dc = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)

        item = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_LOOK, "target_player": "p2"}],
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("lib3", "lib2", "lib1"))
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertNotIn("looked_refs", dict(prep.request.public_context))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, "lib0")

        comp = handler.complete(sink, item, prep.continuation_effect, "lib2")
        _a, d = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(d["put_back_ref"], "lib2")
        self.assertEqual(set(d["graveyard_refs"]), {"lib3", "lib1"})
        self.assertEqual(state.players["p2"].zones["library"], ["lib0", "lib2"])
        self.assertEqual(set(state.players["p2"].zones["graveyard"]), {"lib3", "lib1"})

    def test_dimir_charm_look_small_library_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(state, "only1", OID_ISLAND, "Island", "library", "p2")
        dc = _add_card(state, "dc1", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        handler = self.registry.handler_for_operation(DIMIR_CHARM_OP)

        item = _make_stack_item(
            "s-dc1",
            "Dimir Charm",
            "p1",
            dc.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_LOOK, "target_player": "p2"}],
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "single_card_put_back")
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _a, d = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(d["put_back_ref"], "only1")
        self.assertEqual(d["graveyard_refs"], [])
        self.assertEqual(state.players["p2"].zones["library"], ["only1"])

        # Empty library.
        state2 = _make_state()
        sink2 = _FakeSink(state2, self.db)
        dc2 = _add_card(state2, "dc2", OID_DIMIR_CHARM, "Dimir Charm", "stack", "p1")
        item2 = _make_stack_item(
            "s-dc2",
            "Dimir Charm",
            "p1",
            dc2.object_id,
            [{"op": DIMIR_CHARM_OP, "mode": DIMIR_CHARM_MODE_LOOK, "target_player": "p2"}],
        )
        prep2 = handler.prepare(sink2, item2, item2.context["effects"][0])
        self.assertIsNone(prep2.request)
        self.assertEqual(prep2.auto_continue.reason, "target_library_empty")
        comp2 = handler.complete(sink2, item2, prep2.continuation_effect, None)
        _a2, d2 = execute_creation_intent(sink2, comp2.intents[0])
        self.assertEqual(d2["looked_count"], 0)

    def test_drown_in_filth_mills_and_counts_lands_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        target = _add_card(state, "giant1", OID_GIANT, "Hill Giant", "battlefield", "p2")
        # 1 land already in graveyard.
        _add_card(state, "gy_land0", OID_SWAMP, "Swamp", "graveyard", "p1")
        # Library bottom -> top: keep0, m4(nonland), m3(land), m2(nonland), m1(land)
        _add_card(state, "keep0", OID_OPT, "Opt", "library", "p1")
        _add_card(state, "m4", OID_DIVINATION, "Divination", "library", "p1")
        _add_card(state, "m3", OID_FOREST, "Forest", "library", "p1")
        _add_card(state, "m2", OID_OPT, "Opt", "library", "p1")
        _add_card(state, "m1", OID_SWAMP, "Swamp", "library", "p1")

        dif = _add_card(state, "dif1", OID_DROWN_IN_FILTH, "Drown in Filth", "stack", "p1")
        item = _make_stack_item(
            "s-dif1",
            "Drown in Filth",
            "p1",
            dif.object_id,
            [{"op": DROWN_IN_FILTH_OP, "target_ref": target.object_id}],
        )
        handler = self.registry.handler_for_operation(DROWN_IN_FILTH_OP)
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNone(prep.request)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _a, d = execute_creation_intent(sink, comp.intents[0])

        self.assertFalse(d["fizzled"])
        self.assertEqual(d["milled_count"], 4)
        self.assertEqual(d["land_count"], 3)
        self.assertEqual(d["power_delta"], -3)
        self.assertEqual(d["toughness_delta"], -3)
        self.assertEqual(state.players["p1"].zones["library"], ["keep0"])
        self.assertEqual(target.annotations["power_mod"], -3)
        self.assertEqual(target.annotations["toughness_mod"], -3)
        self.assertEqual(target.annotations["temporary_modifiers"][0]["duration"], "until_end_of_turn")

    def test_drown_in_filth_fizzles_without_milling_and_handles_small_library_p2_sb_342(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(state, "lib1", OID_FOREST, "Forest", "library", "p1")
        dif = _add_card(state, "dif1", OID_DROWN_IN_FILTH, "Drown in Filth", "stack", "p1")
        handler = self.registry.handler_for_operation(DROWN_IN_FILTH_OP)

        # Missing target: fizzles and does not mill.
        item = _make_stack_item(
            "s-dif1",
            "Drown in Filth",
            "p1",
            dif.object_id,
            [{"op": DROWN_IN_FILTH_OP, "target_ref": "missing"}],
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        _a, d = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(d["fizzled"])
        self.assertEqual(d["milled_refs"], [])
        self.assertEqual(state.players["p1"].zones["library"], ["lib1"])

        # Legal target with only 1 card in library: mills 1 land, gives -1/-1.
        bear = _add_card(state, "bear1", OID_BEARS, "Grizzly Bears", "battlefield", "p2")
        item2 = _make_stack_item(
            "s-dif2",
            "Drown in Filth",
            "p1",
            dif.object_id,
            [{"op": DROWN_IN_FILTH_OP, "target_ref": bear.object_id}],
        )
        prep2 = handler.prepare(sink, item2, item2.context["effects"][0])
        comp2 = handler.complete(sink, item2, prep2.continuation_effect, None)
        _a2, d2 = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(d2["fizzled"])
        self.assertEqual(d2["milled_count"], 1)
        self.assertEqual(d2["land_count"], 1)
        self.assertEqual(bear.annotations["power_mod"], -1)
        self.assertEqual(bear.annotations["toughness_mod"], -1)
        self.assertEqual(state.players["p1"].zones["library"], [])


if __name__ == "__main__":
    unittest.main()
