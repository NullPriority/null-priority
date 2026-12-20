"""Focused unit tests for P2 Stage B batch ``p2-sb-341`` (``p2-b7-41``).

Covers:
1. Brightflame (Sorcery, {X}{R}{R}{W}{W})
   - Radiance deals X damage to target creature and each other creature
     sharing a color with it (across all controllers), and controller gains
     life equal to total damage dealt.
   - Colorless target shares no color with other colorless creatures.
   - X = 0 deals no damage and gains no life.
   - Illegal/missing target fizzles cleanly.
2. Cerebral Vortex (Instant, {1}{U}{R})
   - Target player draws two cards, then takes damage equal to the total
     number of cards they've drawn this turn (including prior draws).
   - Empty library draws 0 new cards but still deals damage equal to prior
     draws this turn.
   - Illegal/missing target player fizzles cleanly.
3. Wire spec, choice registry, creation execution, and stack effect binding.
"""

from __future__ import annotations

import json
import pathlib
import unittest
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_brightflame_cerebral_runtime import (
    BRIGHTFLAME_CAPABILITY,
    BRIGHTFLAME_EVENT,
    BRIGHTFLAME_OP,
    BRIGHTFLAME_STATS_KEY,
    CEREBRAL_VORTEX_CAPABILITY,
    CEREBRAL_VORTEX_EVENT,
    CEREBRAL_VORTEX_OP,
    CEREBRAL_VORTEX_STATS_KEY,
    BrightflameIntent,
    CerebralVortexIntent,
    bind_p2_b7_41_effect,
)
from tests.common import resolve_pinned_card_db

