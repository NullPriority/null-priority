"""Unit tests for P2 Stage B batch ``p2-sb-248`` (bundle ``p2-b6-08``).

Cards covered:
1. Adventure Awaits (70235727-e330-46fa-b057-ddbb55cd1ac3, Sorcery)
2. Defend the Celestus (c079a636-cfd4-49cd-bcd4-54375b3fa355, Instant)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_adventure_defend_runtime import (
    ADVENTURE_AWAITS_CAPABILITY,
    ADVENTURE_AWAITS_EVENT,
    ADVENTURE_AWAITS_OP,
    DEFEND_THE_CELESTUS_CAPABILITY,
    DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
    DEFEND_THE_CELESTUS_EVENT,
    DEFEND_THE_CELESTUS_OP,
    AdventureAwaitsIntent,
    DefendTheCelestusIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_08.json"

ADVENTURE_AWAITS_OID = "70235727-e330-46fa-b057-ddbb55cd1ac3"
DEFEND_THE_CELESTUS_OID = "c079a636-cfd4-49cd-bcd4-54375b3fa355"
FOREST_OID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
BEAR_OID = "f2b5a8a7-0f04-4e85-8f57-1f3b4a0d5c01"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player or actor,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seed: int = 248) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_248",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = "p1"
    state.phase = "main1"
    state.step = "main"
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    zone: str,
    owner: str = "p1",
    controller: str = "p1",
    oracle_id: str = FOREST_OID,
    power: int | None = None,
    toughness: int | None = None,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    state.cards[object_id] = card
    zone_list = state.players[controller if zone == "battlefield" else owner].zones.setdefault(
        zone, []
    )
    zone_list.append(object_id)
    return card


def _make_stack_item(ref: str, op: str, controller: str = "p1") -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=ref,
        label=op,
        controller=controller,
        source_object_id=ref,
        op=op,
        effect_fields={"controller": controller, "source_ref": ref},
    )


class TestP2SB248(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registrations_p2_sb_248(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Adventure Awaits", by_name)
        self.assertIn("Defend the Celestus", by_name)

        adv_rec = self.card_db.lookup("Adventure Awaits")
        def_rec = self.card_db.lookup("Defend the Celestus")
        self.assertEqual(adv_rec.oracle_id, ADVENTURE_AWAITS_OID)
        self.assertEqual(def_rec.oracle_id, DEFEND_THE_CELESTUS_OID)
        self.assertEqual(
            by_name["Adventure Awaits"]["nodes"][0]["match"]["exact_material"],
            adv_rec.oracle_text,
        )
        self.assertEqual(
            by_name["Defend the Celestus"]["nodes"][0]["match"]["exact_material"],
            def_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        for op in (
            ADVENTURE_AWAITS_OP,
            DEFEND_THE_CELESTUS_OP,
            DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        item = _make_stack_item("stk_1", ADVENTURE_AWAITS_OP)
        bound_item, bound_effect = _bind_original_occurrence_result(
            sink, item, {"op": ADVENTURE_AWAITS_OP}
        )
        self.assertIs(bound_item, item)
        self.assertEqual(bound_effect["controller"], "p1")
        self.assertEqual(bound_effect["source_ref"], "stk_1")

    def test_adventure_awaits_reveal_creature_to_hand_p2_sb_248(self) -> None:
        state = _make_state(seed=101)
        sink = _FakeSink(state, self.card_db)
        # Bottom -> top: extra_bottom, land1, land2, creature1, land3, land4
        _add_card(state, object_id="10", ref="extra_bottom", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="11", ref="land_1", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="12", ref="land_2", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="13", ref="bear_1", name="Grizzly Bears", type_line="Creature — Bear", zone="library", oracle_id=BEAR_OID, power=2, toughness=2)
        _add_card(state, object_id="14", ref="land_3", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="15", ref="land_4", name="Forest", type_line="Basic Land — Forest", zone="library")

        handler = default_semantic_choice_registry().handler_for_operation(ADVENTURE_AWAITS_OP)
        item = _make_stack_item("adv_1", ADVENTURE_AWAITS_OP)
        effect = {"op": ADVENTURE_AWAITS_OP, "controller": "p1", "source_ref": "adv_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("bear_1",))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.public_context["capability"], ADVENTURE_AWAITS_CAPABILITY)

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, "bear_1")
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, AdventureAwaitsIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["put_into_hand"])
        self.assertFalse(details["drew_card"])
        self.assertEqual(details["revealed_card_ref"], "bear_1")
        self.assertEqual(state.players["p1"].zones["hand"], ["13"])
        self.assertEqual(len(state.players["p1"].zones["library"]), 5)
        self.assertEqual(state.players["p1"].zones["library"][-1], "10")
        self.assertEqual(len(details["bottom_order"]), 4)
        self.assertEqual(state.events[-1].code, ADVENTURE_AWAITS_EVENT)

    def test_adventure_awaits_decline_draws_card_p2_sb_248(self) -> None:
        state = _make_state(seed=102)
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="20", ref="next_draw", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="21", ref="land_1", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="22", ref="bear_1", name="Grizzly Bears", type_line="Creature — Bear", zone="library", oracle_id=BEAR_OID)
        _add_card(state, object_id="23", ref="land_2", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="24", ref="land_3", name="Forest", type_line="Basic Land — Forest", zone="library")
        _add_card(state, object_id="25", ref="land_4", name="Forest", type_line="Basic Land — Forest", zone="library")

        handler = default_semantic_choice_registry().handler_for_operation(ADVENTURE_AWAITS_OP)
        item = _make_stack_item("adv_2", ADVENTURE_AWAITS_OP)
        effect = {"op": ADVENTURE_AWAITS_OP, "controller": "p1", "source_ref": "adv_2"}
        prep = handler.prepare(sink, item, effect)
        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, "decline")
        _, details = execute_creation_intent(sink, completion.intents[0])

        self.assertFalse(details["put_into_hand"])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_card_ref"], "next_draw")
        self.assertEqual(state.players["p1"].zones["hand"], ["20"])
        self.assertEqual(len(state.players["p1"].zones["library"]), 5)

    def test_adventure_awaits_no_creature_auto_continues_and_draws_p2_sb_248(self) -> None:
        state = _make_state(seed=103)
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="30", ref="next_draw", name="Forest", type_line="Basic Land — Forest", zone="library")
        for idx in range(1, 6):
            _add_card(
                state,
                object_id=str(30 + idx),
                ref=f"land_{idx}",
                name="Forest",
                type_line="Basic Land — Forest",
                zone="library",
            )

        handler = default_semantic_choice_registry().handler_for_operation(ADVENTURE_AWAITS_OP)
        item = _make_stack_item("adv_3", ADVENTURE_AWAITS_OP)
        effect = {"op": ADVENTURE_AWAITS_OP, "controller": "p1", "source_ref": "adv_3"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["put_into_hand"])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_card_ref"], "next_draw")
        self.assertEqual(state.players["p1"].zones["hand"], ["30"])

    def test_adventure_awaits_small_library_p2_sb_248(self) -> None:
        state = _make_state(seed=104)
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="40", ref="only_land", name="Forest", type_line="Basic Land — Forest", zone="library")

        handler = default_semantic_choice_registry().handler_for_operation(ADVENTURE_AWAITS_OP)
        item = _make_stack_item("adv_4", ADVENTURE_AWAITS_OP)
        effect = {"op": ADVENTURE_AWAITS_OP, "controller": "p1", "source_ref": "adv_4"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["drawn_card_ref"], "only_land")
        self.assertEqual(state.players["p1"].zones["hand"], ["40"])
        self.assertEqual(state.players["p1"].zones["library"], [])

    def test_defend_the_celestus_single_and_three_targets_p2_sb_248(self) -> None:
        state = _make_state(seed=201)
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(state, object_id="51", ref="c1", name="Bear 1", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)
        c2 = _add_card(state, object_id="52", ref="c2", name="Bear 2", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)
        c3 = _add_card(state, object_id="53", ref="c3", name="Bear 3", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)
        _add_card(state, object_id="54", ref="opp_c", name="Opp Bear", type_line="Creature — Bear", zone="battlefield", owner="p2", controller="p2", oracle_id=BEAR_OID)

        handler = default_semantic_choice_registry().handler_for_operation(DEFEND_THE_CELESTUS_OP)
        item = _make_stack_item("def_1", DEFEND_THE_CELESTUS_OP)
        effect = {"op": DEFEND_THE_CELESTUS_OP, "controller": "p1", "source_ref": "def_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("c1", "c2", "c3"))
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 3)
        self.assertEqual(prep.request.public_context["capability"], DEFEND_THE_CELESTUS_CAPABILITY)

        # Single target -> 3 counters directly
        comp_one = handler.complete(sink, item, prep.continuation_effect, prep.request, ["c1"])
        self.assertEqual(len(comp_one.intents), 1)
        self.assertIsInstance(comp_one.intents[0], DefendTheCelestusIntent)
        _, details_one = execute_creation_intent(sink, comp_one.intents[0])
        self.assertEqual(c1.counters.get("+1/+1"), 3)
        self.assertEqual(details_one["total_counters_added"], 3)
        self.assertEqual(state.events[-1].code, DEFEND_THE_CELESTUS_EVENT)

        # Three targets -> 1 counter each directly
        comp_three = handler.complete(sink, item, prep.continuation_effect, prep.request, ["c1", "c2", "c3"])
        _, details_three = execute_creation_intent(sink, comp_three.intents[0])
        self.assertEqual(c1.counters.get("+1/+1"), 4)
        self.assertEqual(c2.counters.get("+1/+1"), 1)
        self.assertEqual(c3.counters.get("+1/+1"), 1)
        self.assertEqual(details_three["total_counters_added"], 3)

    def test_defend_the_celestus_two_targets_distribution_and_partial_fizzle_p2_sb_248(self) -> None:
        state = _make_state(seed=202)
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(state, object_id="61", ref="c1", name="Bear 1", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)
        c2 = _add_card(state, object_id="62", ref="c2", name="Bear 2", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(DEFEND_THE_CELESTUS_OP)
        dist_handler = registry.handler_for_operation(DEFEND_THE_CELESTUS_DISTRIBUTE_OP)
        item = _make_stack_item("def_2", DEFEND_THE_CELESTUS_OP)
        effect = {"op": DEFEND_THE_CELESTUS_OP, "controller": "p1", "source_ref": "def_2"}
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, ["c1", "c2"])
        self.assertEqual(len(comp.prepend_effects), 1)
        next_eff = comp.prepend_effects[0]
        self.assertEqual(next_eff["op"], DEFEND_THE_CELESTUS_DISTRIBUTE_OP)

        dist_prep = dist_handler.prepare(sink, item, next_eff)
        self.assertIsInstance(dist_prep.request.choice, ScalarChoice)
        self.assertEqual(dist_prep.request.choice.legal_values, ("2,1", "1,2"))
        dist_comp = dist_handler.complete(sink, item, dist_prep.continuation_effect, dist_prep.request, "1,2")
        _, details = execute_creation_intent(sink, dist_comp.intents[0])
        self.assertEqual(c1.counters.get("+1/+1"), 1)
        self.assertEqual(c2.counters.get("+1/+1"), 2)
        self.assertEqual(details["total_counters_added"], 3)

        # Partial fizzle: c1 leaves battlefield before resolution -> only c2 gets its 2 counters
        c1.zone = "graveyard"
        _, details_partial = execute_creation_intent(sink, dist_comp.intents[0])
        self.assertEqual(c1.counters.get("+1/+1"), 1)
        self.assertEqual(c2.counters.get("+1/+1"), 4)
        self.assertEqual(details_partial["total_counters_added"], 2)
        self.assertFalse(details_partial["fizzled"])

    def test_defend_the_celestus_rejects_illegal_targets_p2_sb_248(self) -> None:
        state = _make_state(seed=203)
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="71", ref="c1", name="Bear 1", type_line="Creature — Bear", zone="battlefield", oracle_id=BEAR_OID)
        _add_card(state, object_id="72", ref="opp_c", name="Opp Bear", type_line="Creature — Bear", zone="battlefield", owner="p2", controller="p2", oracle_id=BEAR_OID)

        handler = default_semantic_choice_registry().handler_for_operation(DEFEND_THE_CELESTUS_OP)
        item = _make_stack_item("def_3", DEFEND_THE_CELESTUS_OP)
        effect = {"op": DEFEND_THE_CELESTUS_OP, "controller": "p1", "source_ref": "def_3"}
        prep = handler.prepare(sink, item, effect)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["opp_c"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["c1", "c1"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, [])


if __name__ == "__main__":
    unittest.main()
