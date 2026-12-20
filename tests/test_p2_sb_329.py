"""Stage B unit tests for P2 Batch 7 ``p2-sb-329`` (``p2-b7-29``).

Covers:
1. Fires of Invention (cast restriction + free cast alternative cost)
2. Lucky Clover (copy Adventure instant/sorcery spell + optional new target)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.p2_static_control_10_runtime import (
    FIRES_FREE_CAST_OP,
    FIRES_FREE_CAST_STATS_KEY,
    FIRES_OF_INVENTION_NAME,
    FIRES_RESTRICTION_OP,
    FIRES_RESTRICTION_STATS_KEY,
    FIRES_SPELLS_CAST_STATS_KEY,
    LUCKY_CLOVER_NAME,
    LUCKY_CLOVER_OP,
    LUCKY_CLOVER_STATS_KEY,
    bind_p2_b7_29_effect,
    can_cast_free_with_fires_of_invention,
    can_cast_under_fires_of_invention,
    count_controlled_lands,
)
from tests.common import resolve_pinned_card_db

FIRES_OID = "27e27681-9221-4e64-8c78-e153a86bc6e0"
CLOVER_OID = "370d67f6-8d43-46ca-ae6c-00799bb0bd0c"
SPEC_PATH = Path(__file__).resolve().parents[1] / "quorune" / "compiler" / "p2_wire_specs" / "p2_b7_29.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self.events_logged: list[tuple[str, str, str, dict]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.events_logged.append((actor, code, summary, dict(details)))


def _make_state(*, active_seat: str = "P1") -> GameState:
    players = {
        "P1": PlayerState(seat="P1", name="P1", in_game=True),
        "P2": PlayerState(seat="P2", name="P2", in_game=True),
    }
    return GameState(
        game_id="test-p2-sb-329",
        config=GameConfig(),
        players=players,
        turn_order=["P1", "P2"],
        cards={},
        deck_names={"P1": "Deck1", "P2": "Deck2"},
        commander_oracle_ids={"P1": [], "P2": []},
        current_turn=SimpleNamespace(active_seat=active_seat),
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    zone: str,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=owner,
    )
    state.cards[object_id] = card
    state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2SB329(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_pinned_db_oracle_text_p2_sb_329(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        fires_card = self.card_db.by_oracle_id(FIRES_OID)
        clover_card = self.card_db.by_oracle_id(CLOVER_OID)
        self.assertIsNotNone(fires_card)
        self.assertIsNotNone(clover_card)
        fires_handler, clover_handler = spec["handlers"]
        for h in spec["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
        self.assertEqual(
            [n["match"]["exact_material"] for n in fires_handler["nodes"]],
            [line.strip() for line in fires_card.oracle_text.splitlines() if line.strip()],
        )
        self.assertEqual(
            [n["match"]["exact_material"] for n in clover_handler["nodes"]],
            [clover_card.oracle_text.strip()],
        )

    def test_registry_registers_all_handlers_p2_sb_329(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (FIRES_RESTRICTION_OP, FIRES_FREE_CAST_OP, LUCKY_CLOVER_OP):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.capability_dependencies)
            self.assertTrue(handler.rule_references)

    def test_fires_restriction_turn_and_count_limits_p2_sb_329(self) -> None:
        state = _make_state(active_seat="P1")
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FIRES_RESTRICTION_OP)

        # Your turn, 0 spells cast -> allowed
        allowed, reason = can_cast_under_fires_of_invention(sink, "P1")
        self.assertTrue(allowed)
        self.assertIsNone(reason)

        # Opponent's turn -> disallowed
        state.current_turn = SimpleNamespace(active_seat="P2")
        item = StackItem(
            ref="fires:1",
            stack_id="1",
            label=FIRES_OF_INVENTION_NAME,
            kind="static_ability",
            controller="P1",
            source_object_id="obj-fires",
            context={"effects": []},
        )
        bound = bind_p2_b7_29_effect(sink, item, {"op": FIRES_RESTRICTION_OP, "controller": "P1"})
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "static_cast_restriction_evaluated")
        comp = handler.complete(sink, item, prep.continuation_effect, None, None)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertFalse(details["can_cast"])
        self.assertEqual(details["reason"], "not_your_turn")
        self.assertEqual(len(state.players["P1"].stats[FIRES_RESTRICTION_STATS_KEY]), 1)

        # Your turn, 2 spells already cast -> disallowed
        state.current_turn = SimpleNamespace(active_seat="P1")
        state.players["P1"].stats[FIRES_SPELLS_CAST_STATS_KEY] = 2
        allowed2, reason2 = can_cast_under_fires_of_invention(sink, "P1")
        self.assertFalse(allowed2)
        self.assertEqual(reason2, "max_two_spells_per_turn")

    def test_fires_free_cast_mv_vs_lands_and_choice_p2_sb_329(self) -> None:
        state = _make_state(active_seat="P1")
        for i in range(4):
            _add_card(
                state,
                object_id=f"land-{i}",
                ref=f"land:{i}",
                oracle_id=FIRES_OID,
                printed_name=f"Mountain {i}",
                owner="P1",
                zone="battlefield",
                annotations={"type_line": "Basic Land — Mountain"},
            )
        _add_card(
            state,
            object_id="spell-4",
            ref="spell:4",
            oracle_id=FIRES_OID,
            printed_name="Four Drop",
            owner="P1",
            zone="hand",
            annotations={"mana_value": 4},
        )
        sink = _FakeSink(state, self.card_db)
        self.assertEqual(count_controlled_lands(sink, "P1"), 4)
        self.assertEqual(can_cast_free_with_fires_of_invention(sink, "P1", 4), (True, None))
        self.assertEqual(
            can_cast_free_with_fires_of_invention(sink, "P1", 5),
            (False, "mana_value_exceeds_lands"),
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FIRES_FREE_CAST_OP)
        item = StackItem(
            ref="fires:free",
            stack_id="2",
            label=FIRES_OF_INVENTION_NAME,
            kind="static_ability",
            controller="P1",
            source_object_id="obj-fires",
            context={"effects": [], "card_ref": "spell:4"},
        )
        bound = bind_p2_b7_29_effect(sink, item, {"op": FIRES_FREE_CAST_OP, "controller": "P1", "card_ref": "spell:4"})
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"cast_without_paying": True})
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertTrue(details["use_free_cast"])
        self.assertEqual(details["alternative_cost"], "without_paying_mana_cost")
        self.assertEqual(state.players["P1"].stats[FIRES_SPELLS_CAST_STATS_KEY], 1)
        self.assertEqual(len(state.players["P1"].stats[FIRES_FREE_CAST_STATS_KEY]), 1)

        # Exceeding lands auto-continues without offering free cast
        item_big = StackItem(
            ref="fires:big",
            stack_id="3",
            label=FIRES_OF_INVENTION_NAME,
            kind="static_ability",
            controller="P1",
            source_object_id="obj-fires",
            context={"effects": [], "card_ref": "spell:big", "mana_value": 6},
        )
        bound_big = bind_p2_b7_29_effect(sink, item_big, {"op": FIRES_FREE_CAST_OP, "controller": "P1", "card_ref": "spell:big", "mana_value": 6})
        prep_big = handler.prepare(sink, item_big, bound_big)
        self.assertIsNone(prep_big.request)
        self.assertEqual(prep_big.auto_continue.reason, "mana_value_exceeds_lands")

    def test_fires_free_cast_rejects_illegal_execution_p2_sb_329(self) -> None:
        state = _make_state(active_seat="P1")
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(FIRES_FREE_CAST_OP)
        from quorune.semantic_runtime.p2_static_control_10_runtime import FiresOfInventionFreeCastIntent

        bad_intent = FiresOfInventionFreeCastIntent(
            controller="P1",
            source_ref="fires:bad",
            source_object_id="obj-fires",
            card_ref="spell:too_big",
            mana_value=5.0,
            land_count=2,
            use_free_cast=True,
            allowed=True,
            reason=None,
        )
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(sink, bad_intent)
        self.assertIsNotNone(handler)

    def test_lucky_clover_copies_adventure_and_chooses_new_target_p2_sb_329(self) -> None:
        state = _make_state(active_seat="P1")
        orig_spell = StackItem(
            ref="adv:1",
            stack_id="10",
            label="Stomp",
            kind="spell",
            controller="P1",
            card_object_id="obj-adv",
            targets=["creature:a"],
            context={"type_line": "Instant — Adventure"},
        )
        state.stack.append(orig_spell)
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LUCKY_CLOVER_OP)

        trigger = StackItem(
            ref="clover:trig:1",
            stack_id="11",
            label=LUCKY_CLOVER_NAME,
            kind="triggered_ability",
            controller="P1",
            card_object_id=None,
            source_object_id="obj-clover",
            context={
                "effects": [],
                "spell_ref": "adv:1",
                "spell_label": "Stomp",
                "spell_type_line": "Instant — Adventure",
                "original_targets": ["creature:a"],
                "legal_target_refs": ["creature:a", "creature:b"],
            },
        )
        bound = bind_p2_b7_29_effect(sink, trigger, {"op": LUCKY_CLOVER_OP, "controller": "P1"})
        prep = handler.prepare(sink, trigger, bound)
        self.assertIsNotNone(prep.request)

        # Illegal target rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, trigger, prep.continuation_effect, prep.request, {"new_target_ref": "illegal:z"})

        # Legal new target accepted and creates StackItem copy
        comp = handler.complete(sink, trigger, prep.continuation_effect, prep.request, {"new_target_ref": "creature:b"})
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertTrue(details["copied"])
        self.assertTrue(details["changed_targets"])
        self.assertEqual(details["chosen_targets"], ["creature:b"])
        self.assertEqual(len(state.stack), 2)
        copy_item = state.stack[-1]
        self.assertEqual(copy_item.kind, "spell_copy")
        self.assertIsNone(copy_item.card_object_id)
        self.assertEqual(copy_item.targets, ["creature:b"])
        self.assertEqual(len(state.players["P1"].stats[LUCKY_CLOVER_STATS_KEY]), 1)

    def test_lucky_clover_skips_non_adventure_spell_p2_sb_329(self) -> None:
        state = _make_state(active_seat="P1")
        sink = _FakeSink(state, self.card_db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(LUCKY_CLOVER_OP)

        trigger = StackItem(
            ref="clover:trig:2",
            stack_id="12",
            label=LUCKY_CLOVER_NAME,
            kind="triggered_ability",
            controller="P1",
            card_object_id=None,
            source_object_id="obj-clover",
            context={
                "effects": [],
                "spell_ref": "bolt:1",
                "spell_label": "Lightning Bolt",
                "spell_type_line": "Instant",
                "original_targets": ["creature:a"],
                "legal_target_refs": ["creature:a", "creature:b"],
            },
        )
        bound = bind_p2_b7_29_effect(sink, trigger, {"op": LUCKY_CLOVER_OP, "controller": "P1"})
        prep = handler.prepare(sink, trigger, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "not_adventure_instant_or_sorcery")
        comp = handler.complete(sink, trigger, prep.continuation_effect, None, None)
        _actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["copied"])
        self.assertEqual(len(state.stack), 0)


if __name__ == "__main__":
    unittest.main()
