"""Stage B tests for P2 Batch 7 ``p2-sb-338`` (``p2-b7-38``).

Covers:
1. Rakdos's Return (Sorcery, {X}{B}{R})
2. Dovin's Dismissal (Instant, {2}{W}{U})
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_rakdos_dovin_runtime import (
    DOVINS_DISMISSAL_CAPABILITY,
    DOVINS_DISMISSAL_NAME,
    DOVINS_DISMISSAL_OP,
    DOVINS_DISMISSAL_SEARCH_NAME,
    DOVINS_DISMISSAL_STATS_KEY,
    RAKDOSS_RETURN_CAPABILITY,
    RAKDOSS_RETURN_NAME,
    RAKDOSS_RETURN_OP,
    RAKDOSS_RETURN_STATS_KEY,
    bind_p2_b7_38_effect,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

RAKDOSS_RETURN_OID = "52d1d575-3e7f-4df1-8c89-aee0cac03aca"
DOVINS_DISMISSAL_OID = "6db5f1a7-4cd8-42e2-a5d8-1603206ad0cc"
DOVIN_PLANESWALKER_OID = "a3386efe-d6c5-4853-a4db-61460da3364a"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
ISLAND_OID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_38.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase, *, seed: int = 42) -> None:
        self.state = state
        self.card_db = card_db
        self.rng = random.Random(seed)
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state() -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    for p in (p1, p2):
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            p.zones.setdefault(zone, [])
    return GameState(
        game_id="test-p2-sb-338",
        config=GameConfig(),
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
    oid: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
    counters: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    if tapped:
        card.tapped = True
    if counters is not None:
        card.counters = dict(counters)
    state.cards[oid] = card
    state.players[owner].zones.setdefault(zone, []).append(oid)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    label: str,
    controller: str,
    source_object_id: str,
    effect: dict,
    context: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=f"stack:{stack_id}", stack_id=stack_id, label=label, controller=controller,
        source_object_id=source_object_id, effect=effect, copy_effect=True, extra_context=context,
    )


class TestP2Sb338(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_338(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(RAKDOSS_RETURN_NAME, handlers)
        self.assertIn(DOVINS_DISMISSAL_NAME, handlers)

        rr_card = self.card_db.by_oracle_id(RAKDOSS_RETURN_OID)
        dd_card = self.card_db.by_oracle_id(DOVINS_DISMISSAL_OID)
        self.assertEqual(
            handlers[RAKDOSS_RETURN_NAME]["nodes"][0]["match"]["exact_material"],
            rr_card.oracle_text,
        )
        self.assertEqual(
            handlers[DOVINS_DISMISSAL_NAME]["nodes"][0]["match"]["exact_material"],
            dd_card.oracle_text,
        )

        rr_handler = self.registry.handler_for_operation(RAKDOSS_RETURN_OP)
        dd_handler = self.registry.handler_for_operation(DOVINS_DISMISSAL_OP)
        self.assertEqual(rr_handler.capability, RAKDOSS_RETURN_CAPABILITY)
        self.assertEqual(dd_handler.capability, DOVINS_DISMISSAL_CAPABILITY)
        self.assertEqual(rr_handler.schema_version, 1)
        self.assertEqual(dd_handler.schema_version, 1)
        self.assertTrue(rr_handler.rule_references)
        self.assertTrue(dd_handler.rule_references)

        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item(
            stack_id="1",
            label=RAKDOSS_RETURN_NAME,
            controller="p1",
            source_object_id="rr1",
            effect={"op": RAKDOSS_RETURN_OP, "x_value": 2, "target_ref": "p2"},
        )
        bound_item, bound = _bind_original_occurrence_result(
            sink, item, {"op": RAKDOSS_RETURN_OP, "x_value": 2, "target_ref": "p2"}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["x_value"], 2)
        self.assertEqual(bound["target_ref"], "p2")

    def test_rakdoss_return_opponent_damage_and_discard_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        start_life = state.players["p2"].life
        c1 = _add_card(state, oid="h1", ref="h1", oracle_id=ISLAND_OID, printed_name="Island", zone="hand", owner="p2")
        c2 = _add_card(state, oid="h2", ref="h2", oracle_id=PLAINS_OID, printed_name="Plains", zone="hand", owner="p2")
        c3 = _add_card(state, oid="h3", ref="h3", oracle_id=GRIZZLY_BEARS_OID, printed_name="Grizzly Bears", zone="hand", owner="p2")

        effect = {"op": RAKDOSS_RETURN_OP, "x_value": 2, "target_ref": "p2"}
        item = _make_stack_item(
            stack_id="10",
            label=RAKDOSS_RETURN_NAME,
            controller="p1",
            source_object_id="rr1",
            effect=effect,
        )
        bound = bind_p2_b7_38_effect(sink, item, effect)
        handler = self.registry.handler_for_operation(RAKDOSS_RETURN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(set(prep.request.choice.legal_refs), {c1.ref, c2.ref, c3.ref})

        # Invalid choice count raises.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, {"discard_refs": [c1.ref]})
        # Duplicate ref raises.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, {"discard_refs": [c1.ref, c1.ref]})

        comp = handler.complete(sink, item, prep.continuation_effect, {"discard_refs": [c1.ref, c3.ref]})
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.players["p2"].life, start_life - 2)
        self.assertEqual(state.players["p2"].zones["hand"], [c2.object_id])
        self.assertEqual(set(state.players["p2"].zones["graveyard"]), {c1.object_id, c3.object_id})
        rec = state.players["p1"].stats[RAKDOSS_RETURN_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["damage_dealt"], 2)
        self.assertEqual(rec["discarded_refs"], [c1.ref, c3.ref])

    def test_rakdoss_return_planeswalker_and_full_hand_discard_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        pw = _add_card(
            state,
            oid="pw1",
            ref="pw1",
            oracle_id=DOVIN_PLANESWALKER_OID,
            printed_name=DOVINS_DISMISSAL_SEARCH_NAME,
            zone="battlefield",
            owner="p2",
            counters={"loyalty": 5},
        )
        c1 = _add_card(state, oid="h1", ref="h1", oracle_id=ISLAND_OID, printed_name="Island", zone="hand", owner="p2")
        c2 = _add_card(state, oid="h2", ref="h2", oracle_id=PLAINS_OID, printed_name="Plains", zone="hand", owner="p2")

        effect = {"op": RAKDOSS_RETURN_OP, "x_value": 3, "target_ref": pw.ref}
        item = _make_stack_item(
            stack_id="11",
            label=RAKDOSS_RETURN_NAME,
            controller="p1",
            source_object_id="rr2",
            effect=effect,
        )
        handler = self.registry.handler_for_operation(RAKDOSS_RETURN_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "must_discard_entire_hand")

        comp = handler.complete(sink, item, prep.continuation_effect, None)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(pw.counters["loyalty"], 2)
        self.assertEqual(state.players["p2"].zones["hand"], [])
        self.assertEqual(set(state.players["p2"].zones["graveyard"]), {c1.object_id, c2.object_id})
        rec = state.players["p1"].stats[RAKDOSS_RETURN_STATS_KEY][-1]
        self.assertEqual(rec["target_kind"], "planeswalker")
        self.assertEqual(rec["loyalty_removed"], 3)

    def test_rakdoss_return_x_zero_and_illegal_target_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        start_life = state.players["p2"].life
        _add_card(state, oid="h1", ref="h1", oracle_id=ISLAND_OID, printed_name="Island", zone="hand", owner="p2")

        handler = self.registry.handler_for_operation(RAKDOSS_RETURN_OP)

        # X = 0
        eff_zero = {"op": RAKDOSS_RETURN_OP, "x_value": 0, "target_ref": "p2"}
        item_zero = _make_stack_item(
            stack_id="12",
            label=RAKDOSS_RETURN_NAME,
            controller="p1",
            source_object_id="rr3",
            effect=eff_zero,
        )
        prep_zero = handler.prepare(sink, item_zero, eff_zero)
        self.assertIsNone(prep_zero.request)
        self.assertEqual(prep_zero.auto_continue.reason, "x_is_zero")
        execute_creation_intent(sink, handler.complete(sink, item_zero, prep_zero.continuation_effect, None).intents[0])
        self.assertEqual(state.players["p2"].life, start_life)
        self.assertEqual(len(state.players["p2"].zones["hand"]), 1)

        # Illegal target (self)
        eff_illegal = {"op": RAKDOSS_RETURN_OP, "x_value": 3, "target_ref": "p1"}
        item_illegal = _make_stack_item(
            stack_id="13",
            label=RAKDOSS_RETURN_NAME,
            controller="p1",
            source_object_id="rr4",
            effect=eff_illegal,
        )
        prep_ill = handler.prepare(sink, item_illegal, eff_illegal)
        self.assertIsNone(prep_ill.request)
        self.assertEqual(prep_ill.auto_continue.reason, "target_illegal")
        execute_creation_intent(sink, handler.complete(sink, item_illegal, prep_ill.continuation_effect, None).intents[0])
        self.assertTrue(state.players["p1"].stats[RAKDOSS_RETURN_STATS_KEY][-1]["fizzled"])

    def test_dovins_dismissal_tuck_and_search_library_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db, seed=99)
        tapped_bear = _add_card(
            state,
            oid="b1",
            ref="b1",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        _add_card(state, oid="p2_lib1", ref="p2_lib1", oracle_id=ISLAND_OID, printed_name="Island", zone="library", owner="p2")
        # p1 library with Dovin and filler lands
        dovin = _add_card(
            state,
            oid="d1",
            ref="d1",
            oracle_id=DOVIN_PLANESWALKER_OID,
            printed_name=DOVINS_DISMISSAL_SEARCH_NAME,
            zone="library",
            owner="p1",
        )
        for i in range(5):
            _add_card(
                state,
                oid=f"l{i}",
                ref=f"l{i}",
                oracle_id=PLAINS_OID,
                printed_name="Plains",
                zone="library",
                owner="p1",
            )
        lib_before = list(state.players["p1"].zones["library"])

        effect = {"op": DOVINS_DISMISSAL_OP, "target_ref": tapped_bear.ref}
        item = _make_stack_item(
            stack_id="20",
            label=DOVINS_DISMISSAL_NAME,
            controller="p1",
            source_object_id="dd1",
            effect=effect,
        )
        handler = self.registry.handler_for_operation(DOVINS_DISMISSAL_OP)
        prep1 = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)

        comp1 = handler.complete(sink, item, prep1.continuation_effect, {"search_mode": "library"})
        self.assertEqual(len(comp1.intents), 0)
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.legal_refs, (dovin.ref,))

        comp2 = handler.complete(sink, item, prep2.continuation_effect, {"chosen_ref": dovin.ref})
        execute_creation_intent(sink, comp2.intents[0])

        # Tapped bear is on TOP (index -1) of p2's library and untapped.
        self.assertEqual(state.players["p2"].zones["library"][-1], tapped_bear.object_id)
        self.assertEqual(tapped_bear.zone, "library")
        self.assertFalse(getattr(tapped_bear, "tapped", False))
        # Dovin moved to p1's hand.
        self.assertEqual(state.players["p1"].zones["hand"], [dovin.object_id])
        self.assertNotIn(dovin.object_id, state.players["p1"].zones["library"])
        rec = state.players["p1"].stats[DOVINS_DISMISSAL_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["tucked_ref"], tapped_bear.ref)
        self.assertEqual(rec["revealed_ref"], dovin.ref)
        self.assertEqual(rec["found_from_zone"], "library")
        self.assertTrue(rec["shuffled"])
        self.assertNotEqual(state.players["p1"].zones["library"], [x for x in lib_before if x != dovin.object_id])

    def test_dovins_dismissal_no_target_graveyard_only_no_shuffle_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        dovin_gy = _add_card(
            state,
            oid="d_gy",
            ref="d_gy",
            oracle_id=DOVIN_PLANESWALKER_OID,
            printed_name=DOVINS_DISMISSAL_SEARCH_NAME,
            zone="graveyard",
            owner="p1",
        )
        for i in range(6):
            _add_card(
                state,
                oid=f"l{i}",
                ref=f"l{i}",
                oracle_id=ISLAND_OID,
                printed_name="Island",
                zone="library",
                owner="p1",
            )
        lib_before = list(state.players["p1"].zones["library"])

        effect = {"op": DOVINS_DISMISSAL_OP}
        item = _make_stack_item(
            stack_id="21",
            label=DOVINS_DISMISSAL_NAME,
            controller="p1",
            source_object_id="dd2",
            effect=effect,
        )
        handler = self.registry.handler_for_operation(DOVINS_DISMISSAL_OP)
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            {"search_mode": "graveyard", "chosen_ref": dovin_gy.ref},
        )
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(state.players["p1"].zones["hand"], [dovin_gy.object_id])
        self.assertEqual(state.players["p1"].zones["library"], lib_before)
        rec = state.players["p1"].stats[DOVINS_DISMISSAL_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["tucked_ref"], "")
        self.assertEqual(rec["revealed_ref"], dovin_gy.ref)
        self.assertFalse(rec["shuffled"])

    def test_dovins_dismissal_fizzles_when_target_untapped_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        untapped_bear = _add_card(
            state,
            oid="b2",
            ref="b2",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            tapped=False,
        )
        dovin_gy = _add_card(
            state,
            oid="d_gy",
            ref="d_gy",
            oracle_id=DOVIN_PLANESWALKER_OID,
            printed_name=DOVINS_DISMISSAL_SEARCH_NAME,
            zone="graveyard",
            owner="p1",
        )

        effect = {"op": DOVINS_DISMISSAL_OP, "target_ref": untapped_bear.ref}
        item = _make_stack_item(
            stack_id="22",
            label=DOVINS_DISMISSAL_NAME,
            controller="p1",
            source_object_id="dd3",
            effect=effect,
        )
        handler = self.registry.handler_for_operation(DOVINS_DISMISSAL_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "target_illegal")
        execute_creation_intent(sink, handler.complete(sink, item, prep.continuation_effect, None).intents[0])

        # Neither tuck nor search occurred.
        self.assertEqual(untapped_bear.zone, "battlefield")
        self.assertEqual(dovin_gy.zone, "graveyard")
        rec = state.players["p1"].stats[DOVINS_DISMISSAL_STATS_KEY][-1]
        self.assertTrue(rec["fizzled"])
        self.assertFalse(rec["shuffled"])

    def test_dovins_dismissal_decline_and_fail_to_find_p2_sb_338(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db, seed=123)
        tapped_bear = _add_card(
            state,
            oid="b3",
            ref="b3",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            tapped=True,
        )
        for i in range(6):
            _add_card(
                state,
                oid=f"l{i}",
                ref=f"l{i}",
                oracle_id=PLAINS_OID,
                printed_name="Plains",
                zone="library",
                owner="p1",
            )
        lib_before = list(state.players["p1"].zones["library"])

        handler = self.registry.handler_for_operation(DOVINS_DISMISSAL_OP)

        # Decline search: tucks, no shuffle.
        eff1 = {"op": DOVINS_DISMISSAL_OP, "target_ref": tapped_bear.ref}
        item1 = _make_stack_item(
            stack_id="23",
            label=DOVINS_DISMISSAL_NAME,
            controller="p1",
            source_object_id="dd4",
            effect=eff1,
        )
        prep1 = handler.prepare(sink, item1, eff1)
        execute_creation_intent(sink, handler.complete(sink, item1, prep1.continuation_effect, {"search_mode": "decline"}).intents[0])
        self.assertEqual(tapped_bear.zone, "library")
        self.assertEqual(state.players["p1"].zones["library"], lib_before)
        self.assertFalse(state.players["p1"].stats[DOVINS_DISMISSAL_STATS_KEY][-1]["shuffled"])

        # Search both with fail to find (no Dovin present): still shuffles.
        eff2 = {"op": DOVINS_DISMISSAL_OP}
        item2 = _make_stack_item(
            stack_id="24",
            label=DOVINS_DISMISSAL_NAME,
            controller="p1",
            source_object_id="dd5",
            effect=eff2,
        )
        prep2 = handler.prepare(sink, item2, eff2)
        execute_creation_intent(
            sink,
            handler.complete(sink, item2, prep2.continuation_effect, {"search_mode": "both", "chosen_ref": ""}).intents[0],
        )
        rec2 = state.players["p1"].stats[DOVINS_DISMISSAL_STATS_KEY][-1]
        self.assertFalse(rec2["fizzled"])
        self.assertEqual(rec2["revealed_ref"], "")
        self.assertTrue(rec2["shuffled"])
        self.assertNotEqual(state.players["p1"].zones["library"], lib_before)


if __name__ == "__main__":
    unittest.main()
