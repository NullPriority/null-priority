"""Unit tests for P2 Stage B batch ``p2-sb-218`` (``p2-b5-38``).

Cards covered:
- Casey & Raph, Hotheads (``f20a5297-31ba-4bbd-810e-be23175a116f``)
- Donatello's Science Lesson (``cd61a01c-dfe1-4c1e-8063-7f90fcd0c452``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, GameConfig
from quorune.model import CardInstance, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.tokens_counters_02_choices import (
    CaseyRaphExileTopChoiceHandler,
    CaseyRaphHotheadsChoiceHandler,
    CaseyRaphTreasuresChoiceHandler,
    DonatelloScienceLessonChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_casey_donatello_runtime import (
    CASEY_RAPH_EXILE_TOP_OP,
    CASEY_RAPH_IMPULSE_STATS_KEY,
    CASEY_RAPH_MODE_EXILE_TOP,
    CASEY_RAPH_MODE_TREASURES,
    CASEY_RAPH_NAME,
    CASEY_RAPH_OP,
    CASEY_RAPH_ORACLE_ID,
    CASEY_RAPH_TREASURES_OP,
    DONATELLO_NAME,
    DONATELLO_OP,
    DONATELLO_ORACLE_ID,
    P2_B5_38_INTENT_TYPES,
    P2_B5_38_OPS,
    CaseyRaphExileTopIntent,
    CaseyRaphHotheadsIntent,
    CaseyRaphTreasuresIntent,
    DonatelloScienceLessonIntent,
    bind_p2_b5_38_effect,
)


class _DummySink:
    def __init__(self, state: GameState, actor: str = "p1") -> None:
        self.state = state
        self.actor = actor
        self.logged: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logged.append((actor, code, summary, dict(details)))


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=seat, in_game=True)
        for seat in seats
    }
    return GameState(
        game_id="test_p2_sb_218",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: seat for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        priority_player=seats[0],
        phase="main1",
        step="main1",
        turn_sequence=1,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000001",
    type_line: str = "Creature — Bear",
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    card.tapped = tapped
    state.cards[object_id] = card
    target_seat = owner if zone in ("library", "hand", "graveyard", "exile") else ctrl
    zlist = state.players[target_seat].zones.setdefault(zone, [])
    zlist.append(object_id)
    return card


class TestP2Sb218(unittest.TestCase):
    def test_wire_spec_hygiene_p2_sb_218(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_38.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                for eff in node["effects"]:
                    self.assertIn(eff["op"], P2_B5_38_OPS)

    def test_registry_and_creation_intents_p2_sb_218(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_38_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_38_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_db_oracle_ids_p2_sb_218(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        casey = db.lookup(CASEY_RAPH_NAME)
        donatello = db.lookup(DONATELLO_NAME)
        self.assertIsNotNone(casey)
        self.assertIsNotNone(donatello)
        self.assertEqual(casey.oracle_id, CASEY_RAPH_ORACLE_ID)
        self.assertEqual(donatello.oracle_id, DONATELLO_ORACLE_ID)

    def test_casey_raph_single_exile_mode_p2_sb_218(self) -> None:
        state = _make_state()
        top_card = _add_card(
            state,
            object_id="101",
            ref="obj_101",
            name="Lightning Bolt",
            zone="library",
            owner="p2",
            type_line="Instant",
        )
        sink = _DummySink(state, actor="p1")
        handler = CaseyRaphHotheadsChoiceHandler()
        prep = handler.prepare(
            {
                "op": CASEY_RAPH_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "casey_1",
                "modes": [CASEY_RAPH_MODE_EXILE_TOP],
                "exile_target": "p2",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        followup = prep.auto_continue.prepend_effects[0]
        self.assertEqual(followup["op"], CASEY_RAPH_EXILE_TOP_OP)
        self.assertEqual(followup["target_player"], "p2")

        exile_handler = CaseyRaphExileTopChoiceHandler()
        exile_prep = exile_handler.prepare(followup, sink)
        self.assertEqual(len(exile_prep.preparation_intents), 1)
        actor, details = execute_creation_intent(sink, exile_prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["exiled_ref"], top_card.ref)
        self.assertEqual(top_card.zone, "exile")
        riders = state.players["p2"].stats.get(CASEY_RAPH_IMPULSE_STATS_KEY)
        self.assertEqual(len(riders), 1)
        self.assertTrue(riders[0]["without_mana_cost"])
        self.assertEqual(riders[0]["until"], "next_end_step_of_target_player")

    def test_casey_raph_single_treasures_mode_p2_sb_218(self) -> None:
        state = _make_state()
        sink = _DummySink(state, actor="p1")
        handler = CaseyRaphTreasuresChoiceHandler()
        comp = handler.complete(
            {
                "op": CASEY_RAPH_TREASURES_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "casey_1",
            },
            {"target_player": "p3"},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], CaseyRaphTreasuresIntent)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["treasure_count"], 2)
        bf_oids = state.players["p3"].zones["battlefield"]
        self.assertEqual(len(bf_oids), 2)
        for oid in bf_oids:
            tok = state.cards[oid]
            self.assertEqual(tok.printed_name, "Treasure")
            self.assertEqual(tok.controller, "p3")
            self.assertFalse(tok.tapped)

    def test_casey_raph_both_modes_distinct_players_p2_sb_218(self) -> None:
        state = _make_state()
        sink = _DummySink(state, actor="p1")
        handler = CaseyRaphHotheadsChoiceHandler()

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": CASEY_RAPH_OP,
                    "p2_b5_38_version": 1,
                    "_actor": "p1",
                    "_source_ref": "casey_1",
                    "modes": [CASEY_RAPH_MODE_EXILE_TOP, CASEY_RAPH_MODE_TREASURES],
                    "exile_target": "p2",
                    "treasure_target": "p2",
                },
                sink,
            )

        prep = handler.prepare(
            {
                "op": CASEY_RAPH_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "casey_1",
                "modes": [CASEY_RAPH_MODE_EXILE_TOP, CASEY_RAPH_MODE_TREASURES],
                "exile_target": "p2",
                "treasure_target": "p3",
            },
            sink,
        )
        self.assertEqual(len(prep.auto_continue.prepend_effects), 2)
        self.assertEqual(prep.auto_continue.prepend_effects[0]["excluded_player"], "p3")
        self.assertEqual(prep.auto_continue.prepend_effects[1]["excluded_player"], "p2")

        exile_handler = CaseyRaphExileTopChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            exile_handler.complete(
                prep.auto_continue.prepend_effects[0],
                {"target_player": "p3"},
                sink,
            )

    def test_casey_raph_exile_empty_library_skips_p2_sb_218(self) -> None:
        state = _make_state()
        sink = _DummySink(state, actor="p1")
        intent = CaseyRaphExileTopIntent(
            actor="p1",
            source_ref="casey_1",
            target_player="p2",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertIsNone(details["exiled_ref"])
        self.assertEqual(details["skipped_reason"], "library_empty")

    def test_casey_raph_bind_stack_effect_p2_sb_218(self) -> None:
        state = _make_state()
        _add_card(
            state,
            object_id="201",
            ref="obj_201",
            name=CASEY_RAPH_NAME,
            zone="battlefield",
            owner="p1",
            oracle_id=CASEY_RAPH_ORACLE_ID,
            type_line="Legendary Creature — Mutant Ninja Human Turtle",
        )
        sink = _DummySink(state, actor="p1")
        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=CASEY_RAPH_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="201",
            card_object_id=None,
            context={
                "effects": [],
                "modes": [CASEY_RAPH_MODE_EXILE_TOP],
                "exile_target": "p2",
            },
        )
        bound = bind_p2_b5_38_effect(
            sink,
            item,
            {"op": CASEY_RAPH_OP, "p2_b5_38_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "obj_201")
        self.assertEqual(bound["modes"], [CASEY_RAPH_MODE_EXILE_TOP])
        self.assertEqual(bound["exile_target"], "p2")

    def test_donatello_tap_and_draw_p2_sb_218(self) -> None:
        state = _make_state()
        c1 = _add_card(state, object_id="301", ref="cr_1", name="Bear A", zone="battlefield", owner="p2")
        c2 = _add_card(state, object_id="302", ref="cr_2", name="Bear B", zone="battlefield", owner="p3")
        d1 = _add_card(state, object_id="303", ref="lib_1", name="Island", zone="library", owner="p1", type_line="Basic Land — Island")
        d2 = _add_card(state, object_id="304", ref="lib_2", name="Mountain", zone="library", owner="p2", type_line="Basic Land — Mountain")
        sink = _DummySink(state, actor="p1")

        handler = DonatelloScienceLessonChoiceHandler()
        prep = handler.prepare(
            {
                "op": DONATELLO_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "don_1",
                "creature_refs": ["cr_1", "cr_2"],
                "target_players": ["p1", "p2"],
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.preparation_intents[0], DonatelloScienceLessonIntent)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(details["fizzled"])
        self.assertTrue(c1.tapped)
        self.assertTrue(c2.tapped)
        self.assertEqual(d1.zone, "hand")
        self.assertEqual(d2.zone, "hand")
        self.assertEqual(details["drawn_by"], {"p1": "lib_1", "p2": "lib_2"})

    def test_donatello_zero_targets_and_fizzle_p2_sb_218(self) -> None:
        state = _make_state()
        sink = _DummySink(state, actor="p1")
        zero_intent = DonatelloScienceLessonIntent(
            actor="p1",
            source_ref="don_1",
            creature_refs=(),
            target_players=(),
            turn_sequence=1,
        )
        _, z_details = execute_creation_intent(sink, zero_intent)
        self.assertFalse(z_details["fizzled"])

        fizzle_intent = DonatelloScienceLessonIntent(
            actor="p1",
            source_ref="don_1",
            creature_refs=("missing_creature",),
            target_players=(),
            turn_sequence=1,
        )
        _, f_details = execute_creation_intent(sink, fizzle_intent)
        self.assertTrue(f_details["fizzled"])

    def test_donatello_request_and_validation_p2_sb_218(self) -> None:
        state = _make_state()
        _add_card(state, object_id="401", ref="cr_1", name="Bear A", zone="battlefield", owner="p2")
        sink = _DummySink(state, actor="p1")
        handler = DonatelloScienceLessonChoiceHandler()
        prep = handler.prepare(
            {
                "op": DONATELLO_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "don_1",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {"op": DONATELLO_OP, "p2_b5_38_version": 1, "_actor": "p1", "_source_ref": "don_1"},
                {"creature_refs": ["cr_1", "cr_1"], "target_players": []},
                sink,
            )

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {"op": DONATELLO_OP, "p2_b5_38_version": 1, "_actor": "p1", "_source_ref": "don_1"},
                {"creature_refs": [], "target_players": ["p1", "p2", "p3"]},
                sink,
            )

    def test_casey_raph_prepare_request_p2_sb_218(self) -> None:
        state = _make_state()
        sink = _DummySink(state, actor="p1")
        handler = CaseyRaphHotheadsChoiceHandler()
        prep = handler.prepare(
            {
                "op": CASEY_RAPH_OP,
                "p2_b5_38_version": 1,
                "_actor": "p1",
                "_source_ref": "casey_1",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(
            prep.request.choice.legal_values,
            (CASEY_RAPH_MODE_EXILE_TOP, CASEY_RAPH_MODE_TREASURES),
        )

    def test_engine_create_smoke_p2_sb_218(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        d1 = DeckDefinition(
            name="P1",
            entries=[
                DeckEntry(CASEY_RAPH_NAME, 1, "commander"),
                DeckEntry("Mountain", 99, "mainboard"),
            ],
            commanders=[CASEY_RAPH_NAME],
        )
        d2 = DeckDefinition(
            name="P2",
            entries=[
                DeckEntry(CASEY_RAPH_NAME, 1, "commander"),
                DeckEntry("Mountain", 99, "mainboard"),
            ],
            commanders=[CASEY_RAPH_NAME],
        )
        engine = CommanderEngine.create(
            db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=42),
        )
        self.assertIsNotNone(engine.card_db)


if __name__ == "__main__":
    unittest.main()