BRIGHTFLAME_OID = "6473eac1-6786-47dd-8124-9f1c4b790ddf"
CEREBRAL_VORTEX_OID = "c68b4003-e539-4b88-acc9-e95c100173c0"
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones["stack"] = []
    p2.zones["stack"] = []
    return GameState(
        game_id="test-p2-sb-341",
        config=GameConfig(),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "D1", "p2": "D2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Human",
    colors: tuple[str, ...] = (),
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"ref_{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line, "colors": list(colors)},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    if zone == "battlefield":
        state.players[ctrl].zones.setdefault("battlefield", []).append(object_id)
    else:
        state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB341(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_341(self) -> None:
        spec_path = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_41.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)

        bf_db = self.card_db.by_oracle_id(BRIGHTFLAME_OID)
        cv_db = self.card_db.by_oracle_id(CEREBRAL_VORTEX_OID)
        self.assertIsNotNone(bf_db)
        self.assertIsNotNone(cv_db)

        self.assertEqual(
            handlers[0]["nodes"][0]["match"]["exact_material"],
            bf_db.oracle_text,
        )
        self.assertEqual(
            handlers[1]["nodes"][0]["match"]["exact_material"],
            cv_db.oracle_text,
        )

        registry = default_semantic_choice_registry()
        bf_handler = registry.handler_for_operation(BRIGHTFLAME_OP)
        cv_handler = registry.handler_for_operation(CEREBRAL_VORTEX_OP)
        self.assertEqual(bf_handler.capability, BRIGHTFLAME_CAPABILITY)
        self.assertEqual(cv_handler.capability, CEREBRAL_VORTEX_CAPABILITY)
        self.assertEqual(bf_handler.schema_version, 1)
        self.assertEqual(cv_handler.schema_version, 1)

    def test_brightflame_radiance_shared_colors_and_lifegain_p2_sb_341(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        target_rw = _add_card(
            state,
            object_id="1",
            oracle_id=BRIGHTFLAME_OID,
            name="Target RW",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Soldier",
            colors=("R", "W"),
        )
        other_r = _add_card(
            state,
            object_id="2",
            oracle_id=BRIGHTFLAME_OID,
            name="Other R",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Goblin",
            colors=("R",),
        )
        other_w = _add_card(
            state,
            object_id="3",
            oracle_id=BRIGHTFLAME_OID,
            name="Other W",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Knight",
            colors=("W",),
        )
        unrelated_u = _add_card(
            state,
            object_id="4",
            oracle_id=BRIGHTFLAME_OID,
            name="Unrelated U",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Merfolk",
            colors=("U",),
        )
        colorless = _add_card(
            state,
            object_id="5",
            oracle_id=BRIGHTFLAME_OID,
            name="Colorless Golem",
            zone="battlefield",
            owner="p2",
            type_line="Artifact Creature — Golem",
            colors=(),
        )
        graveyard_r = _add_card(
            state,
            object_id="6",
            oracle_id=BRIGHTFLAME_OID,
            name="Graveyard R",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Goblin",
            colors=("R",),
        )

        item = StackItem(
            ref="stk_bf_1",
            stack_id="1",
            label="Brightflame",
            kind="spell",
            controller="p1",
            source_object_id="src_bf",
            context={"effects": [{"op": BRIGHTFLAME_OP}], "target_ref": target_rw.ref, "x_value": 3},
        )
        bound = bind_p2_b7_41_effect(sink, item, {"op": BRIGHTFLAME_OP})
        self.assertIsNotNone(bound)
        assert bound is not None

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BRIGHTFLAME_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], BrightflameIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(target_rw.marked_damage, 3)
        self.assertEqual(other_r.marked_damage, 3)
        self.assertEqual(other_w.marked_damage, 3)
        self.assertEqual(unrelated_u.marked_damage, 0)
        self.assertEqual(colorless.marked_damage, 0)
        self.assertEqual(graveyard_r.marked_damage, 0)
        self.assertEqual(details["total_damage_dealt"], 9)
        self.assertEqual(details["life_gained"], 9)
        self.assertEqual(state.players["p1"].life, 49)
        self.assertEqual(len(state.players["p1"].stats[BRIGHTFLAME_STATS_KEY]), 1)
        self.assertTrue(any(code == BRIGHTFLAME_EVENT for _, code, _, _ in sink.logged))

    def test_brightflame_colorless_target_and_fizzle_p2_sb_341(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)

        c1 = _add_card(
            state,
            object_id="10",
            oracle_id=BRIGHTFLAME_OID,
            name="Golem 1",
            zone="battlefield",
            owner="p2",
            type_line="Artifact Creature — Golem",
            colors=(),
        )
        c2 = _add_card(
            state,
            object_id="11",
            oracle_id=BRIGHTFLAME_OID,
            name="Golem 2",
            zone="battlefield",
            owner="p2",
            type_line="Artifact Creature — Golem",
            colors=(),
        )

        # Colorless shares no colors with other colorless creatures.
        _, d1 = execute_creation_intent(
            sink,
            BrightflameIntent(
                controller="p1",
                source_ref="stk_bf_c",
                source_object_id="src_bf_c",
                target_ref=c1.ref,
                x_value=2,
            ),
        )
        self.assertFalse(d1["fizzled"])
        self.assertEqual(c1.marked_damage, 2)
        self.assertEqual(c2.marked_damage, 0)
        self.assertEqual(d1["total_damage_dealt"], 2)
        self.assertEqual(state.players["p1"].life, 42)

        # X = 0 deals no damage and gains no life.
        _, d2 = execute_creation_intent(
            sink,
            BrightflameIntent(
                controller="p1",
                source_ref="stk_bf_0",
                source_object_id="src_bf_0",
                target_ref=c1.ref,
                x_value=0,
            ),
        )
        self.assertFalse(d2["fizzled"])
        self.assertEqual(d2["total_damage_dealt"], 0)
        self.assertEqual(state.players["p1"].life, 42)

        # Illegal target fizzles.
        _, d3 = execute_creation_intent(
            sink,
            BrightflameIntent(
                controller="p1",
                source_ref="stk_bf_f",
                source_object_id="src_bf_f",
                target_ref="missing_ref",
                x_value=4,
            ),
        )
        self.assertTrue(d3["fizzled"])
        self.assertEqual(d3["total_damage_dealt"], 0)
        self.assertEqual(state.players["p1"].life, 42)

    def test_cerebral_vortex_draw_two_and_damage_p2_sb_341(self) -> None:
        state = _make_state(turn_sequence=3)
        sink = _FakeSink(state, self.card_db)

        # Target p2 already drew 1 card this turn.
        state.players["p2"].stats["cards_drawn_by_turn"] = {"3": 1}
        card_a = _add_card(
            state,
            object_id="20",
            oracle_id=CEREBRAL_VORTEX_OID,
            name="Lib A",
            zone="library",
            owner="p2",
            type_line="Instant",
        )
        card_b = _add_card(
            state,
            object_id="21",
            oracle_id=CEREBRAL_VORTEX_OID,
            name="Lib B",
            zone="library",
            owner="p2",
            type_line="Instant",
        )
        card_c = _add_card(
            state,
            object_id="22",
            oracle_id=CEREBRAL_VORTEX_OID,
            name="Lib C",
            zone="library",
            owner="p2",
            type_line="Instant",
        )

        item = StackItem(
            ref="stk_cv_1",
            stack_id="2",
            label="Cerebral Vortex",
            kind="spell",
            controller="p1",
            source_object_id="src_cv",
            context={"effects": [{"op": CEREBRAL_VORTEX_OP}], "target_player": "p2"},
        )
        bound = bind_p2_b7_41_effect(sink, item, {"op": CEREBRAL_VORTEX_OP})
        self.assertIsNotNone(bound)
        assert bound is not None

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(CEREBRAL_VORTEX_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, prep.continuation_effect, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], CerebralVortexIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["cards_drawn_now"], 2)
        self.assertEqual(details["cards_drawn_this_turn"], 3)
        self.assertEqual(details["damage_dealt"], 3)
        # Top of library is index -1 (card_c, then card_b).
        self.assertEqual(state.players["p2"].zones["hand"], [card_c.object_id, card_b.object_id])
        self.assertEqual(state.players["p2"].zones["library"], [card_a.object_id])
        self.assertEqual(card_c.zone, "hand")
        self.assertEqual(card_b.zone, "hand")
        self.assertEqual(state.players["p2"].stats["cards_drawn_by_turn"]["3"], 3)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(len(state.players["p1"].stats[CEREBRAL_VORTEX_STATS_KEY]), 1)
        self.assertTrue(any(code == CEREBRAL_VORTEX_EVENT for _, code, _, _ in sink.logged))

    def test_cerebral_vortex_empty_library_and_fizzle_p2_sb_341(self) -> None:
        state = _make_state(turn_sequence=2)
        sink = _FakeSink(state, self.card_db)

        state.players["p2"].stats["cards_drawn_by_turn"] = {"2": 2}
        _, d1 = execute_creation_intent(
            sink,
            CerebralVortexIntent(
                controller="p1",
                source_ref="stk_cv_empty",
                source_object_id="src_cv_empty",
                target_player="p2",
            ),
        )
        self.assertFalse(d1["fizzled"])
        self.assertEqual(d1["cards_drawn_now"], 0)
        self.assertEqual(d1["cards_drawn_this_turn"], 2)
        self.assertEqual(d1["damage_dealt"], 2)
        self.assertEqual(state.players["p2"].life, 38)

        # Illegal/unknown target player fizzles.
        _, d2 = execute_creation_intent(
            sink,
            CerebralVortexIntent(
                controller="p1",
                source_ref="stk_cv_fizzle",
                source_object_id="src_cv_fizzle",
                target_player="p9",
            ),
        )
        self.assertTrue(d2["fizzled"])
        self.assertEqual(d2["damage_dealt"], 0)


if __name__ == "__main__":
    unittest.main()
