"""Stage B unit tests for P2 Batch 6 ``p2-sb-274`` (``p2-b6-34``).

Covers:
1. Lay Down Arms (``aa91d092-7f4a-4e4d-85db-e200692f3d9d``)
2. Volcanic Spite (``10426070-2e6f-47a5-bc8d-16dcfb058b26``)
"""

from __future__ import annotations

import json
import pathlib
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_lay_volcanic_runtime import (
    LAY_DOWN_ARMS_CAPABILITY,
    LAY_DOWN_ARMS_EVENT,
    LAY_DOWN_ARMS_NAME,
    LAY_DOWN_ARMS_OP,
    LAY_DOWN_ARMS_ORACLE_ID,
    VOLCANIC_SPITE_CAPABILITY,
    VOLCANIC_SPITE_DAMAGE_EVENT,
    VOLCANIC_SPITE_NAME,
    VOLCANIC_SPITE_OP,
    VOLCANIC_SPITE_OPTION_DECLINE,
    VOLCANIC_SPITE_ORACLE_ID,
    VOLCANIC_SPITE_TUCK_EVENT,
    VOLCANIC_SPITE_TUCK_OP,
    LayDownArmsIntent,
    VolcanicSpiteDamageIntent,
    VolcanicSpiteTuckIntent,
    count_plains_controlled,
    legal_lay_down_arms_targets,
    legal_volcanic_spite_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_34.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_274.json"

PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
MOUNTAIN_OID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
SAVANNAH_LIONS_OID = "60ba93eb-39e6-4af2-9c66-cd38f72daff2"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
SERRA_ANGEL_OID = "4b7ac066-e5c7-43e6-9e7e-2739b24a905d"
JACE_BELEREN_OID = "cc2b6e58-2d6f-495e-95f3-9496105c4cba"
INVASION_AZGOL_OID = "1abcdddd-0022-4dfe-8c15-eb1fa86de614"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for zone_name in ("library", "hand", "battlefield", "graveyard", "exile", "command", "stack"):
            p.zones.setdefault(zone_name, [])
    return GameState(
        game_id="test-p2-sb-274",
        config=GameConfig(seed=seed),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
    type_line: str = "",
    mana_value: float | None = None,
    counters: dict[str, int] | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ann: dict[str, Any] = {}
    if type_line:
        ann["type_line"] = type_line
    if mana_value is not None:
        ann["mana_value"] = mana_value
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[owner if zone in ("hand", "library", "graveyard", "exile") else controller].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(ref: str, controller: str, op: str, label: str) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=f"stack_{ref}",
        label=label,
        controller=controller,
        source_object_id=None,
        op=op,
        effect_fields={"controller": controller, "source_ref": ref},
    )


class TestP2Sb274(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_274(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = self.card_db.lookup(handler["card_name"])
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)

        self.assertIn(LAY_DOWN_ARMS_OP, self.registry.operations)
        self.assertIn(VOLCANIC_SPITE_OP, self.registry.operations)
        self.assertIn(VOLCANIC_SPITE_TUCK_OP, self.registry.operations)

        lda_handler = self.registry.handler_for_operation(LAY_DOWN_ARMS_OP)
        vs_handler = self.registry.handler_for_operation(VOLCANIC_SPITE_OP)
        vst_handler = self.registry.handler_for_operation(VOLCANIC_SPITE_TUCK_OP)
        self.assertEqual(lda_handler.capability, LAY_DOWN_ARMS_CAPABILITY)
        self.assertEqual(vs_handler.capability, VOLCANIC_SPITE_CAPABILITY)
        self.assertEqual(vst_handler.capability, VOLCANIC_SPITE_CAPABILITY)
        self.assertEqual(lda_handler.schema_version, 1)
        self.assertEqual(vs_handler.schema_version, 1)
        self.assertEqual(vst_handler.schema_version, 1)

        if FRAGMENT_PATH.is_file():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-274")
            oids = {c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(oids, {LAY_DOWN_ARMS_ORACLE_ID, VOLCANIC_SPITE_ORACLE_ID})

    def test_stack_effect_binding_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        for op, name in (
            (LAY_DOWN_ARMS_OP, LAY_DOWN_ARMS_NAME),
            (VOLCANIC_SPITE_OP, VOLCANIC_SPITE_NAME),
            (VOLCANIC_SPITE_TUCK_OP, VOLCANIC_SPITE_NAME),
        ):
            item = _make_stack_item("src_ref_1", "p1", op, name)
            raw_effect = {"op": op, "controller": "p1"}
            bound_item, bound_effect = _bind_original_occurrence_result(sink, item, raw_effect)
            self.assertIs(bound_item, item)
            self.assertEqual(bound_effect["op"], op)
            self.assertEqual(bound_effect["controller"], "p1")
            self.assertEqual(bound_effect["source_ref"], "src_ref_1")

    def test_lay_down_arms_plains_filter_and_exile_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="plains_1",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Plains",
            mana_value=0.0,
        )
        _add_card(
            state,
            object_id="2",
            ref="mtn_1",
            oracle_id=MOUNTAIN_OID,
            printed_name="Mountain",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Mountain",
            mana_value=0.0,
        )
        lions = _add_card(
            state,
            object_id="3",
            ref="lions_1",
            oracle_id=SAVANNAH_LIONS_OID,
            printed_name="Savannah Lions",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Cat",
            mana_value=1.0,
        )
        _add_card(
            state,
            object_id="4",
            ref="bears_1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            mana_value=2.0,
        )

        self.assertEqual(count_plains_controlled(sink, "p1"), 1)
        self.assertEqual(legal_lay_down_arms_targets(sink, "p1"), ("lions_1",))

        handler = self.registry.handler_for_operation(LAY_DOWN_ARMS_OP)
        item = _make_stack_item("lda_1", "p1", LAY_DOWN_ARMS_OP, LAY_DOWN_ARMS_NAME)
        effect = {"op": LAY_DOWN_ARMS_OP, "controller": "p1", "source_ref": "lda_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("lions_1",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "bears_1")

        comp = handler.complete(sink, item, effect, prep.request, "lions_1")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], LayDownArmsIntent)

        p2_life_before = state.players["p2"].life
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["exiled"])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["life_gained"], 3)
        self.assertEqual(lions.zone, "exile")
        self.assertEqual(state.players["p2"].life, p2_life_before + 3)
        self.assertEqual(state.events[-1].code, LAY_DOWN_ARMS_EVENT)

    def test_lay_down_arms_fizzles_when_plains_lost_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        plains_a = _add_card(
            state,
            object_id="1",
            ref="plains_a",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Plains",
            mana_value=0.0,
        )
        _add_card(
            state,
            object_id="2",
            ref="plains_b",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Basic Land — Plains",
            mana_value=0.0,
        )
        bears = _add_card(
            state,
            object_id="3",
            ref="bears_1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            mana_value=2.0,
        )
        self.assertEqual(legal_lay_down_arms_targets(sink, "p1"), ("bears_1",))
        # Simulate losing one Plains before resolution.
        plains_a.zone = "graveyard"
        p2_life_before = state.players["p2"].life

        intent = LayDownArmsIntent(controller="p1", source_ref="lda_2", target_ref="bears_1")
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["exiled"])
        self.assertEqual(details["life_gained"], 0)
        self.assertEqual(bears.zone, "battlefield")
        self.assertEqual(state.players["p2"].life, p2_life_before)

    def test_lay_down_arms_no_legal_targets_auto_continues_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="angel_1",
            oracle_id=SERRA_ANGEL_OID,
            printed_name="Serra Angel",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Angel",
            mana_value=5.0,
        )
        handler = self.registry.handler_for_operation(LAY_DOWN_ARMS_OP)
        item = _make_stack_item("lda_3", "p1", LAY_DOWN_ARMS_OP, LAY_DOWN_ARMS_NAME)
        prep = handler.prepare(sink, item, {"op": LAY_DOWN_ARMS_OP, "controller": "p1", "source_ref": "lda_3"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

    def test_volcanic_spite_targets_and_damage_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="plains_1",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Basic Land — Plains",
        )
        bears = _add_card(
            state,
            object_id="2",
            ref="bears_1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
        )
        jace = _add_card(
            state,
            object_id="3",
            ref="jace_1",
            oracle_id=JACE_BELEREN_OID,
            printed_name="Jace Beleren",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Legendary Planeswalker — Jace",
            counters={"loyalty": 4},
        )
        battle = _add_card(
            state,
            object_id="4",
            ref="battle_1",
            oracle_id=INVASION_AZGOL_OID,
            printed_name="Invasion of Azgol // Ashen Reaper",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Battle — Siege",
            counters={"defense": 5},
        )

        self.assertEqual(legal_volcanic_spite_targets(sink), ("battle_1", "bears_1", "jace_1"))

        handler = self.registry.handler_for_operation(VOLCANIC_SPITE_OP)
        item = _make_stack_item("vs_1", "p1", VOLCANIC_SPITE_OP, VOLCANIC_SPITE_NAME)
        effect = {"op": VOLCANIC_SPITE_OP, "controller": "p1", "source_ref": "vs_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, effect, prep.request, "plains_1")

        # Damage creature
        comp = handler.complete(sink, item, effect, prep.request, "bears_1")
        self.assertIsInstance(comp.intents[0], VolcanicSpiteDamageIntent)
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], VOLCANIC_SPITE_TUCK_OP)
        _, d_creature = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(d_creature["damage_dealt"], 3)
        self.assertEqual(bears.marked_damage, 3)

        # Damage planeswalker
        _, d_pw = execute_creation_intent(
            sink, VolcanicSpiteDamageIntent(controller="p1", source_ref="vs_pw", target_ref="jace_1")
        )
        self.assertEqual(d_pw["loyalty_removed"], 3)
        self.assertEqual(jace.counters["loyalty"], 1)

        # Damage battle
        _, d_battle = execute_creation_intent(
            sink, VolcanicSpiteDamageIntent(controller="p1", source_ref="vs_bt", target_ref="battle_1")
        )
        self.assertEqual(d_battle["defense_removed"], 3)
        self.assertEqual(battle.counters["defense"], 2)
        self.assertEqual(state.events[-1].code, VOLCANIC_SPITE_DAMAGE_EVENT)

    def test_volcanic_spite_tuck_and_draw_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        hand_card = _add_card(
            state,
            object_id="1",
            ref="hand_1",
            oracle_id=SAVANNAH_LIONS_OID,
            printed_name="Savannah Lions",
            zone="hand",
            owner="p1",
            controller="p1",
        )
        lib_bottom = _add_card(
            state,
            object_id="2",
            ref="lib_b",
            oracle_id=PLAINS_OID,
            printed_name="Plains",
            zone="library",
            owner="p1",
            controller="p1",
        )
        lib_top = _add_card(
            state,
            object_id="3",
            ref="lib_t",
            oracle_id=MOUNTAIN_OID,
            printed_name="Mountain",
            zone="library",
            owner="p1",
            controller="p1",
        )
        self.assertEqual(state.players["p1"].zones["library"], ["2", "3"])

        tuck_handler = self.registry.handler_for_operation(VOLCANIC_SPITE_TUCK_OP)
        item = _make_stack_item("vs_2", "p1", VOLCANIC_SPITE_TUCK_OP, VOLCANIC_SPITE_NAME)
        effect = {"op": VOLCANIC_SPITE_TUCK_OP, "controller": "p1", "source_ref": "vs_2"}
        prep = tuck_handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (VOLCANIC_SPITE_OPTION_DECLINE, "hand_1"))

        with self.assertRaises(SemanticChoiceError):
            tuck_handler.complete(sink, item, effect, prep.request, "lib_t")

        comp = tuck_handler.complete(sink, item, effect, prep.request, "hand_1")
        self.assertIsInstance(comp.intents[0], VolcanicSpiteTuckIntent)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_object_id"], "3")
        self.assertEqual(hand_card.zone, "library")
        self.assertEqual(state.players["p1"].zones["library"][0], "1")
        self.assertEqual(lib_bottom.zone, "library")
        self.assertEqual(lib_top.zone, "hand")
        self.assertEqual(state.players["p1"].zones["hand"], ["3"])
        self.assertEqual(state.events[-1].code, VOLCANIC_SPITE_TUCK_EVENT)

    def test_volcanic_spite_decline_and_fizzle_skip_tuck_p2_sb_274(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        hand_card = _add_card(
            state,
            object_id="1",
            ref="hand_1",
            oracle_id=SAVANNAH_LIONS_OID,
            printed_name="Savannah Lions",
            zone="hand",
            owner="p1",
            controller="p1",
        )
        _add_card(
            state,
            object_id="2",
            ref="lib_t",
            oracle_id=MOUNTAIN_OID,
            printed_name="Mountain",
            zone="library",
            owner="p1",
            controller="p1",
        )
        tuck_handler = self.registry.handler_for_operation(VOLCANIC_SPITE_TUCK_OP)
        item = _make_stack_item("vs_3", "p1", VOLCANIC_SPITE_TUCK_OP, VOLCANIC_SPITE_NAME)
        effect = {"op": VOLCANIC_SPITE_TUCK_OP, "controller": "p1", "source_ref": "vs_3"}

        # Decline path
        prep = tuck_handler.prepare(sink, item, effect)
        comp = tuck_handler.complete(sink, item, effect, prep.request, VOLCANIC_SPITE_OPTION_DECLINE)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertTrue(details["declined"])
        self.assertFalse(details["drew_card"])
        self.assertEqual(hand_card.zone, "hand")
        self.assertEqual(state.players["p1"].zones["library"], ["2"])

        # Fizzle path: damage fizzles, so tuck prepare auto-continues
        _, dmg_details = execute_creation_intent(
            sink, VolcanicSpiteDamageIntent(controller="p1", source_ref="vs_fz", target_ref="missing_ref")
        )
        self.assertTrue(dmg_details["fizzled"])
        fz_prep = tuck_handler.prepare(
            sink, item, {"op": VOLCANIC_SPITE_TUCK_OP, "controller": "p1", "source_ref": "vs_fz"}
        )
        self.assertIsNone(fz_prep.request)
        self.assertIsNotNone(fz_prep.auto_continue)
        self.assertEqual(fz_prep.auto_continue.reason, "spell_fizzled")


if __name__ == "__main__":
    unittest.main()
