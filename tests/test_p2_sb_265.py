"""Unit tests for P2 Stage B batch ``p2-sb-265`` (bundle ``p2-b6-25``).

Cards covered:
1. Tribune of Rot (``cd1b3ef3-73ac-4f06-8cfb-5f2388481379``)
2. Boros Strike-Captain (``30b20932-0d9a-447f-b934-1daa8c44a678``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_12_runtime import (
    BOROS_STRIKE_CAPTAIN_OP,
    BOROS_STRIKE_CAPTAIN_ORACLE_ID,
    BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY,
    TRIBUNE_OF_ROT_OP,
    TRIBUNE_OF_ROT_ORACLE_ID,
    BorosStrikeCaptainIntent,
    TribuneOfRotIntent,
    can_play_boros_strike_captain_exiled_card,
    get_strike_captain_riders,
    mark_boros_strike_captain_card_played,
    record_attack_declaration,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db


REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_25.json"


class _FakeHost:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        from quorune.model import Event

        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=actor,
                phase="combat",
                step="declare_attackers",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(turn_sequence: int = 1) -> GameState:
    p1 = PlayerState(seat="P1", name="P1", in_game=True)
    p2 = PlayerState(seat="P2", name="P2", in_game=True)
    for player in (p1, p2):
        player.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "stack": [],
            "command": [],
        }
    return GameState(
        game_id="test_p2_sb_265_game",
        config=GameConfig(seed=42),
        players={"P1": p1, "P2": p2},
        turn_order=["P1", "P2"],
        cards={},
        deck_names={"P1": "Deck1", "P2": "Deck2"},
        commander_oracle_ids={"P1": (), "P2": ()},
        current_turn=None,
        last_normal_turn_player=None,
        turn_sequence=turn_sequence,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str = "P1",
    controller: str | None = None,
    type_line: str = "",
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line} if type_line else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[owner if zone in ("library", "graveyard", "hand", "exile") else ctrl].zones[zone].append(object_id)
    return card


def _make_trigger_item(stack_id: str, ref: str, controller: str, source_object_id: str, op: str) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=ref,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context={"effects": [{"op": op, "player": "$controller"}]},
    )


class TestP2SB265(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_registration_p2_sb_265(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        for name, oid in (
            ("Tribune of Rot", TRIBUNE_OF_ROT_ORACLE_ID),
            ("Boros Strike-Captain", BOROS_STRIKE_CAPTAIN_ORACLE_ID),
        ):
            self.assertIn(name, by_name)
            handler = by_name[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            db_card = self.db.by_oracle_id(oid)
            self.assertIsNotNone(db_card)
            exact = handler["nodes"][0]["match"]["exact_material"]
            self.assertEqual(exact, db_card.oracle_text)

        registry = default_semantic_choice_registry()
        self.assertIn(TRIBUNE_OF_ROT_OP, registry.operations)
        self.assertIn(BOROS_STRIKE_CAPTAIN_OP, registry.operations)
        self.assertIsNotNone(registry.handler_for_operation(TRIBUNE_OF_ROT_OP))
        self.assertIsNotNone(registry.handler_for_operation(BOROS_STRIKE_CAPTAIN_OP))

    def test_tribune_of_rot_mills_two_and_creates_saprolings_for_creatures_p2_sb_265(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        tribune = _add_card(
            state,
            object_id="1",
            ref="tribune-1",
            oracle_id=TRIBUNE_OF_ROT_ORACLE_ID,
            name="Tribune of Rot",
            zone="battlefield",
            type_line="Creature — Elf Shaman",
        )
        # Bottom card stays in library; top 2 are both creatures (library[-1] is top).
        bottom = _add_card(
            state,
            object_id="2",
            ref="lib-bottom",
            oracle_id="00000000-0000-0000-0000-000000000001",
            name="Bottom Land",
            zone="library",
            type_line="Basic Land — Forest",
        )
        c1 = _add_card(
            state,
            object_id="3",
            ref="lib-creature-1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            name="Creature One",
            zone="library",
            type_line="Creature — Bear",
        )
        c2 = _add_card(
            state,
            object_id="4",
            ref="lib-creature-2",
            oracle_id="00000000-0000-0000-0000-000000000003",
            name="Creature Two",
            zone="library",
            type_line="Artifact Creature — Construct",
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TRIBUNE_OF_ROT_OP)
        item = _make_trigger_item("10", "trig-tribune", "P1", tribune.object_id, TRIBUNE_OF_ROT_OP)
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertTrue(prep.continuation_effect)

        comp = handler.complete(host, item, prep.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], TribuneOfRotIntent)
        res = execute_creation_intent(host, comp.intents[0])

        self.assertEqual(state.players["P1"].zones["library"], [bottom.object_id])
        self.assertEqual(set(state.players["P1"].zones["graveyard"]), {c1.object_id, c2.object_id})
        self.assertEqual(res["tokens_created"], 2)
        tokens = [
            state.cards[oid]
            for oid in state.players["P1"].zones["battlefield"]
            if state.cards[oid].is_token
        ]
        self.assertEqual(len(tokens), 2)
        for tok in tokens:
            self.assertEqual(tok.printed_name, "Saproling")
            self.assertEqual(tok.annotations["power"], 1)
            self.assertEqual(tok.annotations["toughness"], 1)
            self.assertEqual(tok.annotations["colors"], ["G"])
            self.assertEqual(tok.controller, "P1")

    def test_tribune_of_rot_mixed_and_noncreature_mill_p2_sb_265(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        tribune = _add_card(
            state,
            object_id="1",
            ref="tribune-1",
            oracle_id=TRIBUNE_OF_ROT_ORACLE_ID,
            name="Tribune of Rot",
            zone="battlefield",
            type_line="Creature — Elf Shaman",
        )
        _add_card(
            state,
            object_id="2",
            ref="inst-1",
            oracle_id="00000000-0000-0000-0000-000000000010",
            name="Instant One",
            zone="library",
            type_line="Instant",
        )
        _add_card(
            state,
            object_id="3",
            ref="sorc-1",
            oracle_id="00000000-0000-0000-0000-000000000011",
            name="Sorcery One",
            zone="library",
            type_line="Sorcery",
        )
        _add_card(
            state,
            object_id="4",
            ref="creat-1",
            oracle_id="00000000-0000-0000-0000-000000000012",
            name="Elf One",
            zone="library",
            type_line="Creature — Elf",
        )

        # First trigger: top 2 are creat-1 and sorc-1 -> 1 Saproling.
        res1 = execute_creation_intent(host, TribuneOfRotIntent(controller="P1", source_ref=tribune.ref))
        self.assertEqual(res1["tokens_created"], 1)
        self.assertEqual(len(res1["milled_refs"]), 2)

        # Second trigger: only inst-1 remains -> 0 Saprolings.
        res2 = execute_creation_intent(host, TribuneOfRotIntent(controller="P1", source_ref=tribune.ref))
        self.assertEqual(res2["milled_refs"], ["inst-1"])
        self.assertEqual(res2["tokens_created"], 0)

    def test_tribune_of_rot_empty_library_and_db_type_lookup_p2_sb_265(self) -> None:
        state = _make_state()
        host = _FakeHost(state, self.db)
        tribune = _add_card(
            state,
            object_id="1",
            ref="tribune-1",
            oracle_id=TRIBUNE_OF_ROT_ORACLE_ID,
            name="Tribune of Rot",
            zone="battlefield",
        )
        # Empty library does not fail.
        empty_res = execute_creation_intent(host, TribuneOfRotIntent(controller="P1", source_ref=tribune.ref))
        self.assertEqual(empty_res["milled_refs"], [])
        self.assertEqual(empty_res["tokens_created"], 0)

        # Library card without type_line annotation resolves via card_db.by_oracle_id.
        _add_card(
            state,
            object_id="2",
            ref="db-creature",
            oracle_id=BOROS_STRIKE_CAPTAIN_ORACLE_ID,
            name="Boros Strike-Captain",
            zone="library",
        )
        res = execute_creation_intent(host, TribuneOfRotIntent(controller="P1", source_ref=tribune.ref))
        self.assertEqual(res["tokens_created"], 1)
        self.assertEqual(res["milled_creature_refs"], ["db-creature"])

    def test_boros_strike_captain_battalion_exiles_and_grants_permission_p2_sb_265(self) -> None:
        state = _make_state(turn_sequence=2)
        host = _FakeHost(state, self.db)
        captain = _add_card(
            state,
            object_id="1",
            ref="captain-1",
            oracle_id=BOROS_STRIKE_CAPTAIN_ORACLE_ID,
            name="Boros Strike-Captain",
            zone="battlefield",
            type_line="Creature — Minotaur Soldier",
        )
        top_card = _add_card(
            state,
            object_id="2",
            ref="top-spell",
            oracle_id="00000000-0000-0000-0000-000000000020",
            name="Lightning Bolt",
            zone="library",
            type_line="Instant",
        )

        record_attack_declaration(host, "P1", ("captain-1", "ally-1", "ally-2"), turn_sequence=2)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BOROS_STRIKE_CAPTAIN_OP)
        item = _make_trigger_item("20", "trig-captain", "P1", captain.object_id, BOROS_STRIKE_CAPTAIN_OP)
        _, bound = _bind_original_occurrence_result(host, item, item.context["effects"][0])
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertTrue(prep.continuation_effect)

        comp = handler.complete(host, item, prep.continuation_effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], BorosStrikeCaptainIntent)
        res = execute_creation_intent(host, comp.intents[0])

        self.assertTrue(res["battalion_met"])
        self.assertEqual(res["exiled_ref"], top_card.ref)
        self.assertEqual(top_card.zone, "exile")
        self.assertIn(top_card.object_id, state.players["P1"].zones["exile"])
        riders = get_strike_captain_riders(host, "P1")
        self.assertEqual(len(riders), 1)
        self.assertEqual(riders[0]["card_ref"], top_card.ref)
        self.assertIn(BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY, state.players["P1"].stats)

        # Playable on turn 2 (3 attackers recorded).
        self.assertTrue(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref, turn_sequence=2))

        # Not playable on turn 3 before attacking with 3+ creatures.
        state.turn_sequence = 3
        self.assertFalse(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref))
        record_attack_declaration(host, "P1", ("captain-1", "ally-1"), turn_sequence=3)
        self.assertFalse(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref))

        # Playable on turn 4 when attacking with 3+ creatures.
        state.turn_sequence = 4
        record_attack_declaration(host, "P1", ("a1", "a2", "a3"), turn_sequence=4)
        self.assertTrue(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref))

    def test_boros_strike_captain_below_threshold_does_not_exile_p2_sb_265(self) -> None:
        state = _make_state(turn_sequence=1)
        host = _FakeHost(state, self.db)
        captain = _add_card(
            state,
            object_id="1",
            ref="captain-1",
            oracle_id=BOROS_STRIKE_CAPTAIN_ORACLE_ID,
            name="Boros Strike-Captain",
            zone="battlefield",
        )
        top_card = _add_card(
            state,
            object_id="2",
            ref="top-card",
            oracle_id="00000000-0000-0000-0000-000000000021",
            name="Plains",
            zone="library",
            type_line="Basic Land — Plains",
        )
        record_attack_declaration(host, "P1", ("captain-1", "ally-1"), turn_sequence=1)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BOROS_STRIKE_CAPTAIN_OP)
        item = _make_trigger_item("30", "trig-captain", "P1", captain.object_id, BOROS_STRIKE_CAPTAIN_OP)
        prep = handler.prepare(host, item, {"op": BOROS_STRIKE_CAPTAIN_OP, "controller": "P1", "source_ref": captain.ref})
        self.assertFalse(prep.continuation_effect)

        res = execute_creation_intent(host, BorosStrikeCaptainIntent(controller="P1", source_ref=captain.ref))
        self.assertFalse(res["battalion_met"])
        self.assertIsNone(res["exiled_ref"])
        self.assertEqual(top_card.zone, "library")
        self.assertEqual(get_strike_captain_riders(host, "P1"), [])

    def test_boros_strike_captain_source_absent_empty_lib_and_consume_p2_sb_265(self) -> None:
        state = _make_state(turn_sequence=1)
        host = _FakeHost(state, self.db)
        captain = _add_card(
            state,
            object_id="1",
            ref="captain-1",
            oracle_id=BOROS_STRIKE_CAPTAIN_ORACLE_ID,
            name="Boros Strike-Captain",
            zone="battlefield",
        )
        # Source absent from attacker_refs -> battalion not met.
        absent = execute_creation_intent(
            host,
            BorosStrikeCaptainIntent(
                controller="P1",
                source_ref=captain.ref,
                attacker_count=3,
                attacker_refs=("other-1", "other-2", "other-3"),
            ),
        )
        self.assertFalse(absent["battalion_met"])

        # Empty library with battalion met -> no exile/rider.
        empty = execute_creation_intent(
            host,
            BorosStrikeCaptainIntent(
                controller="P1",
                source_ref=captain.ref,
                attacker_count=3,
                attacker_refs=(captain.ref, "other-1", "other-2"),
            ),
        )
        self.assertTrue(empty["battalion_met"])
        self.assertIsNone(empty["exiled_ref"])
        self.assertFalse(empty["rider_created"])

        # Playing exiled card consumes the rider.
        top_card = _add_card(
            state,
            object_id="2",
            ref="spell-1",
            oracle_id="00000000-0000-0000-0000-000000000022",
            name="Shock",
            zone="library",
            type_line="Instant",
        )
        res = execute_creation_intent(
            host,
            BorosStrikeCaptainIntent(
                controller="P1",
                source_ref=captain.ref,
                attacker_count=3,
                attacker_refs=(captain.ref, "other-1", "other-2"),
            ),
        )
        self.assertTrue(res["rider_created"])
        self.assertTrue(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref, attacker_count=3))
        self.assertTrue(mark_boros_strike_captain_card_played(host, "P1", top_card.ref))
        self.assertFalse(can_play_boros_strike_captain_exiled_card(host, "P1", top_card.ref, attacker_count=3))


if __name__ == "__main__":
    unittest.main()
