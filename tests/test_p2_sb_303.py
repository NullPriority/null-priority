"""Unit tests for P2 Stage B batch ``p2-sb-303`` (``p2-b7-03``):
Consuming Tide and Burning Hands.
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_16_choices import (
    BurningHandsChoiceHandler,
    ConsumingTideChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_consuming_burning_runtime import (
    BURNING_HANDS_CAPABILITY,
    BURNING_HANDS_EVENT,
    BURNING_HANDS_HANDLER_ID,
    BURNING_HANDS_OP,
    BURNING_HANDS_STATS_KEY,
    CONSUMING_TIDE_CAPABILITY,
    CONSUMING_TIDE_EVENT,
    CONSUMING_TIDE_HANDLER_ID,
    CONSUMING_TIDE_OP,
    CONSUMING_TIDE_STATS_KEY,
    BurningHandsIntent,
    ConsumingTideIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item

CONSUMING_TIDE_OID = "24cd8f54-c1d4-4040-93bf-a7b9b719ac30"
BURNING_HANDS_OID = "51a0d1c2-ff29-4ac9-84a2-ad4f566fee8d"


class _FakeSink:
    """Lightweight engine/context stand-in for isolated unit tests."""

    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.events_logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.events_logged.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3"), active: str = "p1") -> GameState:
    players = {}
    for seat in seats:
        p = PlayerState(seat=seat, name=seat, in_game=True)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
            "stack": [],
        }
        players[seat] = p
    state = GameState(
        game_id="test-sb-303",
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
    counters: dict | None = None,
    marked_damage: int = 0,
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
        is_token=is_token,
    )
    if counters is not None:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=str(ref),
        label=label,
        controller=controller,
        source_object_id=source_object_id,
        op=op,
        effect_fields={"p2_b7_03_version": 1},
    )


class TestP2Sb303(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_registry_and_binding_p2_sb_303(self) -> None:
        registry = default_semantic_choice_registry()
        ct_handler = registry.handler_for_operation(CONSUMING_TIDE_OP)
        bh_handler = registry.handler_for_operation(BURNING_HANDS_OP)
        self.assertEqual(ct_handler.handler_id, CONSUMING_TIDE_HANDLER_ID)
        self.assertEqual(ct_handler.capability, CONSUMING_TIDE_CAPABILITY)
        self.assertEqual(bh_handler.handler_id, BURNING_HANDS_HANDLER_ID)
        self.assertEqual(bh_handler.capability, BURNING_HANDS_CAPABILITY)

        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.card_db)
        ct_item = _make_stack_item(
            ref="stk-ct-1",
            label="Consuming Tide",
            controller="p1",
            source_object_id="obj-ct-spell",
            op=CONSUMING_TIDE_OP,
        )
        _, bound_ct = _bind_original_occurrence_result(
            sink, ct_item, {"op": CONSUMING_TIDE_OP, "p2_b7_03_version": 1}
        )
        self.assertEqual(bound_ct["controller"], "p1")
        self.assertEqual(bound_ct["source_ref"], "stk-ct-1")

        bh_item = _make_stack_item(
            ref="stk-bh-1",
            label="Burning Hands",
            controller="p2",
            source_object_id="obj-bh-spell",
            op=BURNING_HANDS_OP,
        )
        _, bound_bh = _bind_original_occurrence_result(
            sink, bh_item, {"op": BURNING_HANDS_OP, "p2_b7_03_version": 1}
        )
        self.assertEqual(bound_bh["controller"], "p2")
        self.assertEqual(bound_bh["source_ref"], "stk-bh-1")

    def test_consuming_tide_choice_chain_bounce_and_draw_p2_sb_303(self) -> None:
        state = _make_state(("p1", "p2", "p3"), active="p1")
        sink = _FakeSink(state, self.card_db)

        # Lands should never be chosen or bounced.
        p1_land = _add_card(
            state,
            object_id="10",
            ref="ref-p1-land",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Island",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Basic Land — Island"},
        )
        # p1 controls 2 nonland permanents.
        p1_keep = _add_card(
            state,
            object_id="11",
            ref="ref-p1-keep",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Artifact A",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Artifact"},
        )
        p1_bounce = _add_card(
            state,
            object_id="12",
            ref="ref-p1-bounce",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Creature A",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Fish"},
        )
        # p2 controls 3 nonland permanents (one owned by p3 — returns to p3's hand).
        p2_keep = _add_card(
            state,
            object_id="21",
            ref="ref-p2-keep",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Enchantment B",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Enchantment"},
        )
        p2_bounce = _add_card(
            state,
            object_id="22",
            ref="ref-p2-bounce",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Creature B",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear"},
        )
        stolen_owned_by_p3 = _add_card(
            state,
            object_id="23",
            ref="ref-stolen-p3",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Stolen Relic",
            zone="battlefield",
            owner="p3",
            controller="p2",
            annotations={"type_line": "Artifact"},
        )
        # p3 controls NO nonland permanents and should be skipped automatically.
        # Add library cards for p1 to draw.
        _add_card(
            state,
            object_id="90",
            ref="ref-lib-1",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Draw 1",
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="91",
            ref="ref-lib-2",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Draw 2",
            zone="library",
            owner="p1",
        )
        # Give p3 2 cards already in hand so after bounce p1 has 1, p2 has 1, p3 has 3 (1+2).
        _add_card(
            state,
            object_id="30",
            ref="ref-p3-hand-1",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Hand Card 1",
            zone="hand",
            owner="p3",
        )
        _add_card(
            state,
            object_id="31",
            ref="ref-p3-hand-2",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Hand Card 2",
            zone="hand",
            owner="p3",
        )

        handler = ConsumingTideChoiceHandler()
        prep1 = handler.prepare(
            {"op": CONSUMING_TIDE_OP, "controller": "p1", "source_ref": "stk-ct"},
            sink,
        )
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.public_context["choosing_seat"], "p1")
        self.assertEqual(prep1.request.choice.legal_refs, ("ref-p1-keep", "ref-p1-bounce"))

        # Reject illegal choice (land).
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                SimpleNamespace(effect=prep1.continuation_effect),
                {"chosen_ref": "ref-p1-land"},
                sink,
            )

        comp1 = handler.complete(
            SimpleNamespace(effect=prep1.continuation_effect),
            {"chosen_ref": "ref-p1-keep"},
            sink,
        )
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(comp1.prepend_effects[0], sink)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.public_context["choosing_seat"], "p2")
        self.assertEqual(
            prep2.request.choice.legal_refs,
            ("ref-p2-keep", "ref-p2-bounce", "ref-stolen-p3"),
        )

        comp2 = handler.complete(
            SimpleNamespace(effect=prep2.continuation_effect),
            {"chosen_ref": "ref-p2-keep"},
            sink,
        )
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], ConsumingTideIntent)

        _, details = execute_creation_intent(sink, comp2.intents[0])
        # Land and chosen permanents remain on battlefield.
        self.assertEqual(p1_land.zone, "battlefield")
        self.assertEqual(p1_keep.zone, "battlefield")
        self.assertEqual(p2_keep.zone, "battlefield")
        # Unchosen nonland permanents return to their owners' hands.
        self.assertEqual(p1_bounce.zone, "hand")
        self.assertEqual(p1_bounce.controller, "p1")
        self.assertEqual(p2_bounce.zone, "hand")
        self.assertEqual(p2_bounce.controller, "p2")
        self.assertEqual(stolen_owned_by_p3.zone, "hand")
        self.assertEqual(stolen_owned_by_p3.controller, "p3")
        # After bounce: p1 has 1, p2 has 1, p3 has 3 -> only p3 has more than p1 -> draw 1.
        self.assertEqual(details["controller_hand_size_after_bounce"], 1)
        self.assertEqual(details["opponents_with_more_cards"], ["p3"])
        self.assertEqual(details["cards_drawn"], 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 2)
        self.assertEqual(sink.events_logged[-1][1], CONSUMING_TIDE_EVENT)
        self.assertEqual(len(state.players["p1"].stats[CONSUMING_TIDE_STATS_KEY]), 1)

    def test_consuming_tide_auto_continue_when_no_nonland_permanents_p2_sb_303(self) -> None:
        state = _make_state(("p1", "p2"), active="p1")
        sink = _FakeSink(state, self.card_db)
        _add_card(
            state,
            object_id="10",
            ref="ref-land-only",
            oracle_id=CONSUMING_TIDE_OID,
            printed_name="Island",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Basic Land — Island"},
        )
        handler = ConsumingTideChoiceHandler()
        prep = handler.prepare(
            {"op": CONSUMING_TIDE_OP, "controller": "p1", "source_ref": "stk-ct-empty"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["bounced_object_ids"], [])
        self.assertEqual(details["cards_drawn"], 0)

    def test_burning_hands_non_green_and_green_creature_p2_sb_303(self) -> None:
        state = _make_state(("p1", "p2"), active="p1")
        sink = _FakeSink(state, self.card_db)
        red_creature = _add_card(
            state,
            object_id="40",
            ref="ref-red-goblin",
            oracle_id=BURNING_HANDS_OID,
            printed_name="Red Goblin",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin", "colors": ["R"]},
        )
        green_creature = _add_card(
            state,
            object_id="41",
            ref="ref-green-elf",
            oracle_id=BURNING_HANDS_OID,
            printed_name="Green Elf",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Elf", "colors": ["G"]},
        )
        _add_card(
            state,
            object_id="42",
            ref="ref-non-target-artifact",
            oracle_id=BURNING_HANDS_OID,
            printed_name="Sol Ring",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact", "colors": []},
        )

        handler = BurningHandsChoiceHandler()
        prep = handler.prepare(
            {"op": BURNING_HANDS_OP, "controller": "p1", "source_ref": "stk-bh-1"},
            sink,
        )
        self.assertEqual(prep.request.choice.legal_refs, ("ref-red-goblin", "ref-green-elf"))

        comp_red = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"target_ref": "ref-red-goblin"},
            sink,
        )
        _, det_red = execute_creation_intent(sink, comp_red.intents[0])
        self.assertTrue(det_red["resolved"])
        self.assertFalse(det_red["is_green"])
        self.assertEqual(det_red["damage_dealt"], 2)
        self.assertEqual(red_creature.marked_damage, 2)

        comp_green = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"target_ref": "ref-green-elf"},
            sink,
        )
        _, det_green = execute_creation_intent(sink, comp_green.intents[0])
        self.assertTrue(det_green["resolved"])
        self.assertTrue(det_green["is_green"])
        self.assertEqual(det_green["damage_dealt"], 6)
        self.assertEqual(green_creature.marked_damage, 6)
        self.assertEqual(sink.events_logged[-1][1], BURNING_HANDS_EVENT)
        self.assertEqual(len(state.players["p1"].stats[BURNING_HANDS_STATS_KEY]), 2)

    def test_burning_hands_planeswalker_and_illegal_target_p2_sb_303(self) -> None:
        state = _make_state(("p1", "p2"), active="p1")
        sink = _FakeSink(state, self.card_db)
        green_pw = _add_card(
            state,
            object_id="50",
            ref="ref-green-pw",
            oracle_id=BURNING_HANDS_OID,
            printed_name="Green Planeswalker",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Legendary Planeswalker — Nissa", "colors": ["G", "U"]},
            counters={"loyalty": 5},
        )
        _, det_pw = execute_creation_intent(
            sink,
            BurningHandsIntent(
                controller="p1",
                source_ref="stk-bh-pw",
                target_ref="ref-green-pw",
            ),
        )
        self.assertTrue(det_pw["resolved"])
        self.assertTrue(det_pw["is_green"])
        self.assertEqual(det_pw["damage_dealt"], 6)
        self.assertEqual(green_pw.counters["loyalty"], 0)

        # Target removed before resolution -> fizzles cleanly.
        green_pw.zone = "graveyard"
        _, det_fizzle = execute_creation_intent(
            sink,
            BurningHandsIntent(
                controller="p1",
                source_ref="stk-bh-fizzle",
                target_ref="ref-green-pw",
            ),
        )
        self.assertFalse(det_fizzle["resolved"])
        self.assertEqual(det_fizzle["reason"], "target_no_longer_legal")
        self.assertEqual(det_fizzle["damage_dealt"], 0)

    def test_burning_hands_no_legal_targets_auto_continue_p2_sb_303(self) -> None:
        state = _make_state(("p1", "p2"), active="p1")
        sink = _FakeSink(state, self.card_db)
        handler = BurningHandsChoiceHandler()
        prep = handler.prepare(
            {"op": BURNING_HANDS_OP, "controller": "p1", "source_ref": "stk-bh-none"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)


if __name__ == "__main__":
    unittest.main()
