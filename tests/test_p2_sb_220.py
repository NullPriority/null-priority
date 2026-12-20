"""Unit tests for P2 Stage B batch p2-sb-220 (bundle p2-b5-40).

Covers:
1. Manhole Missile (c596b847-4e05-4279-8675-b4e39cb3dc91)
2. Mikey & Mona, Mutant Sitters (15e14a91-a596-465f-becc-cef2e7fbbd30)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.modal_spells_01_choices import (
    ManholeMissileChoiceHandler,
    ManholeMissileTuckChoiceHandler,
    MikeyMonaCountersChoiceHandler,
    MikeyMonaCountersPickChoiceHandler,
    MikeyMonaEtbChoiceHandler,
    MikeyMonaRegrowChoiceHandler,
    MikeyMonaRegrowPickChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.modal_spells_manhole_mikey_runtime import (
    MANHOLE_MISSILE_OP,
    MANHOLE_MISSILE_ORACLE_ID,
    MANHOLE_MISSILE_TUCK_OP,
    MIKEY_MONA_COUNTERS_OP,
    MIKEY_MONA_COUNTERS_PICK_OP,
    MIKEY_MONA_ETB_OP,
    MIKEY_MONA_ORACLE_ID,
    MIKEY_MONA_REGROW_OP,
    MIKEY_MONA_REGROW_PICK_OP,
    P2_B5_40_INTENT_TYPES,
    P2_B5_40_OPS,
    ManholeMissileDamageIntent,
    MikeyMonaCountersIntent,
    MikeyMonaRegrowIntent,
    bind_p2_b5_40_effect,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_40.json"

FOREST_ORACLE_ID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
BEAR_ORACLE_ID = "509986d6-091f-444f-880a-4784d722d97d"
BOLT_ORACLE_ID = "4457ed35-7c10-48c8-9776-456485fdf070"


class _FakeCardDb:
    def __init__(self, records: dict[str, dict[str, Any]]) -> None:
        self._records = records

    def lookup(self, name: str) -> Any:
        data = self._records.get(name)
        if data is None:
            return None
        return SimpleNamespace(**data)


class _TestSink:
    def __init__(self, state: GameState, card_db: _FakeCardDb) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        eid = self._next_event_id
        self._next_event_id += 1
        self.state.events.append(
            Event(
                event_id=eid,
                revision=eid,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    *,
    zone: str,
    owner: str,
    controller: str,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller,
    )


def _make_state(seats: tuple[str, ...] = ("p1", "p2")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test_p2_sb_220",
        config=GameConfig(seed=220),
        players=players,
        cards={},
        deck_names={seat: f"deck_{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        active_player=seats[0],
        current_turn=None,
        last_normal_turn_player=None,
    )
    return state


def _make_card_db() -> _FakeCardDb:
    return _FakeCardDb(
        {
            "Manhole Missile": {
                "name": "Manhole Missile",
                "type_line": "Instant",
                "power": None,
                "toughness": None,
                "keywords": (),
                "colors": ("R",),
            },
            "Mikey & Mona, Mutant Sitters": {
                "name": "Mikey & Mona, Mutant Sitters",
                "type_line": "Legendary Creature — Mutant Ninja Turtle Lizard",
                "power": "2",
                "toughness": "2",
                "keywords": (),
                "colors": ("G",),
            },
            "Grizzly Bears": {
                "name": "Grizzly Bears",
                "type_line": "Creature — Bear",
                "power": "2",
                "toughness": "2",
                "keywords": (),
                "colors": ("G",),
            },
            "Forest": {
                "name": "Forest",
                "type_line": "Basic Land — Forest",
                "power": None,
                "toughness": None,
                "keywords": (),
                "colors": (),
            },
            "Lightning Bolt": {
                "name": "Lightning Bolt",
                "type_line": "Instant",
                "power": None,
                "toughness": None,
                "keywords": (),
                "colors": ("R",),
            },
        }
    )


class TestP2Sb220(unittest.TestCase):
    def test_wire_spec_handlers_and_registry_p2_sb_220(self) -> None:
        raw = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers(WIRE_SPEC_PATH.parent)
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn("Manhole Missile", face_names)
        self.assertIn("Mikey & Mona, Mutant Sitters", face_names)

        registry = default_semantic_choice_registry()
        for op in P2_B5_40_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_40_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_manhole_missile_damage_tuck_and_draw_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())

        missile = _make_card(
            "1", "ref_missile", MANHOLE_MISSILE_ORACLE_ID, "Manhole Missile",
            zone="stack", owner="p1", controller="p1",
        )
        bear = _make_card(
            "2", "ref_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="battlefield", owner="p2", controller="p2",
        )
        hand_card = _make_card(
            "3", "ref_hand_forest", FOREST_ORACLE_ID, "Forest",
            zone="hand", owner="p1", controller="p1",
        )
        lib_top = _make_card(
            "4", "ref_lib_top", BOLT_ORACLE_ID, "Lightning Bolt",
            zone="library", owner="p1", controller="p1",
        )
        lib_bottom = _make_card(
            "5", "ref_lib_bot", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="library", owner="p1", controller="p1",
        )
        for c in (missile, bear, hand_card, lib_top, lib_bottom):
            state.cards[c.object_id] = c
        state.players["p2"].zones["battlefield"] = ["2"]
        state.players["p1"].zones["hand"] = ["3"]
        state.players["p1"].zones["library"] = ["4", "5"]

        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Manhole Missile",
            kind="spell",
            controller="p1",
            source_object_id="1",
            context={"effects": [{"op": MANHOLE_MISSILE_OP, "p2_b5_40_version": 1, "damage": 3}]},
        )
        bound = bind_p2_b5_40_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None

        h1 = ManholeMissileChoiceHandler()
        prep1 = h1.prepare(bound, sink)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, ("ref_bear",))

        comp1 = h1.complete(bound, {"target_ref": "ref_bear"}, sink)
        self.assertEqual(len(comp1.intents), 1)
        execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(bear.marked_damage, 3)

        self.assertEqual(len(comp1.prepend_effects), 1)
        tuck_eff = dict(comp1.prepend_effects[0])
        self.assertEqual(tuck_eff["op"], MANHOLE_MISSILE_TUCK_OP)

        h2 = ManholeMissileTuckChoiceHandler()
        prep2 = h2.prepare(tuck_eff, sink)
        self.assertIsNotNone(prep2.request)
        comp2 = h2.complete(tuck_eff, {"card_ref": "ref_hand_forest"}, sink)
        execute_creation_intent(sink, comp2.intents[0])

        self.assertEqual(state.players["p1"].zones["library"], ["5", "3"])
        self.assertEqual(state.players["p1"].zones["hand"], ["4"])
        self.assertEqual(hand_card.zone, "library")
        self.assertEqual(lib_top.zone, "hand")

    def test_manhole_missile_decline_tuck_no_draw_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())

        hand_card = _make_card(
            "3", "ref_hand_forest", FOREST_ORACLE_ID, "Forest",
            zone="hand", owner="p1", controller="p1",
        )
        lib_top = _make_card(
            "4", "ref_lib_top", BOLT_ORACLE_ID, "Lightning Bolt",
            zone="library", owner="p1", controller="p1",
        )
        state.cards["3"] = hand_card
        state.cards["4"] = lib_top
        state.players["p1"].zones["hand"] = ["3"]
        state.players["p1"].zones["library"] = ["4"]

        h2 = ManholeMissileTuckChoiceHandler()
        eff = {
            "op": MANHOLE_MISSILE_TUCK_OP,
            "p2_b5_40_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_missile",
            "target_ref": "ref_bear",
        }
        comp = h2.complete(eff, {"decline": True}, sink)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(state.players["p1"].zones["hand"], ["3"])
        self.assertEqual(state.players["p1"].zones["library"], ["4"])

    def test_manhole_missile_fizzles_no_damage_no_tuck_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())

        # Target moved to graveyard before resolution
        bear = _make_card(
            "2", "ref_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="graveyard", owner="p2", controller="p2",
        )
        state.cards["2"] = bear
        state.players["p2"].zones["graveyard"] = ["2"]

        intent = ManholeMissileDamageIntent(
            source_ref="ref_missile",
            controller="p1",
            target_ref="ref_bear",
            damage=3,
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["damage"], 0)
        self.assertEqual(bear.marked_damage, 0)

        h2 = ManholeMissileTuckChoiceHandler()
        prep = h2.prepare(
            {
                "op": MANHOLE_MISSILE_TUCK_OP,
                "p2_b5_40_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_missile",
                "target_ref": "ref_bear",
                "damage_fizzled": True,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        # No creatures on battlefield -> auto-continue fizzle
        h1 = ManholeMissileChoiceHandler()
        prep_empty = h1.prepare(
            {"op": MANHOLE_MISSILE_OP, "p2_b5_40_version": 1, "_actor": "p1", "_source_ref": "ref_missile"},
            sink,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(len(prep_empty.preparation_intents), 1)
        self.assertEqual(prep_empty.preparation_intents[0].target_ref, "")

    def test_manhole_missile_illegal_target_rejected_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())
        bear = _make_card(
            "2", "ref_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="battlefield", owner="p2", controller="p2",
        )
        state.cards["2"] = bear
        state.players["p2"].zones["battlefield"] = ["2"]

        h1 = ManholeMissileChoiceHandler()
        eff = {"op": MANHOLE_MISSILE_OP, "p2_b5_40_version": 1, "_actor": "p1", "_source_ref": "ref_missile"}
        with self.assertRaises(SemanticChoiceError):
            h1.complete(eff, {"target_ref": "ref_nonexistent"}, sink)

    def test_mikey_mona_etb_single_mode_counters_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())
        p1_bear = _make_card(
            "1", "ref_p1_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="battlefield", owner="p1", controller="p1",
        )
        p2_bear = _make_card(
            "2", "ref_p2_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="battlefield", owner="p2", controller="p2",
        )
        state.cards["1"] = p1_bear
        state.cards["2"] = p2_bear
        state.players["p1"].zones["battlefield"] = ["1"]
        state.players["p2"].zones["battlefield"] = ["2"]

        etb_h = MikeyMonaEtbChoiceHandler()
        etb_eff = {
            "op": MIKEY_MONA_ETB_OP,
            "p2_b5_40_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_mm",
        }
        etb_comp = etb_h.complete(etb_eff, {"mode": "counters"}, sink)
        counters_eff = dict(etb_comp.prepend_effects[0])
        self.assertEqual(counters_eff["op"], MIKEY_MONA_COUNTERS_OP)

        c_h = MikeyMonaCountersChoiceHandler()
        c_comp = c_h.complete(counters_eff, {"target_player": "p2"}, sink)
        pick_eff = dict(c_comp.prepend_effects[0])
        self.assertEqual(pick_eff["op"], MIKEY_MONA_COUNTERS_PICK_OP)
        self.assertEqual(pick_eff["target_player"], "p2")

        pick_h = MikeyMonaCountersPickChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            pick_h.complete(pick_eff, {"creature_ref": "ref_p1_bear"}, sink)

        pick_comp = pick_h.complete(pick_eff, {"creature_ref": "ref_p2_bear"}, sink)
        self.assertIsInstance(pick_comp.intents[0], MikeyMonaCountersIntent)
        execute_creation_intent(sink, pick_comp.intents[0])
        self.assertEqual(p2_bear.counters.get("+1/+1"), 2)

    def test_mikey_mona_etb_single_mode_regrow_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())
        gy_bolt = _make_card(
            "10", "ref_gy_bolt", BOLT_ORACLE_ID, "Lightning Bolt",
            zone="graveyard", owner="p1", controller="p1",
        )
        gy_bear = _make_card(
            "11", "ref_gy_bear", BEAR_ORACLE_ID, "Grizzly Bears",
            zone="graveyard", owner="p1", controller="p1",
        )
        gy_forest = _make_card(
            "12", "ref_gy_forest", FOREST_ORACLE_ID, "Forest",
            zone="graveyard", owner="p1", controller="p1",
        )
        for c in (gy_bolt, gy_bear, gy_forest):
            state.cards[c.object_id] = c
        state.players["p1"].zones["graveyard"] = ["10", "11", "12"]

        r_h = MikeyMonaRegrowChoiceHandler()
        r_comp = r_h.complete(
            {
                "op": MIKEY_MONA_REGROW_OP,
                "p2_b5_40_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_mm",
            },
            {"target_player": "p1"},
            sink,
        )
        pick_eff = dict(r_comp.prepend_effects[0])
        pick_h = MikeyMonaRegrowPickChoiceHandler()
        prep = pick_h.prepare(pick_eff, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_gy_bear", "ref_gy_forest"))

        with self.assertRaises(SemanticChoiceError):
            pick_h.complete(pick_eff, {"card_ref": "ref_gy_bolt"}, sink)

        comp = pick_h.complete(pick_eff, {"card_ref": "ref_gy_bear"}, sink)
        self.assertIsInstance(comp.intents[0], MikeyMonaRegrowIntent)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(gy_bear.zone, "hand")
        self.assertIn("11", state.players["p1"].zones["hand"])
        self.assertNotIn("11", state.players["p1"].zones["graveyard"])

    def test_mikey_mona_etb_both_modes_require_different_players_p2_sb_220(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _TestSink(state, _make_card_db())
        p2_land = _make_card(
            "20", "ref_p2_forest", FOREST_ORACLE_ID, "Forest",
            zone="graveyard", owner="p2", controller="p2",
        )
        state.cards["20"] = p2_land
        state.players["p2"].zones["graveyard"] = ["20"]

        etb_h = MikeyMonaEtbChoiceHandler()
        etb_eff = {
            "op": MIKEY_MONA_ETB_OP,
            "p2_b5_40_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_mm",
        }
        etb_prep = etb_h.prepare(etb_eff, sink)
        self.assertIn("both", etb_prep.request.choice.legal_values)

        etb_comp = etb_h.complete(etb_eff, {"mode": "both"}, sink)
        counters_eff = dict(etb_comp.prepend_effects[0])
        self.assertTrue(counters_eff["chain_regrow"])

        c_h = MikeyMonaCountersChoiceHandler()
        c_comp = c_h.complete(counters_eff, {"target_player": "p1"}, sink)
        self.assertEqual(len(c_comp.prepend_effects), 2)
        regrow_eff = dict(c_comp.prepend_effects[1])
        self.assertEqual(regrow_eff["op"], MIKEY_MONA_REGROW_OP)
        self.assertEqual(regrow_eff["excluded_players"], ("p1",))

        r_h = MikeyMonaRegrowChoiceHandler()
        r_prep = r_h.prepare(regrow_eff, sink)
        self.assertEqual(r_prep.request.choice.legal_values, ("p2",))
        with self.assertRaises(SemanticChoiceError):
            r_h.complete(regrow_eff, {"target_player": "p1"}, sink)

        r_comp = r_h.complete(regrow_eff, {"target_player": "p2"}, sink)
        pick_eff = dict(r_comp.prepend_effects[0])
        pick_h = MikeyMonaRegrowPickChoiceHandler()
        pick_comp = pick_h.complete(pick_eff, {"card_ref": "ref_p2_forest"}, sink)
        execute_creation_intent(sink, pick_comp.intents[0])
        self.assertEqual(p2_land.zone, "hand")

    def test_mikey_mona_solo_player_disallows_both_mode_p2_sb_220(self) -> None:
        state = _make_state(("p1",))
        sink = _TestSink(state, _make_card_db())
        etb_h = MikeyMonaEtbChoiceHandler()
        etb_eff = {
            "op": MIKEY_MONA_ETB_OP,
            "p2_b5_40_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_mm",
        }
        prep = etb_h.prepare(etb_eff, sink)
        self.assertNotIn("both", prep.request.choice.legal_values)
        with self.assertRaises(SemanticChoiceError):
            etb_h.complete(etb_eff, {"mode": "both"}, sink)


if __name__ == "__main__":
    unittest.main()
