"""Unit tests for P2 Stage B batch ``p2-sb-288`` (bundle ``p2-b6-48``).

Covers:
- Wire spec schema and DB oracle text matching
- Registry registration and stack effect binding
- Goblin Psychopath (win/lose flip, CR 614.1a one-shot redirect, CR 400.7 zone reset, turn expiration)
- Interpret the Signs (scry 3 bottom/top reorder, reveal top card, draw mana value, empty/short library)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.combat_triggers_goblin_interpret_runtime import (
    GOBLIN_CAPABILITY,
    GOBLIN_OP,
    GOBLIN_SHIELDS_KEY,
    GOBLIN_STATS_KEY,
    INTERPRET_CAPABILITY,
    INTERPRET_OP,
    INTERPRET_STATS_KEY,
    GoblinPsychopathCoinFlipIntent,
    InterpretTheSignsRevealDrawIntent,
    InterpretTheSignsScryIntent,
    _mana_value_from_cost,
    apply_goblin_psychopath_combat_damage_replacement,
    bind_p2_b6_48_effect,
)
from tests.common import resolve_pinned_card_db

GOBLIN_ORACLE_ID = "9369f131-3356-4926-9a9f-88a636305bd0"
INTERPRET_ORACLE_ID = "834554f6-3b65-44fd-b1d1-8495b740dbfc"
ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_48.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        next_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=next_id,
                revision=next_id,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.turn_order[0],
                phase="main",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_288",
        config=GameConfig(seed=42),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={},
        zone=zone,
        owner=owner,
        controller=controller,
    )


class TestP2SB288(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_288(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Goblin Psychopath", by_name)
        self.assertIn("Interpret the Signs", by_name)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        goblin_db = self.db.by_oracle_id(GOBLIN_ORACLE_ID)
        interpret_db = self.db.by_oracle_id(INTERPRET_ORACLE_ID)
        self.assertIsNotNone(goblin_db)
        self.assertIsNotNone(interpret_db)
        self.assertEqual(
            by_name["Goblin Psychopath"]["nodes"][0]["match"]["exact_material"],
            goblin_db.oracle_text,
        )
        self.assertIn(
            by_name["Interpret the Signs"]["nodes"][0]["match"]["exact_material"],
            interpret_db.oracle_text,
        )

        self.assertIn(GOBLIN_OP, self.registry.operations)
        self.assertIn(INTERPRET_OP, self.registry.operations)
        self.assertEqual(
            self.registry.handler_for_operation(GOBLIN_OP).capability,
            GOBLIN_CAPABILITY,
        )
        self.assertEqual(
            self.registry.handler_for_operation(INTERPRET_OP).capability,
            INTERPRET_CAPABILITY,
        )

    def test_mana_value_parser_p2_sb_288(self) -> None:
        self.assertEqual(_mana_value_from_cost(""), 0)
        self.assertEqual(_mana_value_from_cost("{3}{R}"), 4)
        self.assertEqual(_mana_value_from_cost("{5}{U}"), 6)
        self.assertEqual(_mana_value_from_cost("{X}{U}{U}"), 2)
        self.assertEqual(_mana_value_from_cost("{2/W}{R}"), 3)

    def test_goblin_psychopath_lose_redirects_once_p2_sb_288(self) -> None:
        state = _make_state(turn_sequence=3)
        goblin = _make_card(
            "101", "goblin_1", GOBLIN_ORACLE_ID, "Goblin Psychopath", "battlefield", "p1", "p1"
        )
        state.cards["101"] = goblin
        state.players["p1"].zones["battlefield"].append("101")
        sink = _FakeSink(state, self.db)

        item = StackItem(
            ref="trig_goblin",
            stack_id="1",
            label="Goblin Psychopath trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id="101",
            context={"effects": [{"op": GOBLIN_OP}]},
        )
        bound = bind_p2_b6_48_effect(sink, item, {"op": GOBLIN_OP})
        self.assertIsNotNone(bound)
        handler = self.registry.handler_for_operation(GOBLIN_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, bound, prep.request, {"outcome": "lose"})
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], GoblinPsychopathCoinFlipIntent)

        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(len(state.players["p1"].stats[GOBLIN_SHIELDS_KEY]), 1)

        # First combat damage event redirects 5 to p1 and consumes the shield.
        start_life = state.players["p1"].life
        recipient, amount, redirected = apply_goblin_psychopath_combat_damage_replacement(
            sink, goblin, "p2", 5, is_combat_damage=True
        )
        self.assertTrue(redirected)
        self.assertEqual(recipient, "p1")
        self.assertEqual(amount, 5)
        self.assertEqual(state.players["p1"].life, start_life - 5)

        # Second combat damage event does not redirect (CR 614.1a one-shot).
        recipient2, amount2, redirected2 = apply_goblin_psychopath_combat_damage_replacement(
            sink, goblin, "p2", 5, is_combat_damage=True
        )
        self.assertFalse(redirected2)
        self.assertEqual(recipient2, "p2")
        self.assertEqual(amount2, 5)

    def test_goblin_psychopath_win_and_zone_change_p2_sb_288(self) -> None:
        state = _make_state(turn_sequence=2)
        goblin = _make_card(
            "201", "goblin_2", GOBLIN_ORACLE_ID, "Goblin Psychopath", "battlefield", "p1", "p1"
        )
        state.cards["201"] = goblin
        sink = _FakeSink(state, self.db)

        # Win installs no shield.
        execute_creation_intent(
            sink, GoblinPsychopathCoinFlipIntent("p1", "goblin_2", "201", "win")
        )
        self.assertEqual(len(state.players["p1"].stats.get(GOBLIN_SHIELDS_KEY, [])), 0)
        self.assertEqual(state.players["p1"].stats[GOBLIN_STATS_KEY][-1]["outcome"], "win")

        # Lose then change object_id (CR 400.7) -> shield does not apply.
        execute_creation_intent(
            sink, GoblinPsychopathCoinFlipIntent("p1", "goblin_2", "201", "lose")
        )
        goblin_new = _make_card(
            "202", "goblin_2", GOBLIN_ORACLE_ID, "Goblin Psychopath", "battlefield", "p1", "p1"
        )
        _, _, redirected_new = apply_goblin_psychopath_combat_damage_replacement(
            sink, goblin_new, "p2", 5, is_combat_damage=True
        )
        self.assertFalse(redirected_new)

        # Non-combat damage does not consume shield.
        _, _, redirected_noncombat = apply_goblin_psychopath_combat_damage_replacement(
            sink, goblin, "p2", 5, is_combat_damage=False
        )
        self.assertFalse(redirected_noncombat)

        # Next turn does not apply shield.
        state.turn_sequence = 3
        _, _, redirected_next_turn = apply_goblin_psychopath_combat_damage_replacement(
            sink, goblin, "p2", 5, is_combat_damage=True
        )
        self.assertFalse(redirected_next_turn)

    def test_goblin_psychopath_illegal_choice_p2_sb_288(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        item = StackItem(
            ref="trig_bad",
            stack_id="2",
            label="Goblin Psychopath trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id="999",
            context={"effects": [{"op": GOBLIN_OP}]},
        )
        handler = self.registry.handler_for_operation(GOBLIN_OP)
        prep = handler.prepare(sink, item, {"op": GOBLIN_OP, "controller": "p1"})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, {"op": GOBLIN_OP, "controller": "p1"}, prep.request, {"outcome": "draw"})

    def test_interpret_the_signs_scry_reveal_draw_p2_sb_288(self) -> None:
        state = _make_state()
        # Library bottom -> top: [c_bot, c_goblin(MV 4), c_mid_goblin(MV 4), c_top_interpret(MV 6)]
        c_bot = _make_card("301", "c_301", GOBLIN_ORACLE_ID, "Goblin Psychopath", "library", "p1", "p1")
        c_a = _make_card("302", "c_302", GOBLIN_ORACLE_ID, "Goblin Psychopath", "library", "p1", "p1")
        c_b = _make_card("303", "c_303", GOBLIN_ORACLE_ID, "Goblin Psychopath", "library", "p1", "p1")
        c_c = _make_card("304", "c_304", INTERPRET_ORACLE_ID, "Interpret the Signs", "library", "p1", "p1")
        for c in (c_bot, c_a, c_b, c_c):
            state.cards[c.object_id] = c
        state.players["p1"].zones["library"] = ["301", "302", "303", "304"]
        sink = _FakeSink(state, self.db)

        item = StackItem(
            ref="spell_interpret",
            stack_id="3",
            label="Interpret the Signs",
            kind="spell",
            controller="p1",
            source_object_id="304",
            context={"effects": [{"op": INTERPRET_OP}]},
        )
        bound = bind_p2_b6_48_effect(sink, item, {"op": INTERPRET_OP})
        handler = self.registry.handler_for_operation(INTERPRET_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        # Top 3 in top-to-bottom order: c_304, c_303, c_302.
        self.assertEqual(prep.request.choice.legal_refs, ("c_304", "c_303", "c_302"))

        # Put c_304 on bottom, keep c_302 on top then c_303 -> reveal c_302 (MV 4) and draw 4.
        comp = handler.complete(
            sink,
            item,
            bound,
            prep.request,
            {"bottom_refs": ["c_304"], "top_order": ["c_302", "c_303"]},
        )
        self.assertEqual(len(comp.intents), 2)
        self.assertIsInstance(comp.intents[0], InterpretTheSignsScryIntent)
        self.assertIsInstance(comp.intents[1], InterpretTheSignsRevealDrawIntent)

        for intent in comp.intents:
            execute_creation_intent(sink, intent)

        rec = state.players["p1"].stats[INTERPRET_STATS_KEY][-1]
        self.assertEqual(rec["revealed_ref"], "c_302")
        self.assertEqual(rec["mana_value"], 4)
        self.assertEqual(len(rec["drawn_refs"]), 4)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 4)
        self.assertEqual(len(state.players["p1"].zones["library"]), 0)

    def test_interpret_the_signs_empty_library_p2_sb_288(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        item = StackItem(
            ref="spell_interpret_empty",
            stack_id="4",
            label="Interpret the Signs",
            kind="spell",
            controller="p1",
            source_object_id="400",
            context={"effects": [{"op": INTERPRET_OP}]},
        )
        handler = self.registry.handler_for_operation(INTERPRET_OP)
        prep = handler.prepare(sink, item, {"op": INTERPRET_OP, "controller": "p1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertFalse(prep.continuation_effect)

        execute_creation_intent(sink, InterpretTheSignsRevealDrawIntent("p1", "spell_interpret_empty"))
        rec = state.players["p1"].stats[INTERPRET_STATS_KEY][-1]
        self.assertIsNone(rec["revealed_ref"])
        self.assertEqual(rec["mana_value"], 0)
        self.assertEqual(rec["drawn_refs"], [])


if __name__ == "__main__":
    unittest.main()
