"""Unit tests for P2 Stage B batch ``p2-sb-207`` (``p2-b5-27``).

Cards covered:
1. Doomsday (``721eb5a2-d7cf-4db0-8013-ef3f596c52a5``)
2. Doorman (``01ea2130-e212-4532-b68b-2f940d53ef6e``)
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
from quorune.semantic_runtime.draw_library_doomsday_doorman_runtime import (
    DOOMSDAY_CHOOSE_COUNT,
    DOOMSDAY_NAME,
    DOOMSDAY_OP,
    DOOMSDAY_ORACLE_ID,
    DOORMAN_ANNOTATION,
    DOORMAN_NAME,
    DOORMAN_OP,
    DOORMAN_ORACLE_ID,
    DOORMAN_STATS_KEY,
    P2_B5_27_INTENT_TYPES,
    P2_B5_27_OPS,
    DoomsdayIntent,
    DoormanIntent,
    bind_p2_b5_27_effect,
    can_block_with_doorman_restrictions,
    half_life_rounded_up,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_27.json"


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


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), *, turn_seq: int = 1) -> GameState:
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
        }
        players[seat] = p
    return GameState(
        game_id="test-p2-sb-207",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        turn_sequence=turn_seq,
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
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    state.cards[str(object_id)] = card
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(str(object_id))
    return card


class TestP2Sb207(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_207(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)
                rec = self.db.lookup(handler["card_name"])
                self.assertIn(mat, rec.oracle_text)

        self.assertEqual(self.db.lookup(DOOMSDAY_NAME).oracle_id, DOOMSDAY_ORACLE_ID)
        self.assertEqual(self.db.lookup(DOORMAN_NAME).oracle_id, DOORMAN_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in P2_B5_27_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_27_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_doomsday_search_order_exile_and_life_loss_p2_sb_207(self) -> None:
        state = _make_state()
        state.players["p1"].life = 39  # half rounded up = 20 -> 19
        sink = _FakeSink(state, self.db)

        # Put 4 cards in library and 3 in graveyard (total 7 -> choose 5, exile 2)
        lib_refs = []
        for i in range(1, 5):
            c = _add_card(
                state,
                object_id=f"lib-{i}",
                ref=f"ref_lib_{i}",
                oracle_id=DOOMSDAY_ORACLE_ID,
                name="Swamp",
                zone="library",
                owner="p1",
            )
            lib_refs.append(c.ref)
        gy_refs = []
        for i in range(1, 4):
            c = _add_card(
                state,
                object_id=f"gy-{i}",
                ref=f"ref_gy_{i}",
                oracle_id=DOOMSDAY_ORACLE_ID,
                name="Mountain",
                zone="graveyard",
                owner="p1",
            )
            gy_refs.append(c.ref)

        source = _add_card(
            state,
            object_id="doomsday-1",
            ref="ref_doomsday_1",
            oracle_id=DOOMSDAY_ORACLE_ID,
            name=DOOMSDAY_NAME,
            zone="stack",
            owner="p1",
        )
        item = StackItem(
            ref="stack_doomsday_1",
            stack_id="1",
            label=DOOMSDAY_NAME,
            kind="spell",
            controller="p1",
            source_object_id=source.object_id,
            context={"effects": [{"op": DOOMSDAY_OP, "p2_b5_27_version": 1, "choose_count": DOOMSDAY_CHOOSE_COUNT}]},
        )
        bound = bind_p2_b5_27_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None

        handler = default_semantic_choice_registry().handler_for_operation(DOOMSDAY_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 5)
        self.assertEqual(prep.request.choice.maximum, 5)
        self.assertEqual(len(prep.request.choice.legal_refs), 7)

        # Reject wrong count and duplicate
        with self.assertRaises(SemanticChoiceError):
            handler.complete(bound, {"chosen_refs": lib_refs[:4]}, sink)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(bound, {"chosen_refs": [lib_refs[0], lib_refs[0], lib_refs[1], gy_refs[0], gy_refs[1]]}, sink)

        # Valid pile: custom top-to-bottom order mixing graveyard and library
        chosen = [gy_refs[2], lib_refs[3], gy_refs[0], lib_refs[0], lib_refs[2]]
        comp = handler.complete(bound, {"chosen_refs": chosen}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], DoomsdayIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["chosen_refs"], chosen)
        self.assertEqual(len(details["exiled_refs"]), 2)
        self.assertEqual(set(details["exiled_refs"]), {lib_refs[1], gy_refs[1]})
        self.assertEqual(state.players["p1"].zones["graveyard"], [])
        self.assertEqual(
            [state.cards[oid].ref for oid in state.players["p1"].zones["library"]],
            chosen,
        )
        self.assertEqual(len(state.players["p1"].zones["exile"]), 2)
        self.assertEqual(state.players["p1"].life, 19)
        self.assertEqual(details["life_lost"], 20)

    def test_doomsday_fewer_than_five_and_empty_pool_p2_sb_207(self) -> None:
        self.assertEqual(half_life_rounded_up(40), 20)
        self.assertEqual(half_life_rounded_up(39), 20)
        self.assertEqual(half_life_rounded_up(1), 1)
        self.assertEqual(half_life_rounded_up(0), 0)
        self.assertEqual(half_life_rounded_up(-5), 0)

        state = _make_state()
        state.players["p1"].life = 1
        sink = _FakeSink(state, self.db)
        handler = default_semantic_choice_registry().handler_for_operation(DOOMSDAY_OP)

        # Empty library & graveyard -> auto-continue, still lose half life rounded up (1 -> 0)
        effect = {
            "op": DOOMSDAY_OP,
            "p2_b5_27_version": 1,
            "controller": "p1",
            "source_ref": "ref_doomsday_empty",
            "turn_sequence": 1,
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["chosen_refs"], [])
        self.assertEqual(details["exiled_refs"], [])
        self.assertEqual(state.players["p1"].life, 0)

    def test_doorman_blocking_restriction_p2_sb_207(self) -> None:
        state = _make_state(turn_seq=3)
        sink = _FakeSink(state, self.db)

        attacker = _add_card(
            state,
            object_id="atk-1",
            ref="ref_atk_1",
            oracle_id=DOORMAN_ORACLE_ID,
            name="Grizzly Bears",  # 2/2
            zone="battlefield",
            owner="p1",
        )
        small_blocker = _add_card(
            state,
            object_id="blk-small",
            ref="ref_blk_small",
            oracle_id=DOORMAN_ORACLE_ID,
            name="Grizzly Bears",  # 2/2 (power <= 2)
            zone="battlefield",
            owner="p2",
        )
        wall_blocker = _add_card(
            state,
            object_id="blk-wall",
            ref="ref_blk_wall",
            oracle_id=DOORMAN_ORACLE_ID,
            name="Wall of Omens",  # 0/4 Wall
            zone="battlefield",
            owner="p2",
        )
        big_blocker = _add_card(
            state,
            object_id="blk-big",
            ref="ref_blk_big",
            oracle_id=DOORMAN_ORACLE_ID,
            name="Hill Giant",  # 3/3 (power > 2, not a Wall)
            zone="battlefield",
            owner="p2",
        )
        source = _add_card(
            state,
            object_id="doorman-1",
            ref="ref_doorman_1",
            oracle_id=DOORMAN_ORACLE_ID,
            name=DOORMAN_NAME,
            zone="battlefield",
            owner="p1",
        )

        # Before activation, all blockers are allowed.
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, small_blocker.ref))
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, wall_blocker.ref))
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, big_blocker.ref))

        item = StackItem(
            ref="stack_doorman_1",
            stack_id="2",
            label=DOORMAN_NAME,
            kind="activated",
            controller="p1",
            source_object_id=source.object_id,
            context={"effects": [{"op": DOORMAN_OP, "p2_b5_27_version": 1}]},
        )
        bound = bind_p2_b5_27_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        assert bound is not None

        handler = default_semantic_choice_registry().handler_for_operation(DOORMAN_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertIn(attacker.ref, prep.request.choice.legal_refs)

        comp = handler.complete(bound, {"target_ref": attacker.ref}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], DoormanIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(len(state.players["p1"].stats[DOORMAN_STATS_KEY]), 1)
        self.assertEqual(state.annotations[-1]["kind"], DOORMAN_ANNOTATION)

        # After resolution: power <= 2 and Walls are forbidden; 3/3 non-Wall can block.
        self.assertFalse(can_block_with_doorman_restrictions(sink, attacker.ref, small_blocker.ref))
        self.assertFalse(can_block_with_doorman_restrictions(sink, attacker.ref, wall_blocker.ref))
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, big_blocker.ref))

        # On a subsequent turn, the end-of-turn restriction expires.
        state.turn_sequence = 4
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, small_blocker.ref))
        self.assertTrue(can_block_with_doorman_restrictions(sink, attacker.ref, wall_blocker.ref))

    def test_doorman_fizzle_when_target_gone_p2_sb_207(self) -> None:
        state = _make_state(turn_seq=1)
        sink = _FakeSink(state, self.db)
        intent = DoormanIntent(
            source_ref="ref_doorman_1",
            controller="p1",
            target_ref="ref_missing_creature",
            turn_sequence=1,
        )
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["fizzled"])
        self.assertEqual(state.annotations, [])


if __name__ == "__main__":
    unittest.main()
