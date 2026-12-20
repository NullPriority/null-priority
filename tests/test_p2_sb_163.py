"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-163`` (``p2-b4-43``).

Covers 2 cards:
1. Reverse the Sands (``b353f0ab-266c-4448-b93b-fafb68b03765``)
   - ``Redistribute any number of players' life totals. (Each of those players
     gets one life total back.)``
2. Whims of the Fates (``7d359434-eb1b-478e-a745-10e2c564d89f``)
   - ``Starting with you, each player separates all permanents they control
     into three piles. Then each player chooses one of their piles at random
     and sacrifices those permanents. (Piles can be empty.)``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    DecisionMapChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.p2_damage_removal_12_choices import (
    ReverseTheSandsChoiceHandler,
    WhimsOfTheFatesChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_02_runtime import (
    P2_B4_43_INTENT_TYPES,
    P2_B4_43_OPS,
    REVERSE_THE_SANDS_CAPABILITY,
    REVERSE_THE_SANDS_EVENT,
    REVERSE_THE_SANDS_HANDLER_ID,
    REVERSE_THE_SANDS_NAME,
    REVERSE_THE_SANDS_OP,
    REVERSE_THE_SANDS_ORACLE_ID,
    REVERSE_THE_SANDS_STATS_KEY,
    WHIMS_OF_THE_FATES_CAPABILITY,
    WHIMS_OF_THE_FATES_EVENT,
    WHIMS_OF_THE_FATES_HANDLER_ID,
    WHIMS_OF_THE_FATES_NAME,
    WHIMS_OF_THE_FATES_OP,
    WHIMS_OF_THE_FATES_ORACLE_ID,
    WHIMS_OF_THE_FATES_STATS_KEY,
    ReverseTheSandsIntent,
    WhimsOfTheFatesIntent,
    bind_p2_b4_43_effect,
    choose_random_pile_index,
    resolve_whims_player_order,
)


def _make_deck(name: str, commander: str, basic: str) -> DeckDefinition:
    return DeckDefinition(
        name=name,
        entries=[
            DeckEntry(commander, 1, "commander"),
            DeckEntry(basic, 99, "mainboard"),
        ],
        commanders=[commander],
    )


def _create_engine(seed: int = 42, *, player_count: int = 3) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    decks = {
        "p1": _make_deck("D1", "Isamaru, Hound of Konda", "Plains"),
        "p2": _make_deck("D2", "Isamaru, Hound of Konda", "Mountain"),
    }
    if player_count >= 3:
        decks["p3"] = _make_deck("D3", "Isamaru, Hound of Konda", "Forest")
    return CommanderEngine.create(
        db,
        decks,
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _battlefield_cards_for(engine: CommanderEngine, seat: str, count: int) -> list[CardInstance]:
    pstate = engine.state.players[seat]
    lib = list(pstate.zones.get("library", ()))
    moved: list[CardInstance] = []
    for oid in lib[:count]:
        engine.move_card(oid, "battlefield", controller=seat)
        moved.append(engine.state.cards[oid])
    return moved


def _make_context(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(state=engine.state, actor=actor)


def _event_kinds(engine: CommanderEngine) -> list[str]:
    kinds: list[str] = []
    for ev in engine.state.events:
        if isinstance(ev, dict):
            k = ev.get("kind") or ev.get("event_kind")
        else:
            k = getattr(ev, "kind", None) or getattr(ev, "event_kind", None)
        if k:
            kinds.append(str(k))
    return kinds


class TestP2Sb163WireAndRegistration_p2_sb_163(unittest.TestCase):
    def test_wire_spec_schema_and_no_forbidden_keys_p2_sb_163(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_43.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                exact_mat = node["match"]["exact_material"]
                self.assertNotIn("(", exact_mat)
                self.assertNotIn(")", exact_mat)
        loaded = load_p2_wire_spec_handlers()
        face_names = {face for h in loaded for face in h.face_names}
        self.assertIn(REVERSE_THE_SANDS_NAME, face_names)
        self.assertIn(WHIMS_OF_THE_FATES_NAME, face_names)

    def test_pinned_db_oracle_ids_match_p2_sb_163(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rev = db.lookup(REVERSE_THE_SANDS_NAME)
        whims = db.lookup(WHIMS_OF_THE_FATES_NAME)
        self.assertEqual(rev.oracle_id, REVERSE_THE_SANDS_ORACLE_ID)
        self.assertEqual(whims.oracle_id, WHIMS_OF_THE_FATES_ORACLE_ID)

    def test_registry_and_creation_execution_wiring_p2_sb_163(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(REVERSE_THE_SANDS_OP))
        self.assertIsNotNone(registry.handler_for_operation(WHIMS_OF_THE_FATES_OP))
        self.assertEqual(
            registry.handler_for_operation(REVERSE_THE_SANDS_OP).handler_id,
            REVERSE_THE_SANDS_HANDLER_ID,
        )
        self.assertEqual(
            registry.handler_for_operation(WHIMS_OF_THE_FATES_OP).handler_id,
            WHIMS_OF_THE_FATES_HANDLER_ID,
        )
        for cls in P2_B4_43_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)
        self.assertEqual(
            P2_B4_43_OPS,
            frozenset({REVERSE_THE_SANDS_OP, WHIMS_OF_THE_FATES_OP}),
        )

    def test_stack_effect_binding_p2_sb_163(self) -> None:
        engine = _create_engine()
        item = StackItem(
            stack_id="1",
            ref="stack:1",
            kind="spell",
            controller="p1",
            label=REVERSE_THE_SANDS_NAME,
            card_object_id="card_1",
            source_object_id="card_1",
            context={
                "effects": [
                    {
                        "op": REVERSE_THE_SANDS_OP,
                        "p2_b4_43_version": 1,
                        "player": "$controller",
                    }
                ]
            },
        )
        bound = bind_p2_b4_43_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["_source_object_id"], "card_1")
        self.assertEqual(bound["_stack_id"], "1")


class TestReverseTheSands_p2_sb_163(unittest.TestCase):
    def test_three_player_cyclic_redistribution_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=3)
        engine.state.players["p1"].life = 40
        engine.state.players["p2"].life = 25
        engine.state.players["p3"].life = 10

        handler = ReverseTheSandsChoiceHandler()
        effect = {
            "op": REVERSE_THE_SANDS_OP,
            "p2_b4_43_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:rev",
            "assignments": {"p1": 10, "p2": 40, "p3": 25},
        }
        prep = handler.prepare(effect, _make_context(engine, "p1"))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, record = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(engine.state.players["p1"].life, 10)
        self.assertEqual(engine.state.players["p2"].life, 40)
        self.assertEqual(engine.state.players["p3"].life, 25)
        self.assertTrue(record["redistributed"])
        self.assertIn(REVERSE_THE_SANDS_EVENT, _event_kinds(engine))
        stats = engine.state.players["p1"].stats[REVERSE_THE_SANDS_STATS_KEY]
        self.assertEqual(len(stats), 1)
        by_seat = {row["seat"]: row for row in stats[0]["changes"]}
        self.assertEqual(by_seat["p1"]["life_lost"], 30)
        self.assertEqual(by_seat["p2"]["life_gained"], 15)
        self.assertEqual(by_seat["p3"]["life_gained"], 15)

    def test_two_player_swap_by_source_seat_interactive_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=2)
        engine.state.players["p1"].life = 7
        engine.state.players["p2"].life = 38

        handler = ReverseTheSandsChoiceHandler()
        effect = {
            "op": REVERSE_THE_SANDS_OP,
            "p2_b4_43_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:rev",
        }
        prep = handler.prepare(effect, _make_context(engine, "p1"))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, DecisionMapChoice)
        comp = handler.complete(
            prep.continuation_effect,
            {"assignments": {"p1": "p2", "p2": "p1"}},
            _make_context(engine, "p1"),
        )
        execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(engine.state.players["p1"].life, 38)
        self.assertEqual(engine.state.players["p2"].life, 7)

    def test_rejects_non_permutation_and_out_of_game_player_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=3)
        engine.state.players["p1"].life = 40
        engine.state.players["p2"].life = 20
        engine.state.players["p3"].life = 10

        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                engine,
                ReverseTheSandsIntent(
                    actor="p1",
                    assignments=(("p1", 40), ("p2", 40)),
                    source_ref="obj:rev",
                ),
            )

        engine.state.players["p3"].in_game = False
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                engine,
                ReverseTheSandsIntent(
                    actor="p1",
                    assignments=(("p1", 10), ("p3", 40)),
                    source_ref="obj:rev",
                ),
            )

    def test_auto_continues_when_fewer_than_two_in_game_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=2)
        engine.state.players["p2"].in_game = False
        handler = ReverseTheSandsChoiceHandler()
        prep = handler.prepare(
            {
                "op": REVERSE_THE_SANDS_OP,
                "p2_b4_43_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:rev",
            },
            _make_context(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "fewer_than_two_players_in_game")


class TestWhimsOfTheFates_p2_sb_163(unittest.TestCase):
    def test_apnap_order_starting_with_controller_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=3)
        order = resolve_whims_player_order(engine, "p2")
        self.assertEqual(order[0], "p2")
        self.assertEqual(len(order), 3)
        self.assertEqual(set(order), {"p1", "p2", "p3"})

    def test_three_piles_simultaneous_sacrifice_with_empty_piles_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=2)
        p1_cards = _battlefield_cards_for(engine, "p1", 3)
        p2_cards = _battlefield_cards_for(engine, "p2", 2)

        handler = WhimsOfTheFatesChoiceHandler()
        effect = {
            "op": WHIMS_OF_THE_FATES_OP,
            "p2_b4_43_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:whims",
            "piles_by_player": {
                "p1": [
                    [p1_cards[0].object_id, p1_cards[1].object_id],
                    [p1_cards[2].object_id],
                    [],
                ],
                "p2": [
                    [],
                    [p2_cards[0].object_id, p2_cards[1].object_id],
                    [],
                ],
            },
            "chosen_pile_indices": {"p1": 0, "p2": 1},
        }
        prep = handler.prepare(effect, _make_context(engine, "p1"))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, record = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(record["sacrificed_count"], 4)
        self.assertIn(WHIMS_OF_THE_FATES_EVENT, _event_kinds(engine))
        self.assertEqual(
            len(engine.state.players["p1"].stats[WHIMS_OF_THE_FATES_STATS_KEY]),
            1,
        )

        # Sacrificed permanents moved to owners' graveyards; unchosen stayed on battlefield.
        self.assertEqual(engine.state.cards[p1_cards[0].object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[p1_cards[1].object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[p1_cards[2].object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[p2_cards[0].object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[p2_cards[1].object_id].zone, "graveyard")

    def test_deterministic_random_pile_selection_p2_sb_163(self) -> None:
        engine = _create_engine(seed=12345, player_count=2)
        first = choose_random_pile_index(engine, "p1", turn_sequence=4, seed_hint="s1")
        second = choose_random_pile_index(engine, "p1", turn_sequence=4, seed_hint="s1")
        self.assertEqual(first, second)
        self.assertIn(first, (0, 1, 2))

    def test_validation_rejects_bad_piles_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=2)
        p1_cards = _battlefield_cards_for(engine, "p1", 2)
        p2_cards = _battlefield_cards_for(engine, "p2", 1)
        handler = WhimsOfTheFatesChoiceHandler()

        # Missing permanent
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
                    "_actor": "p1",
                    "_source_ref": "obj:whims",
                    "piles_by_player": {
                        "p1": [[p1_cards[0].object_id], [], []],
                        "p2": [[p2_cards[0].object_id], [], []],
                    },
                },
                _make_context(engine, "p1"),
            )

        # Duplicate permanent across piles
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
                    "_actor": "p1",
                    "_source_ref": "obj:whims",
                    "piles_by_player": {
                        "p1": [
                            [p1_cards[0].object_id, p1_cards[1].object_id],
                            [p1_cards[0].object_id],
                            [],
                        ],
                        "p2": [[p2_cards[0].object_id], [], []],
                    },
                },
                _make_context(engine, "p1"),
            )

        # Wrong pile count (2 instead of 3)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
                    "_actor": "p1",
                    "_source_ref": "obj:whims",
                    "piles_by_player": {
                        "p1": [[p1_cards[0].object_id], [p1_cards[1].object_id]],
                        "p2": [[p2_cards[0].object_id], [], []],
                    },
                },
                _make_context(engine, "p1"),
            )

        # Foreign permanent in p1's pile
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
                    "_actor": "p1",
                    "_source_ref": "obj:whims",
                    "piles_by_player": {
                        "p1": [
                            [p1_cards[0].object_id, p1_cards[1].object_id],
                            [p2_cards[0].object_id],
                            [],
                        ],
                        "p2": [[p2_cards[0].object_id], [], []],
                    },
                },
                _make_context(engine, "p1"),
            )

    def test_interactive_single_seat_map_and_empty_board_p2_sb_163(self) -> None:
        engine = _create_engine(player_count=2)
        handler = WhimsOfTheFatesChoiceHandler()

        # Empty board auto-continues.
        empty_prep = handler.prepare(
            {
                "op": WHIMS_OF_THE_FATES_OP,
                "p2_b4_43_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:whims",
            },
            _make_context(engine, "p1"),
        )
        self.assertIsNone(empty_prep.request)
        self.assertEqual(empty_prep.auto_continue.reason, "no_permanents_on_battlefield")

        # Single player with permanents prompts DecisionMapChoice and accepts pile labels.
        p1_cards = _battlefield_cards_for(engine, "p1", 2)
        prep = handler.prepare(
            {
                "op": WHIMS_OF_THE_FATES_OP,
                "p2_b4_43_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:whims",
            },
            _make_context(engine, "p1"),
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, DecisionMapChoice)
        comp = handler.complete(
            prep.continuation_effect,
            {
                "piles": {
                    p1_cards[0].object_id: "pile_0",
                    p1_cards[1].object_id: "pile_2",
                },
                "chosen_pile_indices": {"p1": 2},
            },
            _make_context(engine, "p1"),
        )
        execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(engine.state.cards[p1_cards[0].object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[p1_cards[1].object_id].zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
