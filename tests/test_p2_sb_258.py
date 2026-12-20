"""Tests for P2 Stage B batch ``p2-sb-258`` (bundle ``p2-b6-18``).

Covers:
1. Faerie Slumber Party (``48ee9007-2d1c-446f-aee3-795d23028e06``)
2. Ill-Timed Explosion (``6e3b3a3f-e32f-4c72-a9fb-dd1e877876b6``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_faerie_ill_runtime import (
    FAERIE_SLUMBER_PARTY_EVENT,
    FAERIE_SLUMBER_PARTY_OP,
    FAERIE_TOKEN_STATS_KEY,
    ILL_TIMED_EXPLOSION_DISCARD_OP,
    ILL_TIMED_EXPLOSION_DRAW_EVENT,
    ILL_TIMED_EXPLOSION_EVENT,
    ILL_TIMED_EXPLOSION_OP,
    ILL_TIMED_EXPLOSION_STATS_KEY,
    FaerieSlumberPartyIntent,
    IllTimedExplosionDiscardIntent,
    IllTimedExplosionDrawIntent,
    legal_battlefield_creatures,
    legal_hand_cards,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

FAERIE_SLUMBER_PARTY_ORACLE_ID = "48ee9007-2d1c-446f-aee3-795d23028e06"
ILL_TIMED_EXPLOSION_ORACLE_ID = "6e3b3a3f-e32f-4c72-a9fb-dd1e877876b6"
BEAR_ORACLE_ID = "00000000-0000-0000-0000-000000000201"
LAND_ORACLE_ID = "00000000-0000-0000-0000-000000000202"
SPELL_ORACLE_ID = "00000000-0000-0000-0000-000000000203"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        event_id = len(self.state.events) + 1
        self.state.events.append(
            Event(
                event_id=event_id,
                revision=event_id,
                turn_sequence=self.state.turn_sequence,
                active_player="p1",
                phase="main1",
                step="main",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    cards: list[CardInstance],
    *,
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    turn_sequence: int = 4,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    card_map: dict[str, CardInstance] = {}
    for c in cards:
        card_map[c.object_id] = c
        players[c.controller].zones.setdefault(c.zone, []).append(c.object_id)
    return GameState(
        game_id="test_p2_sb_258",
        config=GameConfig(seed=258),
        players=players,
        turn_order=list(seats),
        cards=card_map,
        deck_names={seat: f"d_{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _make_card(
    oid: str,
    ref: str,
    name: str,
    oracle_id: str,
    controller: str,
    *,
    owner: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Bear",
    power: int | None = 2,
    toughness: int | None = 2,
    mana_value: int | None = None,
    phased_out: bool = False,
) -> CardInstance:
    ann: dict = {"type_line": type_line}
    if power is not None:
        ann["power"] = power
    if toughness is not None:
        ann["toughness"] = toughness
    if mana_value is not None:
        ann["mana_value"] = mana_value
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner or controller,
        controller=controller,
    )
    if phased_out:
        card.phased_out = True
    return card


def _make_stack_item(
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    op: str,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=stack_id,
        context={"effects": [{"op": op, "controller": controller, "source_ref": ref}]},
    )


class TestP2Sb258(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_registry_p2_sb_258(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_18.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Faerie Slumber Party", by_name)
        self.assertIn("Ill-Timed Explosion", by_name)

        for name, oracle_id in (
            ("Faerie Slumber Party", FAERIE_SLUMBER_PARTY_ORACLE_ID),
            ("Ill-Timed Explosion", ILL_TIMED_EXPLOSION_ORACLE_ID),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, oracle_id)
            expected_text = rec.oracle_text.strip()
            actual_text = by_name[name]["nodes"][0]["match"]["exact_material"]
            self.assertEqual(actual_text, expected_text)

        self.assertIn(FAERIE_SLUMBER_PARTY_OP, self.registry.operations)
        self.assertIn(ILL_TIMED_EXPLOSION_OP, self.registry.operations)
        self.assertIn(ILL_TIMED_EXPLOSION_DISCARD_OP, self.registry.operations)

    def test_stack_effect_binding_p2_sb_258(self) -> None:
        item_fsp = _make_stack_item(
            "s1", "stk_fsp", "Faerie Slumber Party", "p1", FAERIE_SLUMBER_PARTY_OP
        )
        _, bound_fsp = _bind_original_occurrence_result(
            SimpleNamespace(), item_fsp, {"op": FAERIE_SLUMBER_PARTY_OP}
        )
        self.assertEqual(bound_fsp["op"], FAERIE_SLUMBER_PARTY_OP)
        self.assertEqual(bound_fsp["controller"], "p1")

        item_ite = _make_stack_item(
            "s2", "stk_ite", "Ill-Timed Explosion", "p1", ILL_TIMED_EXPLOSION_OP
        )
        _, bound_ite = _bind_original_occurrence_result(
            SimpleNamespace(), item_ite, {"op": ILL_TIMED_EXPLOSION_OP}
        )
        self.assertEqual(bound_ite["op"], ILL_TIMED_EXPLOSION_OP)
        self.assertEqual(bound_ite["controller"], "p1")

    def test_faerie_slumber_party_bounces_all_and_counts_opponents_p2_sb_258(self) -> None:
        own_bear = _make_card("1", "obj_p1_bear", "Bear", BEAR_ORACLE_ID, "p1")
        p2_bear_a = _make_card("2", "obj_p2_bear_a", "Bear", BEAR_ORACLE_ID, "p2")
        p2_bear_b = _make_card("3", "obj_p2_bear_b", "Bear", BEAR_ORACLE_ID, "p2")
        p3_bear = _make_card("4", "obj_p3_bear", "Bear", BEAR_ORACLE_ID, "p3")
        p2_artifact = _make_card(
            "5",
            "obj_p2_sol",
            "Sol Ring",
            LAND_ORACLE_ID,
            "p2",
            type_line="Artifact",
            power=None,
            toughness=None,
        )
        p2_stolen = _make_card(
            "6",
            "obj_stolen",
            "Stolen Bear",
            BEAR_ORACLE_ID,
            "p2",
            owner="p1",
        )
        state = _make_state(
            [own_bear, p2_bear_a, p2_bear_b, p3_bear, p2_artifact, p2_stolen],
            seats=("p1", "p2", "p3", "p4"),
            turn_sequence=5,
        )
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "10", "stk_fsp_1", "Faerie Slumber Party", "p1", FAERIE_SLUMBER_PARTY_OP
        )

        handler = self.registry.handler_for_operation(FAERIE_SLUMBER_PARTY_OP)
        effect = {"op": FAERIE_SLUMBER_PARTY_OP, "controller": "p1", "source_ref": "stk_fsp_1"}
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(sink, item, effect, prep.request, "resolve")
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, FaerieSlumberPartyIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["returned_count"], 5)
        self.assertEqual(details["qualifying_opponents"], ["p2", "p3"])
        self.assertEqual(details["tokens_created_count"], 4)

        self.assertEqual(own_bear.zone, "hand")
        self.assertEqual(p2_bear_a.zone, "hand")
        self.assertEqual(p2_bear_b.zone, "hand")
        self.assertEqual(p3_bear.zone, "hand")
        # Owner-based return: p2-controlled bear owned by p1 returns to p1's hand.
        self.assertEqual(p2_stolen.zone, "hand")
        self.assertEqual(p2_stolen.controller, "p1")
        # Noncreature artifact remains on the battlefield.
        self.assertEqual(p2_artifact.zone, "battlefield")

        tokens = [
            state.cards[oid]
            for oid in state.players["p1"].zones["battlefield"]
            if state.cards[oid].is_token
        ]
        self.assertEqual(len(tokens), 4)
        for tok in tokens:
            self.assertEqual(tok.printed_name, "Faerie")
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
            self.assertEqual(tok.annotations["colors"], ["U"])
            self.assertIn("flying", tok.annotations["keywords"])
            self.assertTrue(tok.annotations["can_block_only_flying"])

        self.assertEqual(len(state.players["p1"].stats[FAERIE_TOKEN_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, FAERIE_SLUMBER_PARTY_EVENT)

    def test_faerie_slumber_party_no_opponent_creatures_p2_sb_258(self) -> None:
        own_bear = _make_card("1", "obj_p1_bear", "Bear", BEAR_ORACLE_ID, "p1")
        phased_opp = _make_card(
            "2", "obj_p2_phased", "Bear", BEAR_ORACLE_ID, "p2", phased_out=True
        )
        state = _make_state([own_bear, phased_opp], seats=("p1", "p2"), turn_sequence=3)
        sink = _FakeSink(state, self.db)
        self.assertEqual(legal_battlefield_creatures(sink), ("obj_p1_bear",))

        _, details = execute_creation_intent(
            sink,
            FaerieSlumberPartyIntent(controller="p1", source_ref="stk_fsp_2", turn_sequence=3),
        )
        self.assertEqual(details["returned_count"], 1)
        self.assertEqual(details["qualifying_opponents"], [])
        self.assertEqual(details["tokens_created_count"], 0)
        self.assertEqual(own_bear.zone, "hand")
        self.assertEqual(phased_opp.zone, "battlefield")

    def test_ill_timed_explosion_draw_discard_two_and_damage_p2_sb_258(self) -> None:
        lib_1 = _make_card(
            "1", "obj_lib_1", "Mountain", LAND_ORACLE_ID, "p1", zone="library", type_line="Basic Land — Mountain", power=None, toughness=None, mana_value=0
        )
        lib_2 = _make_card(
            "2", "obj_lib_2", "Fireball", SPELL_ORACLE_ID, "p1", zone="library", type_line="Sorcery", power=None, toughness=None, mana_value=5
        )
        hand_a = _make_card(
            "3", "obj_hand_a", "Opt", SPELL_ORACLE_ID, "p1", zone="hand", type_line="Instant", power=None, toughness=None, mana_value=1
        )
        c_p1 = _make_card("4", "obj_c_p1", "Bear", BEAR_ORACLE_ID, "p1")
        c_p2 = _make_card("5", "obj_c_p2", "Hill Giant", BEAR_ORACLE_ID, "p2", power=3, toughness=3)
        state = _make_state([lib_1, lib_2, hand_a, c_p1, c_p2], seats=("p1", "p2"), turn_sequence=4)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "20", "stk_ite_1", "Ill-Timed Explosion", "p1", ILL_TIMED_EXPLOSION_OP
        )

        # Step 1: resolve draw intent
        h1 = self.registry.handler_for_operation(ILL_TIMED_EXPLOSION_OP)
        effect1 = {"op": ILL_TIMED_EXPLOSION_OP, "controller": "p1", "source_ref": "stk_ite_1"}
        prep1 = h1.prepare(sink, item, effect1)
        comp1 = h1.complete(sink, item, effect1, prep1.request, "resolve")
        self.assertEqual(len(comp1.intents), 1)
        self.assertIsInstance(comp1.intents[0], IllTimedExplosionDrawIntent)
        self.assertEqual(len(comp1.prepend_effects), 1)
        _, draw_details = execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(draw_details["drawn_count"], 2)
        self.assertEqual(state.events[-1].code, ILL_TIMED_EXPLOSION_DRAW_EVENT)
        self.assertEqual(
            legal_hand_cards(sink, "p1"), ("obj_hand_a", "obj_lib_1", "obj_lib_2")
        )

        # Step 2: optional discard of exactly 2 distinct cards
        effect2 = dict(comp1.prepend_effects[0])
        h2 = self.registry.handler_for_operation(ILL_TIMED_EXPLOSION_DISCARD_OP)
        prep2 = h2.prepare(sink, item, effect2)
        self.assertIsNotNone(prep2.request)

        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, effect2, prep2.request, ["obj_lib_2"])
        with self.assertRaises(SemanticChoiceError):
            h2.complete(sink, item, effect2, prep2.request, ["obj_lib_2", "obj_lib_2"])

        comp2 = h2.complete(
            sink, item, effect2, prep2.request, ["obj_lib_1", "obj_lib_2"]
        )
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], IllTimedExplosionDiscardIntent)

        _, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertTrue(details["did_discard_two"])
        self.assertEqual(details["x_value"], 5)
        self.assertEqual(lib_1.zone, "graveyard")
        self.assertEqual(lib_2.zone, "graveyard")
        self.assertEqual(hand_a.zone, "hand")
        self.assertEqual(c_p1.marked_damage, 5)
        self.assertEqual(c_p2.marked_damage, 5)
        self.assertEqual(len(state.players["p1"].stats[ILL_TIMED_EXPLOSION_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, ILL_TIMED_EXPLOSION_EVENT)

    def test_ill_timed_explosion_decline_or_small_hand_p2_sb_258(self) -> None:
        hand_a = _make_card(
            "1", "obj_hand_a", "Opt", SPELL_ORACLE_ID, "p1", zone="hand", type_line="Instant", power=None, toughness=None, mana_value=3
        )
        hand_b = _make_card(
            "2", "obj_hand_b", "Consider", SPELL_ORACLE_ID, "p1", zone="hand", type_line="Instant", power=None, toughness=None, mana_value=2
        )
        c_p2 = _make_card("3", "obj_c_p2", "Bear", BEAR_ORACLE_ID, "p2")
        state = _make_state([hand_a, hand_b, c_p2], seats=("p1", "p2"), turn_sequence=4)
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            "21", "stk_ite_2", "Ill-Timed Explosion", "p1", ILL_TIMED_EXPLOSION_OP
        )

        h2 = self.registry.handler_for_operation(ILL_TIMED_EXPLOSION_DISCARD_OP)
        effect2 = {
            "op": ILL_TIMED_EXPLOSION_DISCARD_OP,
            "controller": "p1",
            "source_ref": "stk_ite_2",
        }
        prep2 = h2.prepare(sink, item, effect2)
        comp2 = h2.complete(sink, item, effect2, prep2.request, [])
        _, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertFalse(details["did_discard_two"])
        self.assertEqual(details["x_value"], 0)
        self.assertEqual(hand_a.zone, "hand")
        self.assertEqual(hand_b.zone, "hand")
        self.assertEqual(c_p2.marked_damage, 0)

        # Fewer than 2 cards in hand -> auto_continue with empty FrozenMap continuation
        state2 = _make_state([hand_a, c_p2], seats=("p1", "p2"), turn_sequence=4)
        sink2 = _FakeSink(state2, self.db)
        prep_small = h2.prepare(sink2, item, effect2)
        self.assertIsNone(prep_small.request)
        self.assertIsNotNone(prep_small.auto_continue)
        self.assertFalse(prep_small.continuation_effect)


if __name__ == "__main__":
    unittest.main()
