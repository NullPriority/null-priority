"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-119`` (``p2-b3-59``).

Covers 2 cards:
1. Stitch in Time (``59b2a90e-542f-4fb0-b290-ac79dc2892a4``, GPT)
   - ``Flip a coin. If you win the flip, take an extra turn after this one.``
2. Collision of Realms (``40cbf2c0-041a-44df-a775-580012caab67``, NEC)
   - ``Each player shuffles all creatures they own into their library. Each
     player who shuffled a nontoken creature into their library this way
     reveals cards from the top of their library until they reveal a creature
     card, then puts that card onto the battlefield and the rest on the bottom
     of their library in a random order.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.p2_draw_library_09_runtime import (
    COLLISION_OF_REALMS_CAPABILITY,
    COLLISION_OF_REALMS_EVENT,
    COLLISION_OF_REALMS_NAME,
    COLLISION_OF_REALMS_OP,
    COLLISION_OF_REALMS_ORACLE_ID,
    P2_B3_59_OPS,
    STITCH_IN_TIME_CAPABILITY,
    STITCH_IN_TIME_EVENT,
    STITCH_IN_TIME_NAME,
    STITCH_IN_TIME_OP,
    STITCH_IN_TIME_ORACLE_ID,
    CollisionOfRealmsIntent,
    StitchInTimeIntent,
    bind_p2_b3_59_effect,
    execute_p2_b3_59_intent,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_59.json"

_GRIZZLY_BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_ISAMARU_ORACLE_ID = "cfb756dd-6fe1-430a-8f04-8b10cac62a86"
_PLAINS_ORACLE_ID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_ISLAND_ORACLE_ID = "b2c6aa39-2d2a-459c-a555-fb48ba993373"
_MOUNTAIN_ORACLE_ID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"


def _cloned_registry_with_sb119_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (STITCH_IN_TIME_CAPABILITY, COLLISION_OF_REALMS_CAPABILITY):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 2,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB119 Test",
        (DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)),
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )
    engine.capabilities = _cloned_registry_with_sb119_trusted()
    if engine.semantics is None:
        engine.semantics = SemanticRegistry()
    return engine


def _put_card_in_zone(
    engine: CommanderEngine,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    ref: str,
    name: str,
    type_line: str,
    oracle_id: str,
    is_token: bool = False,
    power: str | None = None,
    toughness: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    oid = f"obj_{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        is_token=is_token,
        annotations={
            "type_line": type_line,
            "is_token": is_token,
            **({"power": power} if power is not None else {}),
            **({"toughness": toughness} if toughness is not None else {}),
        },
    )
    engine.state.cards[oid] = card
    target_seat = ctrl if zone == "battlefield" else owner
    engine.state.players[target_seat].zones[zone].append(oid)
    return card


