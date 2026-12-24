"""Unit tests for P2 Stage B batch ``p2-sb-118`` (``p2-b3-58``).

Covers:
- Wire spec registration and handler lookup via ``load_p2_wire_spec_handlers()``
- Real DB ``oracle_id`` verification for Risky Move and Squee's Revenge
- Risky Move upkeep trigger control transfer & gain-control trigger flagging
- Risky Move gain-control 2-step choice flow (creature -> opponent) with coin flip win/loss
- Risky Move no-creatures fallback and target revalidation (left battlefield)
- Squee's Revenge coin flip loop: choose 0, win all (draws 2N), lose early (draws 0)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.random_selection import resolve_coin
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_risky_squee_runtime import (
    RISKY_MOVE_CHOOSE_OPPONENT_OP,
    RISKY_MOVE_GAIN_CONTROL_OP,
    RISKY_MOVE_NAME,
    RISKY_MOVE_ORACLE_ID,
    RISKY_MOVE_UPKEEP_OP,
    SQUEES_REVENGE_NAME,
    SQUEES_REVENGE_ORACLE_ID,
    SQUEES_REVENGE_OP,
    RiskyMoveFlipIntent,
    RiskyMoveUpkeepIntent,
    SqueesRevengeIntent,
    bind_p2_b3_58_effect,
)


def _find_seed_for_risky_move(
    *,
    want_win: bool,
    source_ref: str,
    turn_sequence: int,
    actor: str,
    creature_ref: str | None,
    opponent: str | None,
    participants: tuple[str, ...],
    call: str = "heads",
) -> int:
    key = (
        f"p2-b3-58:risky-move:{source_ref}:{turn_sequence}:"
        f"{actor}:{creature_ref or 'none'}:{opponent or 'none'}"
    )
    for seed in range(1, 500):
        outcome = resolve_coin(
            seed=seed,
            instruction_key=key,
            seat=actor,
            participants=participants,
            call=call,
            caller=actor,
        )
        if bool(outcome.flipper_won) == want_win:
            return seed
    raise AssertionError(f"Could not find seed for want_win={want_win}")


def _find_seed_for_squees_revenge(
    *,
    chosen_number: int,
    want_results: tuple[bool, ...],
    source_ref: str,
    turn_sequence: int,
    actor: str,
    participants: tuple[str, ...],
    call: str = "heads",
) -> int:
    for seed in range(1, 5000):
        ok = True
        for idx, want in enumerate(want_results):
            key = (
                f"p2-b3-58:squees-revenge:{source_ref}:{turn_sequence}:"
                f"{actor}:flip-{idx}"
            )
            outcome = resolve_coin(
                seed=seed,
                instruction_key=key,
                seat=actor,
                participants=participants,
                call=call,
                caller=actor,
            )
            if bool(outcome.flipper_won) != want:
                ok = False
                break
        if ok:
            return seed
    raise AssertionError(f"Could not find seed for want_results={want_results}")


class _FakeSink:
    def __init__(self, *, seed: int = 1, players: tuple[str, ...] = ("Alice", "Bob")) -> None:
        self.config = GameConfig(seed=seed)
        self.state = SimpleNamespace(
            players={p: SimpleNamespace(lost=False, eliminated=False) for p in players},
            cards={},
            annotations=[],
            turn_sequence=1,
            active_player=players[0],
        )
        self.logs: list[tuple[str, str, str, dict]] = []
        self.control_changes: list[tuple[str, str, str]] = []
        self.draws: list[tuple[str, int]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.logs.append((actor, code, summary, dict(details)))

    def change_control(self, object_id: str, new_controller: str, *, reason: str = "") -> None:
        card = self.state.cards[object_id]
        card.controller = new_controller
        self.control_changes.append((object_id, new_controller, reason))

    def draw(self, player: str, count: int) -> None:
        self.draws.append((player, count))

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        oracle_id: str,
        controller: str,
        type_line: str,
        zone: str = "battlefield",
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            owner=controller,
            controller=controller,
            zone=zone,
            marked_damage=0,
            annotations={"type_line": type_line},
        )
        self.state.cards[object_id] = card
        return card


class TestP2Sb118(unittest.TestCase):
    def test_wire_spec_loads_and_matches_real_db_oracle_ids_p2_sb_118(self) -> None:
        spec_path = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_58.json"
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        face_names: set[str] = set()
        for h in loaded:
            if getattr(h, "face_names", None):
                face_names.update(h.face_names)
        self.assertIn(RISKY_MOVE_NAME, face_names)
        self.assertIn(SQUEES_REVENGE_NAME, face_names)

        db = CardDatabase(resolve_pinned_card_db())
        risky = db.lookup(RISKY_MOVE_NAME)
        squee = db.lookup(SQUEES_REVENGE_NAME)
        self.assertEqual(risky.oracle_id, RISKY_MOVE_ORACLE_ID)
        self.assertEqual(squee.oracle_id, SQUEES_REVENGE_ORACLE_ID)

    def test_choice_registry_contains_all_ops(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (
            RISKY_MOVE_UPKEEP_OP,
            RISKY_MOVE_GAIN_CONTROL_OP,
            RISKY_MOVE_CHOOSE_OPPONENT_OP,
            SQUEES_REVENGE_OP,
        ):
            self.assertIsNotNone(registry.handler_for_operation(op), f"Missing handler for {op}")

    def test_risky_move_upkeep_transfers_control_and_flags_gain_control(self) -> None:
        sink = _FakeSink(seed=7, players=("Alice", "Bob"))
        rm = sink.add_card(
            object_id="obj-rm",
            ref="rm-1",
            name=RISKY_MOVE_NAME,
            oracle_id=RISKY_MOVE_ORACLE_ID,
            controller="Alice",
            type_line="Enchantment",
        )
        sink.state.active_player = "Bob"

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RISKY_MOVE_UPKEEP_OP)
        bound = bind_p2_b3_58_effect(
            sink,
            StackItem(ref="rm-1", stack_id="s-1", label=RISKY_MOVE_NAME, kind="trigger", controller="Alice"),
            {"op": RISKY_MOVE_UPKEEP_OP, "p2_b3_58_version": 1},
        )
        self.assertEqual(bound["_upkeep_player"], "Bob")

        prep = handler.prepare(bound, sink)
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], RiskyMoveUpkeepIntent)

        controller, result = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(controller, "Bob")
        self.assertTrue(result["transferred"])
        self.assertTrue(result["triggered_gain_control"])
        self.assertEqual(rm.controller, "Bob")

        # Same controller on upkeep: does NOT trigger gain-control
        _, result_same = execute_creation_intent(
            sink,
            RiskyMoveUpkeepIntent(actor="Bob", source_ref="rm-1", upkeep_player="Bob"),
        )
        self.assertFalse(result_same["transferred"])
        self.assertFalse(result_same["triggered_gain_control"])

    def test_risky_move_gain_control_win_and_loss_flows(self) -> None:
        registry = default_semantic_choice_registry()
        step1 = registry.handler_for_operation(RISKY_MOVE_GAIN_CONTROL_OP)
        step2 = registry.handler_for_operation(RISKY_MOVE_CHOOSE_OPPONENT_OP)

        # Win flip -> creature stays with Alice
        win_seed = _find_seed_for_risky_move(
            want_win=True,
            source_ref="rm-1",
            turn_sequence=1,
            actor="Alice",
            creature_ref="bear-1",
            opponent="Bob",
            participants=("Alice", "Bob"),
        )
        sink_win = _FakeSink(seed=win_seed, players=("Alice", "Bob"))
        sink_win.add_card(
            object_id="obj-rm",
            ref="rm-1",
            name=RISKY_MOVE_NAME,
            oracle_id=RISKY_MOVE_ORACLE_ID,
            controller="Alice",
            type_line="Enchantment",
        )
        bear_win = sink_win.add_card(
            object_id="obj-bear",
            ref="bear-1",
            name="Grizzly Bears",
            oracle_id="fake-bear",
            controller="Alice",
            type_line="Creature — Bear",
        )
        prep1 = step1.prepare(
            {"op": RISKY_MOVE_GAIN_CONTROL_OP, "p2_b3_58_version": 1, "_actor": "Alice", "_source_ref": "rm-1"},
            sink_win,
        )
        self.assertIsInstance(prep1.request.choice, ObjectChoice)
        comp1 = step1.complete(prep1.continuation_effect, {"creature_ref": "bear-1"}, sink_win)
        self.assertIsInstance(comp1, SemanticChoiceCompletion)
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = step2.prepare(comp1.prepend_effects[0], sink_win)
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        comp2 = step2.complete(prep2.continuation_effect, {"opponent": "Bob"}, sink_win)
        _, res_win = execute_creation_intent(sink_win, comp2.intents[0])
        self.assertTrue(res_win["won"])
        self.assertFalse(res_win["transferred"])
        self.assertEqual(bear_win.controller, "Alice")

        # Lose flip -> creature transfers to Bob
        lose_seed = _find_seed_for_risky_move(
            want_win=False,
            source_ref="rm-1",
            turn_sequence=1,
            actor="Alice",
            creature_ref="bear-1",
            opponent="Bob",
            participants=("Alice", "Bob"),
        )
        sink_lose = _FakeSink(seed=lose_seed, players=("Alice", "Bob"))
        sink_lose.add_card(
            object_id="obj-rm",
            ref="rm-1",
            name=RISKY_MOVE_NAME,
            oracle_id=RISKY_MOVE_ORACLE_ID,
            controller="Alice",
            type_line="Enchantment",
        )
        bear_lose = sink_lose.add_card(
            object_id="obj-bear",
            ref="bear-1",
            name="Grizzly Bears",
            oracle_id="fake-bear",
            controller="Alice",
            type_line="Creature — Bear",
        )
        _, res_lose = execute_creation_intent(
            sink_lose,
            RiskyMoveFlipIntent(
                actor="Alice",
                source_ref="rm-1",
                creature_ref="bear-1",
                opponent="Bob",
            ),
        )
        self.assertFalse(res_lose["won"])
        self.assertTrue(res_lose["transferred"])
        self.assertEqual(bear_lose.controller, "Bob")

    def test_risky_move_no_creatures_and_left_battlefield(self) -> None:
        sink = _FakeSink(seed=11, players=("Alice", "Bob"))
        registry = default_semantic_choice_registry()
        step1 = registry.handler_for_operation(RISKY_MOVE_GAIN_CONTROL_OP)
        prep = step1.prepare(
            {"op": RISKY_MOVE_GAIN_CONTROL_OP, "p2_b3_58_version": 1, "_actor": "Alice", "_source_ref": "rm-1"},
            sink,
        )
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, res = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertFalse(res["transferred"])

        # Creature left battlefield before resolution
        lose_seed = _find_seed_for_risky_move(
            want_win=False,
            source_ref="rm-2",
            turn_sequence=1,
            actor="Alice",
            creature_ref="bear-gone",
            opponent="Bob",
            participants=("Alice", "Bob"),
        )
        sink_gone = _FakeSink(seed=lose_seed, players=("Alice", "Bob"))
        sink_gone.add_card(
            object_id="obj-bear-gone",
            ref="bear-gone",
            name="Grizzly Bears",
            oracle_id="fake-bear",
            controller="Alice",
            type_line="Creature — Bear",
            zone="graveyard",
        )
        _, res_gone = execute_creation_intent(
            sink_gone,
            RiskyMoveFlipIntent(
                actor="Alice",
                source_ref="rm-2",
                creature_ref="bear-gone",
                opponent="Bob",
            ),
        )
        self.assertFalse(res_gone["won"])
        self.assertFalse(res_gone["transferred"])
        self.assertEqual(res_gone["reason"], "creature_left_battlefield")

    def test_squees_revenge_zero_win_all_and_lose_early(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(SQUEES_REVENGE_OP)

        # Choose 0 -> 0 flips, 0 draws, won_all True
        sink0 = _FakeSink(seed=1, players=("Alice", "Bob"))
        prep0 = handler.prepare(
            {"op": SQUEES_REVENGE_OP, "p2_b3_58_version": 1, "_actor": "Alice", "_source_ref": "sq-0"},
            sink0,
        )
        self.assertIsInstance(prep0.request.choice, ScalarChoice)
        comp0 = handler.complete(prep0.continuation_effect, {"chosen_number": 0}, sink0)
        _, res0 = execute_creation_intent(sink0, comp0.intents[0])
        self.assertEqual(res0["flips_performed"], 0)
        self.assertTrue(res0["won_all"])
        self.assertEqual(res0["cards_drawn"], 0)
        self.assertEqual(sink0.draws, [])

        # Win 3 of 3 -> draws 6 cards
        win_seed = _find_seed_for_squees_revenge(
            chosen_number=3,
            want_results=(True, True, True),
            source_ref="sq-3",
            turn_sequence=1,
            actor="Alice",
            participants=("Alice", "Bob"),
        )
        sink_win = _FakeSink(seed=win_seed, players=("Alice", "Bob"))
        _, res_win = execute_creation_intent(
            sink_win,
            SqueesRevengeIntent(actor="Alice", source_ref="sq-3", chosen_number=3),
        )
        self.assertEqual(res_win["flips_performed"], 3)
        self.assertTrue(res_win["won_all"])
        self.assertEqual(res_win["cards_drawn"], 6)
        self.assertEqual(sink_win.draws, [("Alice", 6)])

        # Win first, lose second of 4 -> stops at 2 flips, draws 0
        lose_seed = _find_seed_for_squees_revenge(
            chosen_number=4,
            want_results=(True, False),
            source_ref="sq-4",
            turn_sequence=1,
            actor="Alice",
            participants=("Alice", "Bob"),
        )
        sink_lose = _FakeSink(seed=lose_seed, players=("Alice", "Bob"))
        _, res_lose = execute_creation_intent(
            sink_lose,
            SqueesRevengeIntent(actor="Alice", source_ref="sq-4", chosen_number=4),
        )
        self.assertEqual(res_lose["flips_performed"], 2)
        self.assertFalse(res_lose["won_all"])
        self.assertEqual(res_lose["cards_drawn"], 0)
        self.assertEqual(sink_lose.draws, [])


if __name__ == "__main__":
    unittest.main()
