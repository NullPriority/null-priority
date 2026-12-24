"""Unit tests for P2 Stage B batch ``p2-sb-292`` (``p2-b6-52``).

Cards covered:
1. Moonlight Hunt (``f38a6cb4-79dd-4c12-9896-8c6655e275f8``)
2. Pirated Copy (``09ea5508-78fd-4bbc-8395-38ec13202d9a``)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_moonlight_pirated_runtime import (
    MOONLIGHT_HUNT_CAPABILITY,
    MOONLIGHT_HUNT_EVENT,
    MOONLIGHT_HUNT_NAME,
    MOONLIGHT_HUNT_OP,
    MOONLIGHT_HUNT_STATS_KEY,
    PIRATED_COPY_ANNOTATION_KEY,
    PIRATED_COPY_CAPABILITY,
    PIRATED_COPY_CLONE_OP,
    PIRATED_COPY_DECLINE,
    PIRATED_COPY_DRAW_OP,
    PIRATED_COPY_NAME,
    PIRATED_COPY_STATS_KEY,
    PIRATED_COPY_TRIGGER_TEXT,
    MoonlightHuntIntent,
    PiratedCopyCloneIntent,
    PiratedCopyDrawIntent,
    pirated_copy_matches_damage_dealer,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

MOONLIGHT_HUNT_OID = "f38a6cb4-79dd-4c12-9896-8c6655e275f8"
PIRATED_COPY_OID = "09ea5508-78fd-4bbc-8395-38ec13202d9a"
WIRE_SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_52.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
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


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("exile", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test-p2-sb-292",
        config=GameConfig(seed=292),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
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
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb292(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_292(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(MOONLIGHT_HUNT_NAME, by_name)
        self.assertIn(PIRATED_COPY_NAME, by_name)

        mh_rec = self.db.by_oracle_id(MOONLIGHT_HUNT_OID)
        pc_rec = self.db.by_oracle_id(PIRATED_COPY_OID)
        self.assertIsNotNone(mh_rec)
        self.assertIsNotNone(pc_rec)
        self.assertEqual(
            by_name[MOONLIGHT_HUNT_NAME]["nodes"][0]["match"]["exact_material"],
            mh_rec.oracle_text,
        )
        self.assertEqual(
            by_name[PIRATED_COPY_NAME]["nodes"][0]["match"]["exact_material"],
            pc_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        self.assertIn(MOONLIGHT_HUNT_OP, registry.operations)
        self.assertIn(PIRATED_COPY_CLONE_OP, registry.operations)
        self.assertIn(PIRATED_COPY_DRAW_OP, registry.operations)

        mh_handler = registry.handler_for_operation(MOONLIGHT_HUNT_OP)
        pc_clone_handler = registry.handler_for_operation(PIRATED_COPY_CLONE_OP)
        pc_draw_handler = registry.handler_for_operation(PIRATED_COPY_DRAW_OP)
        self.assertEqual(mh_handler.capability, MOONLIGHT_HUNT_CAPABILITY)
        self.assertEqual(pc_clone_handler.capability, PIRATED_COPY_CAPABILITY)
        self.assertEqual(pc_draw_handler.capability, PIRATED_COPY_CAPABILITY)

    def test_moonlight_hunt_wolves_werewolves_deal_damage_p2_sb_292(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)

        _add_card(
            state,
            object_id="w1",
            ref="obj:w1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Timber Wolf",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Wolf", "power": "2", "toughness": "2"},
        )
        _add_card(
            state,
            object_id="w2",
            ref="obj:w2",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Night Howler",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Werewolf", "power": "4", "toughness": "4"},
        )
        _add_card(
            state,
            object_id="b1",
            ref="obj:b1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Runeclaw Bear",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        target = _add_card(
            state,
            object_id="t1",
            ref="obj:t1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Opponent Giant",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Giant", "power": "5", "toughness": "7"},
        )

        item = StackItem(
            ref="stk:mh",
            stack_id="1",
            label=MOONLIGHT_HUNT_NAME,
            kind="spell",
            controller="p1",
            source_object_id="src_mh",
            context={"effects": [{"op": MOONLIGHT_HUNT_OP}]},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": MOONLIGHT_HUNT_OP})
        self.assertEqual(bound["controller"], "p1")

        handler = default_semantic_choice_registry().handler_for_operation(MOONLIGHT_HUNT_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:t1",))

        comp = handler.complete(sink, item, bound, prep.request, "obj:t1")
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], MoonlightHuntIntent)

        actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(res["event"], MOONLIGHT_HUNT_EVENT)
        self.assertEqual(res["total_damage"], 6)
        self.assertEqual(target.marked_damage, 6)
        self.assertEqual(len(res["sources"]), 2)
        self.assertIn(MOONLIGHT_HUNT_STATS_KEY, state.players["p1"].stats)

    def test_moonlight_hunt_no_legal_targets_autocontinues_p2_sb_292(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="own1",
            ref="obj:own1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Own Wolf",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Wolf", "power": "2", "toughness": "2"},
        )
        item = StackItem(
            ref="stk:mh2",
            stack_id="2",
            label=MOONLIGHT_HUNT_NAME,
            kind="spell",
            controller="p1",
            source_object_id="src_mh2",
            context={"effects": [{"op": MOONLIGHT_HUNT_OP}]},
        )
        handler = default_semantic_choice_registry().handler_for_operation(MOONLIGHT_HUNT_OP)
        prep = handler.prepare(sink, item, {"op": MOONLIGHT_HUNT_OP, "controller": "p1", "source_ref": "obj:mh2"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_pirated_copy_clones_as_pirate_and_draws_on_same_name_p2_sb_292(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)

        pc = _add_card(
            state,
            object_id="pc1",
            ref="obj:pc1",
            oracle_id=PIRATED_COPY_OID,
            printed_name=PIRATED_COPY_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Shapeshifter Pirate", "power": "0", "toughness": "0"},
        )
        original = _add_card(
            state,
            object_id="orig1",
            ref="obj:orig1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        other_same_name = _add_card(
            state,
            object_id="bear2",
            ref="obj:bear2",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        different = _add_card(
            state,
            object_id="diff1",
            ref="obj:diff1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Giant", "power": "3", "toughness": "3"},
        )
        _add_card(
            state,
            object_id="lib1",
            ref="obj:lib1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Island",
            zone="library",
            owner="p1",
            controller="p1",
        )

        item = StackItem(
            ref="stk:pc",
            stack_id="3",
            label=PIRATED_COPY_NAME,
            kind="spell",
            controller="p1",
            source_object_id="obj:pc1",
            context={"effects": [{"op": PIRATED_COPY_CLONE_OP}]},
        )
        _, bound = _bind_original_occurrence_result(sink, item, {"op": PIRATED_COPY_CLONE_OP})
        clone_handler = default_semantic_choice_registry().handler_for_operation(PIRATED_COPY_CLONE_OP)
        prep = clone_handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn("obj:orig1", prep.request.choice.legal_values)
        self.assertIn(PIRATED_COPY_DECLINE, prep.request.choice.legal_values)
        self.assertNotIn("obj:pc1", prep.request.choice.legal_values)

        comp = clone_handler.complete(sink, item, bound, prep.request, "obj:orig1")
        self.assertIsInstance(comp.intents[0], PiratedCopyCloneIntent)
        actor, res = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(res["copied"])
        self.assertEqual(pc.printed_name, "Grizzly Bears")
        self.assertEqual(pc.annotations["type_line"], "Creature — Bear Pirate")
        self.assertEqual(pc.annotations["power"], "2")
        self.assertEqual(pc.annotations["toughness"], "2")
        self.assertEqual(pc.annotations[PIRATED_COPY_ANNOTATION_KEY]["granted_trigger"], PIRATED_COPY_TRIGGER_TEXT)
        self.assertIn(PIRATED_COPY_STATS_KEY, state.players["p1"].stats)

        self.assertTrue(pirated_copy_matches_damage_dealer(sink, pc, pc))
        self.assertTrue(pirated_copy_matches_damage_dealer(sink, pc, original))
        self.assertTrue(pirated_copy_matches_damage_dealer(sink, pc, other_same_name))
        self.assertFalse(pirated_copy_matches_damage_dealer(sink, pc, different))

        draw_handler = default_semantic_choice_registry().handler_for_operation(PIRATED_COPY_DRAW_OP)
        draw_prep = draw_handler.prepare(
            sink,
            item,
            {
                "op": PIRATED_COPY_DRAW_OP,
                "controller": "p1",
                "source_ref": "obj:pc1",
                "dealer_ref": "obj:bear2",
                "damaged_player": "p2",
            },
        )
        self.assertEqual(len(draw_prep.preparation_intents), 1)
        self.assertIsInstance(draw_prep.preparation_intents[0], PiratedCopyDrawIntent)
        _, draw_res = execute_creation_intent(sink, draw_prep.preparation_intents[0])
        self.assertTrue(draw_res["drew"])
        self.assertEqual(state.players["p1"].zones["hand"], ["lib1"])
        self.assertEqual(state.players["p1"].zones["library"], [])

    def test_pirated_copy_decline_keeps_original_stats_p2_sb_292(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        pc = _add_card(
            state,
            object_id="pc_dec",
            ref="obj:pc_dec",
            oracle_id=PIRATED_COPY_OID,
            printed_name=PIRATED_COPY_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"type_line": "Creature — Shapeshifter Pirate", "power": "0", "toughness": "0"},
        )
        _add_card(
            state,
            object_id="other1",
            ref="obj:other1",
            oracle_id=MOONLIGHT_HUNT_OID,
            printed_name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        intent = PiratedCopyCloneIntent(controller="p1", source_ref="obj:pc_dec", target_ref="")
        _, res = execute_creation_intent(sink, intent)
        self.assertFalse(res["copied"])
        self.assertEqual(pc.printed_name, PIRATED_COPY_NAME)
        self.assertNotIn(PIRATED_COPY_ANNOTATION_KEY, pc.annotations)


if __name__ == "__main__":
    unittest.main()
