"""Unit tests for P2 Stage B batch ``p2-sb-232`` (``p2-b5-52``).

Cards covered:
1. The Blue Spirit (``497e9c7c-a16d-43e5-a7ec-04153aa2566a``)
2. Animal Attendant (``787e6cc6-d97a-4229-97d1-ec2377d138d3``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_tokens_counters_08_runtime import (
    ANIMAL_ATTENDANT_NAME,
    ANIMAL_ATTENDANT_OP,
    ANIMAL_ATTENDANT_ORACLE_ID,
    ANIMAL_ATTENDANT_SPEND_OP,
    MANA_COLOR_OPTIONS,
    P2_B5_52_INTENT_TYPES,
    P2_B5_52_OPS,
    THE_BLUE_SPIRIT_DRAW_OP,
    THE_BLUE_SPIRIT_FLASH_OP,
    THE_BLUE_SPIRIT_NAME,
    THE_BLUE_SPIRIT_ORACLE_ID,
    AnimalAttendantManaIntent,
    AnimalAttendantSpendIntent,
    TheBlueSpiritDrawIntent,
    TheBlueSpiritFlashIntent,
    bind_p2_b5_52_effect,
    can_cast_creature_as_though_flash,
    is_combat_phase,
    is_non_human_creature,
    pending_animal_attendant_riders,
    record_creature_spell_cast,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_52.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_232.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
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


def _make_state(
    *seats: str,
    active: str | None = None,
    phase: str = "main",
    step: str = "precombat_main",
    turn_sequence: int = 1,
) -> GameState:
    seat_list = list(seats) if seats else ["p1", "p2"]
    active_seat = active or seat_list[0]
    players = {}
    for seat in seat_list:
        p = PlayerState(seat=seat, name=seat, in_game=True, life=40)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test_p2_sb_232",
        config=GameConfig(seed=232),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seat_list},
        commander_oracle_ids={seat: [] for seat in seat_list},
        turn_order=list(seat_list),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_seat,
        priority_player=active_seat,
        phase=phase,
        step=step,
        turn_sequence=turn_sequence,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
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
    controller: str | None = None,
    type_line: str = "",
    is_token: bool = False,
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {}
    if type_line:
        ann["type_line"] = type_line
    if is_token:
        ann["is_token"] = True
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[object_id] = card
    zone_owner = ctrl if zone == "battlefield" else owner
    state.players[zone_owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB232(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_records_p2_sb_232(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers.keys()), {THE_BLUE_SPIRIT_NAME, ANIMAL_ATTENDANT_NAME})

        for name, expected_oid in (
            (THE_BLUE_SPIRIT_NAME, THE_BLUE_SPIRIT_ORACLE_ID),
            (ANIMAL_ATTENDANT_NAME, ANIMAL_ATTENDANT_ORACLE_ID),
        ):
            rec = self.db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)
            h = handlers[name]
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            oracle_lines = [line.strip() for line in (rec.oracle_text or "").splitlines() if line.strip()]
            self.assertEqual(len(h["nodes"]), len(oracle_lines))
            for node, line in zip(h["nodes"], oracle_lines):
                self.assertEqual(node["match"]["exact_material"], line)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["batch_id"], "p2-sb-232")
            self.assertNotIn("test_modules", frag)
            self.assertEqual(
                {c["name"]: c["oracle_id"] for c in frag["cards"]},
                {
                    THE_BLUE_SPIRIT_NAME: THE_BLUE_SPIRIT_ORACLE_ID,
                    ANIMAL_ATTENDANT_NAME: ANIMAL_ATTENDANT_ORACLE_ID,
                },
            )

    def test_registry_and_intent_registration_p2_sb_232(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_52_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_52_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_stack_effect_binding_p2_sb_232(self) -> None:
        state = _make_state("p1", "p2")
        spirit = _add_card(
            state,
            object_id="10",
            ref="obj_spirit",
            oracle_id=THE_BLUE_SPIRIT_ORACLE_ID,
            printed_name=THE_BLUE_SPIRIT_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Human Rogue Ally",
        )
        sink = _FakeSink(state, self.db)
        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=THE_BLUE_SPIRIT_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=spirit.object_id,
            card_object_id=None,
            context={"entering_ref": "obj_bear", "is_combat": True, "is_nontoken": True},
        )
        bound = bind_p2_b5_52_effect(
            sink,
            item,
            {"op": THE_BLUE_SPIRIT_DRAW_OP, "p2_b5_52_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "obj_spirit")
        self.assertEqual(bound["entering_ref"], "obj_bear")
        self.assertTrue(bound["is_combat"])

        with self.assertRaises(Exception):
            bind_p2_b5_52_effect(
                sink,
                item,
                {"op": THE_BLUE_SPIRIT_DRAW_OP, "p2_b5_52_version": 99},
            )

    def test_the_blue_spirit_first_creature_flash_p2_sb_232(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=1)
        _add_card(
            state,
            object_id="1",
            ref="spirit_1",
            oracle_id=THE_BLUE_SPIRIT_ORACLE_ID,
            printed_name=THE_BLUE_SPIRIT_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Human Rogue Ally",
        )
        sink = _FakeSink(state, self.db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(THE_BLUE_SPIRIT_FLASH_OP)

        # First creature spell on turn 1 -> flash permission active
        self.assertTrue(can_cast_creature_as_though_flash(state, "p1"))
        self.assertFalse(can_cast_creature_as_though_flash(state, "p2"))
        prep = handler.prepare(
            {"op": THE_BLUE_SPIRIT_FLASH_OP, "p2_b5_52_version": 1, "_actor": "p1", "_source_ref": "spirit_1"},
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], TheBlueSpiritFlashIntent)
        self.assertTrue(prep.preparation_intents[0].granted)
        execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(state.players["p1"].stats["p2_b5_52_first_creature_flash_active"])

        # After casting a creature spell this turn -> no longer granted
        self.assertEqual(record_creature_spell_cast(sink, "p1"), 1)
        self.assertFalse(can_cast_creature_as_though_flash(state, "p1"))
        prep2 = handler.prepare(
            {"op": THE_BLUE_SPIRIT_FLASH_OP, "p2_b5_52_version": 1, "_actor": "p1", "_source_ref": "spirit_1"},
            sink,
        )
        self.assertFalse(prep2.preparation_intents[0].granted)
        execute_creation_intent(sink, prep2.preparation_intents[0])
        self.assertFalse(state.players["p1"].stats["p2_b5_52_first_creature_flash_active"])

        # Next turn -> resets and is granted again
        state.turn_sequence = 2
        self.assertTrue(can_cast_creature_as_though_flash(state, "p1"))

    def test_the_blue_spirit_combat_nontoken_etb_draw_p2_sb_232(self) -> None:
        state = _make_state("p1", "p2", phase="combat", step="declare_attackers", turn_sequence=2)
        self.assertTrue(is_combat_phase(state))
        _add_card(
            state,
            object_id="1",
            ref="spirit_1",
            oracle_id=THE_BLUE_SPIRIT_ORACLE_ID,
            printed_name=THE_BLUE_SPIRIT_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Legendary Creature — Human Rogue Ally",
        )
        _add_card(
            state,
            object_id="2",
            ref="lib_top",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Island",
            zone="library",
            owner="p1",
            type_line="Basic Land — Island",
        )
        _add_card(
            state,
            object_id="3",
            ref="nontoken_bear",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            is_token=False,
        )
        _add_card(
            state,
            object_id="4",
            ref="token_bear",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Bear Token",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
            is_token=True,
        )
        _add_card(
            state,
            object_id="5",
            ref="opp_bear",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
            is_token=False,
        )
        sink = _FakeSink(state, self.db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(THE_BLUE_SPIRIT_DRAW_OP)

        # Token entering during combat -> no draw
        tok_prep = handler.prepare(
            {
                "op": THE_BLUE_SPIRIT_DRAW_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "spirit_1",
                "entering_ref": "token_bear",
            },
            sink,
        )
        self.assertIsInstance(tok_prep.preparation_intents[0], TheBlueSpiritDrawIntent)
        _, tok_details = execute_creation_intent(sink, tok_prep.preparation_intents[0])
        self.assertFalse(tok_details["drew"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

        # Opponent nontoken creature entering during combat -> no draw
        opp_prep = handler.prepare(
            {
                "op": THE_BLUE_SPIRIT_DRAW_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "spirit_1",
                "entering_ref": "opp_bear",
            },
            sink,
        )
        _, opp_details = execute_creation_intent(sink, opp_prep.preparation_intents[0])
        self.assertFalse(opp_details["drew"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

        # Controller nontoken creature entering during main phase -> no draw
        state.phase = "main"
        state.step = "precombat_main"
        main_prep = handler.prepare(
            {
                "op": THE_BLUE_SPIRIT_DRAW_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "spirit_1",
                "entering_ref": "nontoken_bear",
            },
            sink,
        )
        _, main_details = execute_creation_intent(sink, main_prep.preparation_intents[0])
        self.assertFalse(main_details["drew"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

        # Controller nontoken creature entering during combat -> draws 1 card
        state.phase = "combat"
        state.step = "declare_blockers"
        combat_prep = handler.prepare(
            {
                "op": THE_BLUE_SPIRIT_DRAW_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "spirit_1",
                "entering_ref": "nontoken_bear",
            },
            sink,
        )
        _, combat_details = execute_creation_intent(sink, combat_prep.preparation_intents[0])
        self.assertTrue(combat_details["drew"])
        self.assertEqual(combat_details["drawn_ref"], "lib_top")
        self.assertEqual(state.players["p1"].zones["hand"], ["2"])
        self.assertEqual(state.players["p1"].zones["library"], [])

    def test_animal_attendant_mana_and_non_human_counter_p2_sb_232(self) -> None:
        state = _make_state("p1", "p2", turn_sequence=3)
        attendant = _add_card(
            state,
            object_id="10",
            ref="attendant_1",
            oracle_id=ANIMAL_ATTENDANT_ORACLE_ID,
            printed_name=ANIMAL_ATTENDANT_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature — Human Citizen",
        )
        human = _add_card(
            state,
            object_id="11",
            ref="human_1",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Elite Vanguard",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Human Soldier",
        )
        bear = _add_card(
            state,
            object_id="12",
            ref="bear_1",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Bear",
        )
        self.assertFalse(is_non_human_creature(state, human))
        self.assertTrue(is_non_human_creature(state, bear))

        sink = _FakeSink(state, self.db)
        registry = default_semantic_choice_registry()
        mana_handler = registry.handler_for_operation(ANIMAL_ATTENDANT_OP)
        spend_handler = registry.handler_for_operation(ANIMAL_ATTENDANT_SPEND_OP)

        # Interactive choice presents W/U/B/R/G
        prep = mana_handler.prepare(
            {"op": ANIMAL_ATTENDANT_OP, "p2_b5_52_version": 1, "_actor": "p1", "_source_ref": "attendant_1"},
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, MANA_COLOR_OPTIONS)

        # Rejects invalid color
        with self.assertRaises(SemanticChoiceError):
            mana_handler.complete(prep.continuation_effect, {"color": "X"}, sink)

        # Valid color adds mana, taps Animal Attendant, records rider
        completion = mana_handler.complete(prep.continuation_effect, {"color": "U"}, sink)
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], AnimalAttendantManaIntent)
        _, mana_details = execute_creation_intent(sink, completion.intents[0])
        self.assertTrue(mana_details["tapped"])
        self.assertTrue(attendant.tapped)
        self.assertEqual(mana_details["color"], "U")
        self.assertEqual(len(pending_animal_attendant_riders(state, "p1")), 1)

        # Spending on a Human creature does NOT add a +1/+1 counter and keeps rider
        human_prep = spend_handler.prepare(
            {
                "op": ANIMAL_ATTENDANT_SPEND_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "attendant_1",
                "target_ref": "human_1",
            },
            sink,
        )
        self.assertIsInstance(human_prep.preparation_intents[0], AnimalAttendantSpendIntent)
        _, human_details = execute_creation_intent(sink, human_prep.preparation_intents[0])
        self.assertFalse(human_details["counter_added"])
        self.assertEqual(human.counters.get("+1/+1", 0), 0)
        self.assertEqual(len(pending_animal_attendant_riders(state, "p1")), 1)

        # Spending on a non-Human creature adds a +1/+1 counter and consumes rider
        bear_prep = spend_handler.prepare(
            {
                "op": ANIMAL_ATTENDANT_SPEND_OP,
                "p2_b5_52_version": 1,
                "_actor": "p1",
                "_source_ref": "attendant_1",
                "target_ref": "bear_1",
            },
            sink,
        )
        _, bear_details = execute_creation_intent(sink, bear_prep.preparation_intents[0])
        self.assertTrue(bear_details["counter_added"])
        self.assertEqual(bear.counters.get("+1/+1", 0), 1)
        self.assertEqual(len(pending_animal_attendant_riders(state, "p1")), 0)


if __name__ == "__main__":
    unittest.main()