class TestP2SB119(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_handlers_registered_p2_sb_119(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-59-stitch-in-time", "p2-b3-59-collision-of-realms"},
        )

        loaded = load_p2_wire_spec_handlers()
        loaded_face_names = set()
        for handler in loaded:
            loaded_face_names.update(getattr(handler, "face_names", ()))
        self.assertIn(STITCH_IN_TIME_NAME, loaded_face_names)
        self.assertIn(COLLISION_OF_REALMS_NAME, loaded_face_names)

        registry = default_semantic_choice_registry()
        stitch_handler = registry.handler_for_operation(STITCH_IN_TIME_OP)
        collision_handler = registry.handler_for_operation(COLLISION_OF_REALMS_OP)
        self.assertIsNotNone(stitch_handler)
        self.assertIsNotNone(collision_handler)
        self.assertEqual(P2_B3_59_OPS, frozenset({STITCH_IN_TIME_OP, COLLISION_OF_REALMS_OP}))

        # Verify database oracle IDs match constants
        self.assertEqual(self.db.lookup(STITCH_IN_TIME_NAME).oracle_id, STITCH_IN_TIME_ORACLE_ID)
        self.assertEqual(
            self.db.lookup(COLLISION_OF_REALMS_NAME).oracle_id, COLLISION_OF_REALMS_ORACLE_ID
        )

    def test_bind_and_choice_auto_continue_p2_sb_119(self) -> None:
        engine = _build_engine(self.db, seed=2)
        registry = default_semantic_choice_registry()

        for op, intent_cls in (
            (STITCH_IN_TIME_OP, StitchInTimeIntent),
            (COLLISION_OF_REALMS_OP, CollisionOfRealmsIntent),
        ):
            item = StackItem(
                ref=f"stk_{op}",
                stack_id=1,
                label=op,
                kind="spell",
                controller="A",
            )
            bound = bind_p2_b3_59_effect(
                engine,
                item,
                {"op": op, "p2_b3_59_version": 1, "player": "$controller"},
            )
            self.assertIsNotNone(bound)
            self.assertEqual(bound["_actor"], "A")
            self.assertEqual(bound["_source_ref"], f"stk_{op}")

            handler = registry.handler_for_operation(op)
            prep = handler.prepare(bound, None)
            self.assertIsInstance(prep, SemanticChoicePreparation)
            self.assertIsNone(prep.request)
            self.assertIsInstance(prep.auto_continue, AutoContinue)
            self.assertEqual(len(prep.preparation_intents), 1)
            self.assertIsInstance(prep.preparation_intents[0], intent_cls)
            with self.assertRaises(SemanticChoiceError):
                handler.complete(None, {}, None)

    def test_stitch_in_time_win_schedules_extra_turn_p2_sb_119(self) -> None:
        # Seed 2 deterministically wins flip 1 for seat "A"
        engine = _build_engine(self.db, seed=2)
        self.assertEqual(len(engine.state.extra_turns), 0)

        actor, result = execute_p2_b3_59_intent(
            engine,
            StitchInTimeIntent(actor="A", source_ref="stk_stitch_win"),
        )
        self.assertEqual(actor, "A")
        self.assertTrue(result["won"])
        self.assertTrue(result["extra_turn_scheduled"])
        self.assertEqual(result["flip_seq"], 1)
        self.assertEqual(len(engine.state.extra_turns), 1)
        self.assertEqual(engine.state.extra_turns[0].player, "A")
        self.assertTrue(engine.state.extra_turns[0].extra)
        self.assertTrue(
            any(
                ann.get("kind") == "coin_flip" and ann.get("won") is True and ann.get("controller") == "A"
                for ann in engine.state.annotations
            )
        )
        self.assertTrue(any(ev.code == STITCH_IN_TIME_EVENT for ev in engine.state.events))

    def test_stitch_in_time_lose_no_extra_turn_p2_sb_119(self) -> None:
        # Seed 1 deterministically loses flip 1 for seat "A"
        engine = _build_engine(self.db, seed=1)
        self.assertEqual(len(engine.state.extra_turns), 0)

        actor, result = execute_p2_b3_59_intent(
            engine,
            StitchInTimeIntent(actor="A", source_ref="stk_stitch_lose"),
        )
        self.assertEqual(actor, "A")
        self.assertFalse(result["won"])
        self.assertFalse(result["extra_turn_scheduled"])
        self.assertEqual(result["flip_seq"], 1)
        self.assertEqual(len(engine.state.extra_turns), 0)
        self.assertTrue(
            any(
                ann.get("kind") == "coin_flip" and ann.get("won") is False and ann.get("controller") == "A"
                for ann in engine.state.annotations
            )
        )

    def test_collision_of_realms_shuffles_by_owner_and_reveals_nontoken_only_p2_sb_119(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"), seed=42)

        # Keep small controlled libraries so reveal outcomes are exact and verifiable.
        engine.state.players["A"].zones["library"].clear()
        engine.state.players["B"].zones["library"].clear()

        # Player A library: 3 lands only — A's shuffled creature will be the only creature in A's library.
        for i in range(3):
            _put_card_in_zone(
                engine,
                "A",
                "library",
                ref=f"a_land_{i}",
                name="Mountain",
                type_line="Basic Land — Mountain",
                oracle_id=_MOUNTAIN_ORACLE_ID,
            )

        # Player B library: 3 lands only — B only owns a TOKEN creature so B must NOT reveal!
        for i in range(3):
            _put_card_in_zone(
                engine,
                "B",
                "library",
                ref=f"b_land_{i}",
                name="Island",
                type_line="Basic Land — Island",
                oracle_id=_ISLAND_ORACLE_ID,
            )

        # A owns a nontoken Grizzly Bears that is currently controlled by B (stolen)!
        # Collision of Realms shuffles creatures each player OWNS, so A must shuffle it into A's library.
        a_bear = _put_card_in_zone(
            engine,
            "A",
            "battlefield",
            controller="B",
            ref="a_bear_stolen",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            oracle_id=_GRIZZLY_BEARS_ORACLE_ID,
            power="2",
            toughness="2",
        )

        # B owns only a token creature on B's battlefield.
        b_token = _put_card_in_zone(
            engine,
            "B",
            "battlefield",
            controller="B",
            ref="b_token_only",
            name="Soldier",
            type_line="Token Creature — Soldier",
            oracle_id=_ISAMARU_ORACLE_ID,
            is_token=True,
            power="1",
            toughness="1",
        )

        # Sanity: A's stolen bear is on B's battlefield before resolution
        self.assertIn(a_bear.object_id, engine.state.players["B"].zones["battlefield"])
        self.assertIn(b_token.object_id, engine.state.players["B"].zones["battlefield"])

        actor, result = execute_p2_b3_59_intent(
            engine,
            CollisionOfRealmsIntent(actor="A", source_ref="stk_collision"),
        )
        self.assertEqual(actor, "A")
        players_map = {row["seat"]: row for row in result["players"]}

        # Player A shuffled a nontoken creature (the stolen bear) into A's library,
        # so A revealed until hitting it and put it onto A's battlefield.
        self.assertTrue(players_map["A"]["shuffled_nontoken"])
        self.assertEqual(players_map["A"]["shuffled_creatures"], 1)
        self.assertEqual(players_map["A"]["put_onto_battlefield_ref"], "a_bear_stolen")
        self.assertIn(a_bear.object_id, engine.state.players["A"].zones["battlefield"])
        self.assertNotIn(a_bear.object_id, engine.state.players["B"].zones["battlefield"])
        self.assertEqual(len(engine.state.players["A"].zones["library"]), 3)

        # Player B only had a token creature, so B did NOT shuffle a nontoken creature
        # and did NOT reveal cards from their library.
        self.assertFalse(players_map["B"]["shuffled_nontoken"])
        self.assertEqual(players_map["B"]["shuffled_creatures"], 1)
        self.assertEqual(players_map["B"]["revealed_count"], 0)
        self.assertIsNone(players_map["B"]["put_onto_battlefield_ref"])
        self.assertNotIn(b_token.object_id, engine.state.players["B"].zones["battlefield"])
        self.assertNotIn(b_token.object_id, engine.state.players["B"].zones["library"])
        self.assertEqual(len(engine.state.players["B"].zones["library"]), 3)

        self.assertTrue(any(ev.code == COLLISION_OF_REALMS_EVENT for ev in engine.state.events))

    def test_collision_of_realms_non_creature_player_shuffles_without_reveal_p2_sb_119(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"), seed=99)
        engine.state.players["A"].zones["library"].clear()
        engine.state.players["B"].zones["library"].clear()

        for i in range(4):
            _put_card_in_zone(
                engine,
                "A",
                "library",
                ref=f"a_plains_{i}",
                name="Plains",
                type_line="Basic Land — Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )
            _put_card_in_zone(
                engine,
                "B",
                "library",
                ref=f"b_plains_{i}",
                name="Plains",
                type_line="Basic Land — Plains",
                oracle_id=_PLAINS_ORACLE_ID,
            )

        _, result = execute_p2_b3_59_intent(
            engine,
            CollisionOfRealmsIntent(actor="A", source_ref="stk_collision_empty"),
        )
        for row in result["players"]:
            self.assertFalse(row["shuffled_nontoken"])
            self.assertEqual(row["shuffled_creatures"], 0)
            self.assertEqual(row["revealed_count"], 0)
            self.assertIsNone(row["put_onto_battlefield_ref"])
            self.assertEqual(row["bottom_count"], 0)


if __name__ == "__main__":
    unittest.main()
