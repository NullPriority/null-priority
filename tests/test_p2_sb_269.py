"""Unit tests for P2 Stage B batch ``p2-sb-269`` (bundle ``p2-b6-29``).

Cards covered:
1. Bill Ferny, Bree Swindler (``ebbe5d82-a7a4-4f4b-b038-095021d9a6a8``)
2. Fairgrounds Trumpeter (``3dfc6a52-d58c-4455-96fe-ec193743d67a``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b6_29_runtime import (
    BILL_FERNY_HORSE_OP,
    BILL_FERNY_MODE_DONATE_HORSE,
    BILL_FERNY_MODE_TREASURE,
    BILL_FERNY_NAME,
    BILL_FERNY_OP,
    BILL_FERNY_OPPONENT_OP,
    BILL_FERNY_ORACLE_ID,
    FAIRGROUNDS_TRUMPETER_NAME,
    FAIRGROUNDS_TRUMPETER_OP,
    FAIRGROUNDS_TRUMPETER_ORACLE_ID,
    BillFernyIntent,
    FairgroundsTrumpeterIntent,
    legal_bill_ferny_modes,
    plus_one_counter_placed_this_turn,
    record_plus_one_counter_placed,
    should_trigger_bill_ferny,
    should_trigger_fairgrounds_trumpeter,
)
from quorune.semantic_runtime.stack_effect_binding import bind_p2_b6_29_effect
from tests.common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_29.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self.logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logged.append((actor, code, summary, dict(details)))
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="combat",
                step="declare_blockers",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p1.zones["battlefield"] = []
    p2.zones["battlefield"] = []
    state = GameState(
        game_id="game_p2_sb_269",
        config=GameConfig(seed=269),
        players={"p1": p1, "p2": p2},
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _add_card(
    state: GameState,
    object_id: str,
    oracle_id: str | None,
    printed_name: str,
    controller: str,
    zone: str = "battlefield",
    annotations: dict | None = None,
    tapped: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=f"ref:{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=controller,
        controller=controller,
        tapped=tapped,
    )
    state.cards[object_id] = card
    if zone in state.players[controller].zones:
        state.players[controller].zones[zone].append(object_id)
    return card


class TestP2Sb269(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_db_p2_sb_269(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(BILL_FERNY_NAME, by_name)
        self.assertIn(FAIRGROUNDS_TRUMPETER_NAME, by_name)

        bill = self.db.by_oracle_id(BILL_FERNY_ORACLE_ID)
        self.assertIsNotNone(bill)
        self.assertEqual(bill.name, BILL_FERNY_NAME)
        expected_bill_material = (
            "Whenever Bill Ferny becomes blocked, choose one —\n"
            "• Create a Treasure token.\n"
            "• Target opponent gains control of target Horse you control. "
            "If they do, remove Bill Ferny from combat and create three Treasure tokens."
        )
        self.assertEqual(
            by_name[BILL_FERNY_NAME]["nodes"][0]["match"]["exact_material"],
            expected_bill_material,
        )

        trump = self.db.by_oracle_id(FAIRGROUNDS_TRUMPETER_ORACLE_ID)
        self.assertIsNotNone(trump)
        self.assertEqual(trump.name, FAIRGROUNDS_TRUMPETER_NAME)
        self.assertEqual(
            by_name[FAIRGROUNDS_TRUMPETER_NAME]["nodes"][0]["match"]["exact_material"],
            trump.oracle_text,
        )

    def test_registry_registers_all_handlers_p2_sb_269(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            BILL_FERNY_OP,
            BILL_FERNY_OPPONENT_OP,
            BILL_FERNY_HORSE_OP,
            FAIRGROUNDS_TRUMPETER_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_bill_ferny_triggers_once_multiple_blockers_p2_sb_269(self) -> None:
        self.assertFalse(should_trigger_bill_ferny(False, 0))
        self.assertTrue(should_trigger_bill_ferny(False, 1))
        self.assertTrue(should_trigger_bill_ferny(False, 3))
        self.assertFalse(should_trigger_bill_ferny(True, 3))

    def test_bill_ferny_mode_one_creates_single_treasure_p2_sb_269(self) -> None:
        state = _make_state()
        bill = _add_card(
            state,
            "bill_1",
            BILL_FERNY_ORACLE_ID,
            BILL_FERNY_NAME,
            "p1",
            annotations={"type_line": "Legendary Creature — Human Rogue"},
            tapped=True,
        )
        sink = _FakeSink(state, self.db)
        self.assertEqual(legal_bill_ferny_modes(sink, "p1"), (BILL_FERNY_MODE_TREASURE,))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BILL_FERNY_OP)
        item = StackItem(
            ref="stk:bill_1",
            stack_id="1",
            label="Bill Ferny trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=bill.object_id,
            context={"effects": [{"op": BILL_FERNY_OP}]},
        )
        bound = bind_p2_b6_29_effect(sink, item, {"op": BILL_FERNY_OP})
        self.assertIsNotNone(bound)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (BILL_FERNY_MODE_TREASURE,))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, bound, prep.request, BILL_FERNY_MODE_DONATE_HORSE)

        comp = handler.complete(sink, item, bound, prep.request, BILL_FERNY_MODE_TREASURE)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["treasures_created"], 1)
        treasures = [c for c in state.cards.values() if c.printed_name == "Treasure"]
        self.assertEqual(len(treasures), 1)
        self.assertEqual(treasures[0].controller, "p1")

    def test_bill_ferny_mode_two_donates_horse_removes_from_combat_stays_tapped_p2_sb_269(self) -> None:
        state = _make_state()
        bill = _add_card(
            state,
            "bill_1",
            BILL_FERNY_ORACLE_ID,
            BILL_FERNY_NAME,
            "p1",
            annotations={
                "type_line": "Legendary Creature — Human Rogue",
                "attacking": True,
                "in_combat": True,
            },
            tapped=True,
        )
        horse = _add_card(
            state,
            "horse_1",
            None,
            "Armored Warhorse",
            "p1",
            annotations={"type_line": "Creature — Horse"},
        )
        state.combat = SimpleNamespace(
            attackers={bill.object_id: "p2"},
            blockers={"blk_1": bill.object_id},
            blocked_by={bill.object_id: ["blk_1"]},
            removed_from_combat=set(),
        )
        sink = _FakeSink(state, self.db)
        self.assertEqual(
            legal_bill_ferny_modes(sink, "p1"),
            (BILL_FERNY_MODE_TREASURE, BILL_FERNY_MODE_DONATE_HORSE),
        )

        registry = default_semantic_choice_registry()
        item = StackItem(
            ref="stk:bill_2",
            stack_id="2",
            label="Bill Ferny trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=bill.object_id,
            context={"effects": [{"op": BILL_FERNY_OP}]},
        )
        h_mode = registry.handler_for_operation(BILL_FERNY_OP)
        p_mode = h_mode.prepare(sink, item, {"op": BILL_FERNY_OP, "controller": "p1", "source_ref": bill.ref})
        c_mode = h_mode.complete(
            sink, item, {"op": BILL_FERNY_OP, "controller": "p1", "source_ref": bill.ref}, p_mode.request, BILL_FERNY_MODE_DONATE_HORSE
        )
        self.assertEqual(c_mode.prepend_effects[0]["op"], BILL_FERNY_OPPONENT_OP)

        h_opp = registry.handler_for_operation(BILL_FERNY_OPPONENT_OP)
        p_opp = h_opp.prepare(sink, item, c_mode.prepend_effects[0])
        c_opp = h_opp.complete(sink, item, c_mode.prepend_effects[0], p_opp.request, "p2")
        self.assertEqual(c_opp.prepend_effects[0]["op"], BILL_FERNY_HORSE_OP)

        h_horse = registry.handler_for_operation(BILL_FERNY_HORSE_OP)
        p_horse = h_horse.prepare(sink, item, c_opp.prepend_effects[0])
        c_horse = h_horse.complete(sink, item, c_opp.prepend_effects[0], p_horse.request, horse.ref)
        self.assertEqual(len(c_horse.intents), 1)

        actor, details = execute_creation_intent(sink, c_horse.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["horse_donated"])
        self.assertTrue(details["removed_from_combat"])
        self.assertTrue(details["remained_tapped"])
        self.assertEqual(details["treasures_created"], 3)
        self.assertEqual(horse.controller, "p2")
        self.assertIn(horse.object_id, state.players["p2"].zones["battlefield"])
        self.assertNotIn(horse.object_id, state.players["p1"].zones["battlefield"])
        self.assertTrue(bill.tapped)
        self.assertNotIn(bill.object_id, state.combat.attackers)
        self.assertNotIn(bill.object_id, state.combat.blocked_by)
        treasures = [c for c in state.cards.values() if c.printed_name == "Treasure"]
        self.assertEqual(len(treasures), 3)

    def test_bill_ferny_mode_two_fizzles_when_horse_gone_p2_sb_269(self) -> None:
        state = _make_state()
        bill = _add_card(
            state,
            "bill_1",
            BILL_FERNY_ORACLE_ID,
            BILL_FERNY_NAME,
            "p1",
            annotations={"attacking": True, "in_combat": True},
            tapped=True,
        )
        sink = _FakeSink(state, self.db)
        intent = BillFernyIntent(
            controller="p1",
            source_ref=bill.ref,
            mode=BILL_FERNY_MODE_DONATE_HORSE,
            opponent_seat="p2",
            horse_ref="ref:missing_horse",
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["removed_from_combat"])
        self.assertEqual(details["treasures_created"], 0)
        self.assertTrue(bill.annotations["in_combat"])

    def test_fairgrounds_trumpeter_intervening_if_and_cr_400_7_p2_sb_269(self) -> None:
        state = _make_state(turn_sequence=3)
        trump = _add_card(
            state,
            "trump_1",
            FAIRGROUNDS_TRUMPETER_ORACLE_ID,
            FAIRGROUNDS_TRUMPETER_NAME,
            "p1",
            annotations={"type_line": "Creature — Elephant"},
        )
        sink = _FakeSink(state, self.db)

        # No +1/+1 counter placed yet -> intervening-if is False.
        self.assertFalse(plus_one_counter_placed_this_turn(sink, "p1", turn_sequence=3))
        self.assertFalse(should_trigger_fairgrounds_trumpeter(sink, trump, "p1", turn_sequence=3))

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FAIRGROUNDS_TRUMPETER_OP)
        item = StackItem(
            ref="stk:trump_1",
            stack_id="3",
            label="Fairgrounds Trumpeter trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=trump.object_id,
            context={"effects": [{"op": FAIRGROUNDS_TRUMPETER_OP}]},
        )
        prep_false = handler.prepare(
            sink, item, {"op": FAIRGROUNDS_TRUMPETER_OP, "controller": "p1", "source_ref": trump.ref, "turn_sequence": 3}
        )
        self.assertIsNone(prep_false.request)
        self.assertEqual(prep_false.continuation_effect, {})

        # Record a counter placed on a different permanent that later leaves / is donated (CR 400.7).
        record_plus_one_counter_placed(sink, "p1", permanent_ref="ref:gone_creature", turn_sequence=3)
        self.assertTrue(plus_one_counter_placed_this_turn(sink, "p1", turn_sequence=3))
        self.assertTrue(should_trigger_fairgrounds_trumpeter(sink, trump, "p1", turn_sequence=3))
        # Different turn is unaffected.
        self.assertFalse(plus_one_counter_placed_this_turn(sink, "p1", turn_sequence=4))

        prep_true = handler.prepare(
            sink, item, {"op": FAIRGROUNDS_TRUMPETER_OP, "controller": "p1", "source_ref": trump.ref, "turn_sequence": 3}
        )
        self.assertIsNone(prep_true.request)
        self.assertTrue(bool(prep_true.continuation_effect))
        comp = handler.complete(sink, item, prep_true.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["counters_added"], 1)
        self.assertEqual(trump.counters["+1/+1"], 1)

        # Executing when turn has no counter placed fizzles cleanly.
        intent_wrong_turn = FairgroundsTrumpeterIntent(
            controller="p1",
            source_ref=trump.ref,
            turn_sequence=4,
        )
        _, details_wrong = execute_creation_intent(sink, intent_wrong_turn)
        self.assertTrue(details_wrong["fizzled"])
        self.assertEqual(trump.counters["+1/+1"], 1)


if __name__ == "__main__":
    unittest.main()
