"""Unit tests for P2 Stage B batch ``p2-sb-125`` (``p2-b4-05``).

Covers:
- Wire spec registration and handler lookup via ``load_p2_wire_spec_handlers()``
- Real DB ``oracle_id`` verification for Sinister Waltz and Sudden Salvation
- Sinister Waltz: exact 3 creature targets in own graveyard, deterministic random
  selection of 2 to battlefield + 1 to bottom of library, partial resolution
  (2/1/0 legal targets), and choice validation
- Sudden Salvation: up to 3 permanent cards put into any graveyard from the
  battlefield this turn, returned tapped under owners' control, draw 1 per
  distinct opponent controlling one or more returned permanents
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.reanimate_graveyard_sinister_sudden_runtime import (
    SINISTER_WALTZ_NAME,
    SINISTER_WALTZ_OP,
    SINISTER_WALTZ_ORACLE_ID,
    SUDDEN_SALVATION_NAME,
    SUDDEN_SALVATION_OP,
    SUDDEN_SALVATION_ORACLE_ID,
    SinisterWaltzIntent,
    SuddenSalvationIntent,
    bind_p2_b4_05_effect,
)
from tests.common import resolve_pinned_card_db


class _HistoryEvent:
    def __init__(self, *, kind: str, turn_sequence: int, origin: str, object_incarnation: str):
        self.kind = kind
        self.turn_sequence = turn_sequence
        self.origin = origin
        self.object_incarnation = object_incarnation


class _FakeSink:
    def __init__(
        self,
        *,
        cards: dict[str, CardInstance],
        type_lines: dict[str, str],
        players: tuple[str, ...] = ("Alice", "Bob", "Carol"),
        seed: int = 42,
        turn_sequence: int = 3,
        history_events: tuple[_HistoryEvent, ...] = (),
    ) -> None:
        self.config = GameConfig(seed=seed)
        self.type_lines = dict(type_lines)
        self.moves: list[dict[str, object]] = []
        self.draws: list[tuple[str, int, str]] = []
        self.state = SimpleNamespace(
            cards=cards,
            players={name: SimpleNamespace(lost=False, eliminated=False) for name in players},
            annotations=[],
            events=[],
            turn_sequence=turn_sequence,
            config=self.config,
            turn_history=SimpleNamespace(
                schema_version=1,
                turn_sequence=turn_sequence,
                arrival_history_version=1,
                events=history_events,
            ),
        )

    def _effective_card_data(self, card: CardInstance) -> dict[str, str]:
        return {"type_line": self.type_lines.get(card.ref, "")}

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool | None = None,
        position: str | int = "top",
        reason: str = "",
    ) -> CardInstance:
        card = self.state.cards[object_id]
        card.zone = destination
        if controller is not None:
            card.controller = controller
        if tapped is not None:
            card.tapped = tapped
        self.moves.append(
            {
                "object_id": object_id,
                "ref": card.ref,
                "destination": destination,
                "controller": controller,
                "tapped": tapped,
                "position": position,
                "reason": reason,
            }
        )
        return card

    def draw(self, seat: str, count: int = 1, *, reason: str = "draw") -> list[str]:
        self.draws.append((seat, count, reason))
        return [f"drawn:{seat}:{i}" for i in range(count)]

    def _log(self, actor: str, code: str, summary: str, details: dict[str, object]) -> None:
        self.state.events.append(
            SimpleNamespace(actor=actor, code=code, summary=summary, details=dict(details))
        )


def _make_card(
    object_id: str,
    ref: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "graveyard",
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    printed_name: str = "Test Card",
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
    )
    return card


class TestP2Sb125(unittest.TestCase):
    def test_wire_spec_and_oracle_ids_p2_sb_125(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_name = {
            name: h
            for h in handlers
            for name in h.face_names
            if name in (SINISTER_WALTZ_NAME, SUDDEN_SALVATION_NAME)
        }
        self.assertIn(SINISTER_WALTZ_NAME, by_name)
        self.assertIn(SUDDEN_SALVATION_NAME, by_name)

        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_05.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        db = CardDatabase(resolve_pinned_card_db())
        sw = db.lookup(SINISTER_WALTZ_NAME)
        ss = db.lookup(SUDDEN_SALVATION_NAME)
        self.assertEqual(sw.oracle_id, SINISTER_WALTZ_ORACLE_ID)
        self.assertEqual(ss.oracle_id, SUDDEN_SALVATION_ORACLE_ID)

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(SINISTER_WALTZ_OP))
        self.assertIsNotNone(registry.handler_for_operation(SUDDEN_SALVATION_OP))

    def test_sinister_waltz_prepare_requires_three_own_creatures_p2_sb_125(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SINISTER_WALTZ_OP)

        cards = {
            "1": _make_card("1", "c1", owner="Alice", zone="graveyard"),
            "2": _make_card("2", "c2", owner="Alice", zone="graveyard"),
            "3": _make_card("3", "c3", owner="Bob", zone="graveyard"),
            "4": _make_card("4", "s1", owner="Alice", zone="graveyard"),
        }
        sink = _FakeSink(
            cards=cards,
            type_lines={
                "c1": "Creature — Zombie",
                "c2": "Creature — Vampire",
                "c3": "Creature — Goblin",
                "s1": "Sorcery",
            },
        )
        bound = bind_p2_b4_05_effect(
            sink,
            StackItem(
                ref="sw-stack-1",
                stack_id=1,
                label=SINISTER_WALTZ_NAME,
                kind="spell",
                controller="Alice",
            ),
            {"op": SINISTER_WALTZ_OP, "p2_b4_05_version": 1, "player": "$controller"},
        )
        assert bound is not None
        prep = handler.prepare(bound, sink)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

    def test_sinister_waltz_choice_and_resolution_p2_sb_125(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SINISTER_WALTZ_OP)

        cards = {
            "1": _make_card("1", "c1", owner="Alice", zone="graveyard"),
            "2": _make_card("2", "c2", owner="Alice", zone="graveyard"),
            "3": _make_card("3", "c3", owner="Alice", zone="graveyard"),
            "4": _make_card("4", "c4", owner="Bob", zone="graveyard"),
        }
        sink = _FakeSink(
            cards=cards,
            type_lines={
                "c1": "Creature — Zombie",
                "c2": "Creature — Vampire",
                "c3": "Creature — Skeleton",
                "c4": "Creature — Goblin",
            },
            seed=17,
        )
        bound = bind_p2_b4_05_effect(
            sink,
            StackItem(
                ref="sw-stack-2",
                stack_id=2,
                label=SINISTER_WALTZ_NAME,
                kind="spell",
                controller="Alice",
            ),
            {"op": SINISTER_WALTZ_OP, "p2_b4_05_version": 1, "player": "$controller"},
        )
        assert bound is not None
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("c1", "c2", "c3"))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_refs": ["c1", "c1", "c2"]}, sink)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_refs": ["c1", "c2"]}, sink)

        comp = handler.complete(
            prep.continuation_effect, {"target_refs": ["c1", "c2", "c3"]}, sink
        )
        self.assertIsInstance(comp, SemanticChoiceCompletion)
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, SinisterWaltzIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "Alice")
        self.assertEqual(len(details["returned_to_battlefield"]), 2)
        self.assertIsNotNone(details["put_on_bottom"])

        bf_refs = sorted(c.ref for c in cards.values() if c.zone == "battlefield")
        lib_refs = [c.ref for c in cards.values() if c.zone == "library"]
        self.assertEqual(len(bf_refs), 2)
        self.assertEqual(len(lib_refs), 1)
        self.assertEqual(set(bf_refs) | set(lib_refs), {"c1", "c2", "c3"})
        bottom_move = next(m for m in sink.moves if m["destination"] == "library")
        self.assertEqual(bottom_move["position"], "bottom")

    def test_sinister_waltz_partial_targets_cr_608_2b_p2_sb_125(self) -> None:
        cards = {
            "1": _make_card("1", "c1", owner="Alice", zone="graveyard"),
            "2": _make_card("2", "c2", owner="Alice", zone="graveyard"),
            "3": _make_card("3", "c3", owner="Alice", zone="exile"),  # left graveyard
        }
        sink = _FakeSink(
            cards=cards,
            type_lines={
                "c1": "Creature — Zombie",
                "c2": "Creature — Vampire",
                "c3": "Creature — Skeleton",
            },
        )
        intent = SinisterWaltzIntent(
            actor="Alice",
            source_ref="sw-stack-3",
            target_refs=("c1", "c2", "c3"),
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["legal_target_count"], 2)
        self.assertEqual(sorted(details["returned_to_battlefield"]), ["c1", "c2"])
        self.assertIsNone(details["put_on_bottom"])

    def test_sudden_salvation_filters_and_draw_per_opponent_p2_sb_125(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SUDDEN_SALVATION_OP)

        cards = {
            "1": _make_card("1", "p-bob-1", owner="Bob", zone="graveyard"),
            "2": _make_card("2", "p-bob-2", owner="Bob", zone="graveyard"),
            "3": _make_card("3", "p-carol-1", owner="Carol", zone="graveyard"),
            "4": _make_card("4", "p-alice-1", owner="Alice", zone="graveyard"),
            "5": _make_card("5", "p-mill", owner="Bob", zone="graveyard"),
            "6": _make_card("6", "p-sorcery", owner="Carol", zone="graveyard"),
            "7": _make_card("7", "p-old", owner="Carol", zone="graveyard"),
        }
        history_events = (
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="battlefield", object_incarnation=cards["1"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="battlefield", object_incarnation=cards["2"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="battlefield", object_incarnation=cards["3"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="battlefield", object_incarnation=cards["4"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="library", object_incarnation=cards["5"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=3, origin="battlefield", object_incarnation=cards["6"].logical_object_id),
            _HistoryEvent(kind="card_arrived_graveyard", turn_sequence=2, origin="battlefield", object_incarnation=cards["7"].logical_object_id),
        )
        sink = _FakeSink(
            cards=cards,
            type_lines={
                "p-bob-1": "Creature — Bear",
                "p-bob-2": "Artifact",
                "p-carol-1": "Enchantment",
                "p-alice-1": "Creature — Knight",
                "p-mill": "Creature — Elf",
                "p-sorcery": "Sorcery",
                "p-old": "Land",
            },
            turn_sequence=3,
            history_events=history_events,
        )
        bound = bind_p2_b4_05_effect(
            sink,
            StackItem(
                ref="ss-stack-1",
                stack_id=10,
                label=SUDDEN_SALVATION_NAME,
                kind="spell",
                controller="Alice",
            ),
            {"op": SUDDEN_SALVATION_OP, "p2_b4_05_version": 1, "player": "$controller"},
        )
        assert bound is not None
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(
            prep.request.choice.legal_refs,
            ("p-alice-1", "p-bob-1", "p-bob-2", "p-carol-1"),
        )

        # Pick 2 of Bob's and 1 of Carol's -> draw 2 (distinct opponents), NOT 3!
        comp = handler.complete(
            prep.continuation_effect,
            {"target_refs": ["p-bob-1", "p-bob-2", "p-carol-1"]},
            sink,
        )
        intent = comp.intents[0]
        self.assertIsInstance(intent, SuddenSalvationIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "Alice")
        self.assertEqual(details["cards_drawn"], 2)
        self.assertEqual(details["opponents_controlling_returned"], ["Bob", "Carol"])
        self.assertEqual(sink.draws, [("Alice", 2, "sudden_salvation")])

        for ref, owner in (("p-bob-1", "Bob"), ("p-bob-2", "Bob"), ("p-carol-1", "Carol")):
            move = next(m for m in sink.moves if m["ref"] == ref)
            self.assertEqual(move["destination"], "battlefield")
            self.assertEqual(move["controller"], owner)
            self.assertIs(move["tapped"], True)

    def test_sudden_salvation_own_only_draws_zero_p2_sb_125(self) -> None:
        cards = {
            "1": _make_card("1", "p-alice-1", owner="Alice", zone="graveyard"),
        }
        history_events = (
            _HistoryEvent(
                kind="card_arrived_graveyard",
                turn_sequence=3,
                origin="battlefield",
                object_incarnation=cards["1"].logical_object_id,
            ),
        )
        sink = _FakeSink(
            cards=cards,
            type_lines={"p-alice-1": "Creature — Angel"},
            turn_sequence=3,
            history_events=history_events,
        )
        intent = SuddenSalvationIntent(
            actor="Alice",
            source_ref="ss-stack-2",
            target_refs=("p-alice-1",),
        )
        _actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["cards_drawn"], 0)
        self.assertEqual(details["opponents_controlling_returned"], [])
        self.assertEqual(sink.draws, [])
        self.assertEqual(cards["1"].zone, "battlefield")
        self.assertEqual(cards["1"].controller, "Alice")
        self.assertIs(cards["1"].tapped, True)


if __name__ == "__main__":
    unittest.main()
