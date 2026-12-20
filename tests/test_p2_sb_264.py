"""Tests for P2 Stage B batch ``p2-sb-264`` (bundle ``p2-b6-24``).

Cards:
1. Rooftop Bypass (``ba0d177f-c8e9-4db3-b5cf-40ed2b63e111``)
2. Afterlife Insurance (``05501e88-d4c3-4474-92a9-c02ab15b107b``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.tokens_counters_rooftop_afterlife_runtime import (
    AFTERLIFE_INSURANCE_CAPABILITY,
    AFTERLIFE_INSURANCE_EVENT,
    AFTERLIFE_INSURANCE_OP,
    AFTERLIFE_INSURANCE_ORACLE_ID,
    AFTERLIFE_INSURANCE_STATS_KEY,
    AFTERLIFE_INSURANCE_TOKEN_EVENT,
    ROOFTOP_BYPASS_CAPABILITY,
    ROOFTOP_BYPASS_EVENT,
    ROOFTOP_BYPASS_OP,
    ROOFTOP_BYPASS_ORACLE_ID,
    AfterlifeInsuranceIntent,
    RooftopBypassIntent,
    afterlife_value_for_card,
    bind_p2_b6_24_effect,
    resolve_afterlife_death_triggers,
    rooftop_bypass_trigger_batches,
)
from tests.common import resolve_pinned_card_db

SPEC_PATH = (
    pathlib.Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b6_24.json"
)


class _DummySink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._event_seq = 0

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self._event_seq += 1
        self.state.events.append(
            Event(
                event_id=self._event_seq,
                revision=self._event_seq,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _build_state(card_db: CardDatabase) -> GameState:
    p1 = PlayerState(seat="p1", name="p1", in_game=True)
    p2 = PlayerState(seat="p2", name="p2", in_game=True)
    p3 = PlayerState(seat="p3", name="p3", in_game=True)
    for p in (p1, p2, p3):
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("stack", [])
    return GameState(
        game_id="test_p2_sb_264",
        config=GameConfig(seed=264),
        players={"p1": p1, "p2": p2, "p3": p3},
        turn_order=["p1", "p2", "p3"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2", "p3": "d3"},
        commander_oracle_ids={"p1": [], "p2": [], "p3": []},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=1,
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
    controller: str,
    is_token: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=controller,
        is_token=is_token,
        entered_battlefield_turn_sequence=state.turn_sequence,
    )
    state.cards[object_id] = card
    state.players[owner if zone == "library" else controller].zones.setdefault(zone, []).append(
        object_id
    )
    return card


class TestP2Sb264(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_264(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            for node in handler["nodes"]:
                raw = json.dumps(node)
                self.assertNotIn("oracle_id", raw)
                self.assertNotIn("oracle_text_hash", raw)

        registry = default_semantic_choice_registry()
        self.assertIn(ROOFTOP_BYPASS_OP, registry.operations)
        self.assertIn(AFTERLIFE_INSURANCE_OP, registry.operations)

        rb_handler = registry.handler_for_operation(ROOFTOP_BYPASS_OP)
        ai_handler = registry.handler_for_operation(AFTERLIFE_INSURANCE_OP)
        self.assertIn(ROOFTOP_BYPASS_CAPABILITY, rb_handler.capability_dependencies)
        self.assertIn(AFTERLIFE_INSURANCE_CAPABILITY, ai_handler.capability_dependencies)

        rb_rec = self.card_db.by_oracle_id(ROOFTOP_BYPASS_ORACLE_ID)
        ai_rec = self.card_db.by_oracle_id(AFTERLIFE_INSURANCE_ORACLE_ID)
        self.assertEqual(rb_rec.name, "Rooftop Bypass")
        self.assertEqual(ai_rec.name, "Afterlife Insurance")

    def test_rooftop_bypass_groups_nontoken_combat_damage_and_creates_assassin_p2_sb_264(
        self,
    ) -> None:
        state = _build_state(self.card_db)
        sink = _DummySink(state, self.card_db)
        rb = _add_card(
            state,
            object_id="1",
            ref="rb_1",
            oracle_id=ROOFTOP_BYPASS_ORACLE_ID,
            printed_name="Rooftop Bypass",
            zone="battlefield",
            owner="p1",
            controller="p1",
        )
        c1 = _add_card(
            state,
            object_id="2",
            ref="c_1",
            oracle_id="token:test:rogue1",
            printed_name="Rogue A",
            zone="battlefield",
            owner="p1",
            controller="p1",
            is_token=False,
            annotations={"types": ["creature"], "subtypes": ["rogue"]},
        )
        c2 = _add_card(
            state,
            object_id="3",
            ref="c_2",
            oracle_id="token:test:rogue2",
            printed_name="Rogue B",
            zone="battlefield",
            owner="p1",
            controller="p1",
            is_token=False,
            annotations={"types": ["creature"], "subtypes": ["rogue"]},
        )
        tok = _add_card(
            state,
            object_id="4",
            ref="tok_1",
            oracle_id="token:test:assassin",
            printed_name="Token Creature",
            zone="battlefield",
            owner="p1",
            controller="p1",
            is_token=True,
            annotations={"types": ["creature"], "is_token": True},
        )

        # Two nontoken creatures hit p2 (one batch -> one trigger), token hits p3 (ignored)
        batches = rooftop_bypass_trigger_batches(
            sink,
            "p1",
            [
                {"source_ref": c1.ref, "damaged_player": "p2", "amount": 2, "is_combat": True},
                {"source_ref": c2.ref, "damaged_player": "p2", "amount": 1, "is_combat": True},
                {"source_ref": tok.ref, "damaged_player": "p3", "amount": 1, "is_combat": True},
                {"source_ref": c1.ref, "damaged_player": "p3", "amount": 3, "is_combat": False},
            ],
        )
        self.assertEqual(batches, {"p2": (c1.ref, c2.ref)})

        item = StackItem(
            ref="stk_rb_1",
            stack_id="1",
            label="Rooftop Bypass trigger",
            kind="trigger",
            controller="p1",
            source_object_id=rb.object_id,
            context={"effects": [{"op": ROOFTOP_BYPASS_OP}]},
            card_object_id=None,
        )
        bound = bind_p2_b6_24_effect(
            sink,
            item,
            {
                "op": ROOFTOP_BYPASS_OP,
                "damaged_player": "p2",
                "dealer_refs": list(batches["p2"]),
            },
        )
        self.assertIsNotNone(bound)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ROOFTOP_BYPASS_OP)
        prep = handler.prepare(
            sink,
            controller="p1",
            stack_ref=item.ref,
            effect=bound,
            source_ref=rb.ref,
        )
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(
            sink,
            controller="p1",
            stack_ref=item.ref,
            effect=prep.continuation_effect,
            source_ref=rb.ref,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], RooftopBypassIntent)

        controller, result = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(controller, "p1")
        token_id = result["created_token_id"]
        token = state.cards[token_id]
        self.assertTrue(token.is_token)
        self.assertEqual(token.printed_name, "Assassin")
        self.assertEqual(token.annotations["power"], 1)
        self.assertEqual(token.annotations["toughness"], 1)
        self.assertEqual(token.annotations["colors"], ["B"])
        self.assertEqual(token.annotations["subtypes"], ["assassin"])
        self.assertIn("menace", token.annotations["keywords"])
        self.assertTrue(any(e.code == ROOFTOP_BYPASS_EVENT for e in state.events))

    def test_rooftop_bypass_skips_token_only_dealers_p2_sb_264(self) -> None:
        state = _build_state(self.card_db)
        sink = _DummySink(state, self.card_db)
        tok = _add_card(
            state,
            object_id="10",
            ref="tok_only",
            oracle_id="token:test:only",
            printed_name="Spirit",
            zone="battlefield",
            owner="p1",
            controller="p1",
            is_token=True,
            annotations={"types": ["creature"], "is_token": True},
        )
        intent = RooftopBypassIntent(
            controller="p1",
            source_ref="rb_1",
            stack_ref="stk_rb_2",
            damaged_player="p2",
            dealer_refs=(tok.ref,),
        )
        _controller, result = execute_creation_intent(sink, intent)
        self.assertTrue(result["skipped"])
        self.assertIsNone(result["created_token_ref"])

    def test_afterlife_insurance_grants_afterlife_draws_and_creates_spirit_p2_sb_264(
        self,
    ) -> None:
        state = _build_state(self.card_db)
        sink = _DummySink(state, self.card_db)
        ai_card = _add_card(
            state,
            object_id="20",
            ref="ai_1",
            oracle_id=AFTERLIFE_INSURANCE_ORACLE_ID,
            printed_name="Afterlife Insurance",
            zone="stack",
            owner="p1",
            controller="p1",
        )
        bear = _add_card(
            state,
            object_id="21",
            ref="bear_1",
            oracle_id="token:test:bear",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            controller="p1",
            annotations={"types": ["creature"], "subtypes": ["bear"]},
        )
        opp_bear = _add_card(
            state,
            object_id="22",
            ref="bear_2",
            oracle_id="token:test:opp_bear",
            printed_name="Opponent Bear",
            zone="battlefield",
            owner="p2",
            controller="p2",
            annotations={"types": ["creature"], "subtypes": ["bear"]},
        )
        lib_card = _add_card(
            state,
            object_id="23",
            ref="lib_1",
            oracle_id="token:test:draw",
            printed_name="Drawn Card",
            zone="library",
            owner="p1",
            controller="p1",
        )

        item = StackItem(
            ref="stk_ai_1",
            stack_id="2",
            label="Afterlife Insurance",
            kind="spell",
            controller="p1",
            source_object_id=ai_card.object_id,
            context={"effects": [{"op": AFTERLIFE_INSURANCE_OP}]},
        )
        bound = bind_p2_b6_24_effect(sink, item, {"op": AFTERLIFE_INSURANCE_OP})
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(AFTERLIFE_INSURANCE_OP)
        prep = handler.prepare(
            sink,
            controller="p1",
            stack_ref=item.ref,
            effect=bound,
            source_ref=ai_card.ref,
        )
        comp = handler.complete(
            sink,
            controller="p1",
            stack_ref=item.ref,
            effect=prep.continuation_effect,
            source_ref=ai_card.ref,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], AfterlifeInsuranceIntent)

        controller, result = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(controller, "p1")
        self.assertEqual(result["drawn_ref"], lib_card.ref)
        self.assertIn(lib_card.object_id, state.players["p1"].zones["hand"])
        self.assertEqual(afterlife_value_for_card(sink, bear), 1)
        self.assertEqual(afterlife_value_for_card(sink, opp_bear), 0)
        self.assertEqual(afterlife_value_for_card(sink, bear, turn_sequence=2), 0)
        self.assertIn(AFTERLIFE_INSURANCE_STATS_KEY, state.players["p1"].stats)
        self.assertTrue(any(e.code == AFTERLIFE_INSURANCE_EVENT for e in state.events))

        # Trigger afterlife death on bear during turn 1
        created = resolve_afterlife_death_triggers(sink, "p1", bear, turn_sequence=1)
        self.assertEqual(len(created), 1)
        spirit = next(c for c in state.cards.values() if c.ref == created[0])
        self.assertTrue(spirit.is_token)
        self.assertEqual(spirit.printed_name, "Spirit")
        self.assertEqual(spirit.annotations["power"], 1)
        self.assertEqual(spirit.annotations["toughness"], 1)
        self.assertEqual(spirit.annotations["colors"], ["W", "B"])
        self.assertEqual(spirit.annotations["subtypes"], ["spirit"])
        self.assertIn("flying", spirit.annotations["keywords"])
        self.assertTrue(any(e.code == AFTERLIFE_INSURANCE_TOKEN_EVENT for e in state.events))


if __name__ == "__main__":
    unittest.main()
