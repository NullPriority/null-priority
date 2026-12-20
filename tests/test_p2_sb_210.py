"""Unit tests for P2 Stage B batch ``p2-sb-210`` (``p2-b5-30``).

Cards covered:
1. Murdock's Crusade (``36330947-5ef9-4bff-b541-bfbddd9715a3``)
2. Pick Up the Pace (``873e739c-edf4-46a7-9024-5caaf87f507e``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
    TurnHistory,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.bounce_exile_murdock_pick_runtime import (
    MURDOCKS_CRUSADE_KEYWORD_OP,
    MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE,
    MURDOCKS_CRUSADE_MODE_STREET_JUSTICE,
    MURDOCKS_CRUSADE_NAME,
    MURDOCKS_CRUSADE_OP,
    MURDOCKS_CRUSADE_ORACLE_ID,
    MURDOCKS_CRUSADE_THRESHOLD,
    P2_B5_30_INTENT_TYPES,
    P2_B5_30_OPS,
    PICK_UP_THE_PACE_NAME,
    PICK_UP_THE_PACE_ORACLE_ID,
    PICK_UP_THE_PACE_PLAY_OP,
    PICK_UP_THE_PACE_STATS_KEY,
    PICK_UP_THE_PACE_TRIGGER_OP,
    MurdocksCrusadeIntent,
    PickUpThePacePlayPermissionIntent,
    PickUpThePaceTriggerIntent,
    bind_p2_b5_30_effect,
    build_teamwork_declaration,
    playable_exiled_refs,
    validate_teamwork_payment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_30.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=0,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), *, turn_seq: int = 1) -> GameState:
    players = {}
    for seat in seats:
        p = PlayerState(seat=seat, name=seat, in_game=True)
        p.zones = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "command": [],
        }
        players[seat] = p
    return GameState(
        game_id="test-p2-sb-210",
        config=GameConfig(seed=1),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        turn_sequence=turn_seq,
        stack=[],
        events=[],
        annotations=[],
        turn_history=TurnHistory(schema_version=1),
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations) if annotations else {},
        zone=zone,
        owner=owner,
        controller=controller or owner,
        tapped=tapped,
    )
    state.cards[object_id] = card
    state.players[owner if zone != "battlefield" else (controller or owner)].zones.setdefault(
        zone, []
    ).append(object_id)
    return card


class TestP2Sb210(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _add_db_card(
        self,
        state: GameState,
        name: str,
        *,
        object_id: str,
        ref: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        tapped: bool = False,
        annotations: dict | None = None,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        return _add_card(
            state,
            object_id=object_id,
            ref=ref,
            oracle_id=rec.oracle_id,
            name=rec.name,
            zone=zone,
            owner=owner,
            controller=controller,
            tapped=tapped,
            annotations=annotations,
        )

    def test_wire_spec_and_registry_registration_p2_sb_210(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler_spec in spec["handlers"]:
            self.assertNotIn("oracle_id", handler_spec)
            self.assertNotIn("oracle_text_hash", handler_spec)
        self.assertEqual(
            self.db.lookup(MURDOCKS_CRUSADE_NAME).oracle_id, MURDOCKS_CRUSADE_ORACLE_ID
        )
        self.assertEqual(
            self.db.lookup(PICK_UP_THE_PACE_NAME).oracle_id, PICK_UP_THE_PACE_ORACLE_ID
        )

        registry = default_semantic_choice_registry()
        for op in P2_B5_30_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_30_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_murdocks_crusade_street_justice_single_mode_p2_sb_210(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, MURDOCKS_CRUSADE_NAME, object_id="s1", ref="spell_1", zone="hand", owner="p1"
        )
        wall = self._add_db_card(
            state, "Wall of Omens", object_id="w1", ref="wall_1", zone="battlefield", owner="p2"
        )
        # Grizzly Bears is 2/2 (illegal for Street Justice)
        bear = self._add_db_card(
            state, "Grizzly Bears", object_id="b1", ref="bear_1", zone="battlefield", owner="p2"
        )

        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=MURDOCKS_CRUSADE_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b5_30_effect(
            sink,
            item,
            {"op": MURDOCKS_CRUSADE_OP, "p2_b5_30_version": 1, "player": "$controller"},
        )
        assert bound is not None
        self.assertIn("wall_1", bound["legal_creature_refs"])
        self.assertNotIn("bear_1", bound["legal_creature_refs"])

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MURDOCKS_CRUSADE_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            prep.continuation_effect,
            {"mode": MURDOCKS_CRUSADE_MODE_STREET_JUSTICE, "creature_target_ref": "wall_1"},
            sink,
        )
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["exiled_creature_ref"], "wall_1")
        self.assertEqual(wall.zone, "exile")
        self.assertEqual(bear.zone, "battlefield")

    def test_murdocks_crusade_legal_justice_single_mode_p2_sb_210(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, MURDOCKS_CRUSADE_NAME, object_id="s1", ref="spell_1", zone="hand", owner="p1"
        )
        big_ench = self._add_db_card(
            state,
            "Smothering Tithe",
            object_id="e1",
            ref="ench_1",
            zone="battlefield",
            owner="p2",
        )
        small_ench = self._add_db_card(
            state,
            "Sol Ring",
            object_id="a1",
            ref="ring_1",
            zone="battlefield",
            owner="p2",
        )
        intent = MurdocksCrusadeIntent(
            source_ref=spell.ref,
            controller="p1",
            modes=(MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE,),
            enchantment_target_ref=big_ench.ref,
            used_teamwork=False,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["exiled_enchantment_ref"], "ench_1")
        self.assertEqual(big_ench.zone, "exile")
        self.assertEqual(small_ench.zone, "battlefield")

    def test_murdocks_crusade_teamwork_both_modes_p2_sb_210(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, MURDOCKS_CRUSADE_NAME, object_id="s1", ref="spell_1", zone="hand", owner="p1"
        )
        # Two 2/2 creatures => total power 4 satisfies Teamwork 4
        b1 = self._add_db_card(
            state, "Grizzly Bears", object_id="b1", ref="bear_1", zone="battlefield", owner="p1"
        )
        b2 = self._add_db_card(
            state, "Grizzly Bears", object_id="b2", ref="bear_2", zone="battlefield", owner="p1"
        )
        wall = self._add_db_card(
            state, "Wall of Omens", object_id="w1", ref="wall_1", zone="battlefield", owner="p2"
        )
        tithe = self._add_db_card(
            state,
            "Smothering Tithe",
            object_id="e1",
            ref="ench_1",
            zone="battlefield",
            owner="p2",
        )

        decl = build_teamwork_declaration(
            sink, "p1", MURDOCKS_CRUSADE_THRESHOLD, ["bear_1", "bear_2"]
        )
        paid = validate_teamwork_payment(sink, "p1", spell, decl)
        self.assertEqual(sorted(c.ref for c in paid), ["bear_1", "bear_2"])

        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=MURDOCKS_CRUSADE_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [], "teamwork_declaration": decl},
        )
        bound = bind_p2_b5_30_effect(
            sink,
            item,
            {"op": MURDOCKS_CRUSADE_OP, "p2_b5_30_version": 1, "player": "$controller"},
        )
        assert bound is not None
        self.assertTrue(bound["used_teamwork"])

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MURDOCKS_CRUSADE_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            prep.continuation_effect,
            {"creature_target_ref": "wall_1", "enchantment_target_ref": "ench_1"},
            sink,
        )
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertTrue(b1.tapped)
        self.assertTrue(b2.tapped)
        self.assertEqual(wall.zone, "exile")
        self.assertEqual(tithe.zone, "exile")
        self.assertEqual(sorted(details["exiled_refs"]), ["ench_1", "wall_1"])

    def test_murdocks_crusade_keyword_and_validation_p2_sb_210(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        self._add_db_card(
            state, "Wall of Omens", object_id="w1", ref="wall_1", zone="battlefield", owner="p2"
        )
        registry = default_semantic_choice_registry()
        kw = registry.handler_for_operation(MURDOCKS_CRUSADE_KEYWORD_OP)
        prep = kw.prepare({}, sink)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        mc = registry.handler_for_operation(MURDOCKS_CRUSADE_OP)
        with self.assertRaises(SemanticChoiceError):
            mc.complete(
                {
                    "op": MURDOCKS_CRUSADE_OP,
                    "p2_b5_30_version": 1,
                    "_actor": "p1",
                    "_source_ref": "s1",
                    "used_teamwork": False,
                },
                {"creature_target_ref": "missing_ref"},
                sink,
            )

    def test_pick_up_the_pace_trigger_and_play_permission_p2_sb_210(self) -> None:
        state = _make_state(turn_seq=3)
        sink = _FakeSink(state, self.db)
        ench = self._add_db_card(
            state, PICK_UP_THE_PACE_NAME, object_id="e1", ref="putp_1", zone="battlefield", owner="p1"
        )
        new_attacker = self._add_db_card(
            state,
            "Grizzly Bears",
            object_id="a1",
            ref="bear_new",
            zone="battlefield",
            owner="p1",
            annotations={"entered_turn_sequence": 3},
        )
        old_attacker = self._add_db_card(
            state,
            "Grizzly Bears",
            object_id="a2",
            ref="bear_old",
            zone="battlefield",
            owner="p1",
            annotations={"entered_turn_sequence": 2},
        )
        top_card = self._add_db_card(
            state, "Mountain", object_id="l1", ref="lib_1", zone="library", owner="p1"
        )

        # Old attacker should NOT trigger
        old_intent = PickUpThePaceTriggerIntent(
            source_ref=ench.ref,
            controller="p1",
            attacker_ref=old_attacker.ref,
            turn_sequence=3,
        )
        _, old_details = execute_creation_intent(sink, old_intent)
        self.assertFalse(old_details["triggered"])
        self.assertEqual(top_card.zone, "library")

        # New attacker DOES trigger: exiles top card and marks attacked this turn
        new_intent = PickUpThePaceTriggerIntent(
            source_ref=ench.ref,
            controller="p1",
            attacker_ref=new_attacker.ref,
            turn_sequence=3,
        )
        _, new_details = execute_creation_intent(sink, new_intent)
        self.assertTrue(new_details["triggered"])
        self.assertEqual(new_details["exiled_ref"], "lib_1")
        self.assertEqual(top_card.zone, "exile")
        self.assertEqual(len(state.players["p1"].stats[PICK_UP_THE_PACE_STATS_KEY]), 1)

        # Play permission granted on turn 3 (attacked this turn)
        self.assertEqual(playable_exiled_refs(sink, "p1", ench.ref, 3), ("lib_1",))
        play_ok = PickUpThePacePlayPermissionIntent(
            source_ref=ench.ref,
            controller="p1",
            target_ref="lib_1",
            turn_sequence=3,
        )
        _, ok_details = execute_creation_intent(sink, play_ok)
        self.assertTrue(ok_details["allowed"])
        self.assertTrue(ok_details["attacked_this_turn"])

        # Play permission denied on turn 4 (has not attacked this turn)
        self.assertEqual(playable_exiled_refs(sink, "p1", ench.ref, 4), ())
        play_no = PickUpThePacePlayPermissionIntent(
            source_ref=ench.ref,
            controller="p1",
            target_ref="lib_1",
            turn_sequence=4,
        )
        _, no_details = execute_creation_intent(sink, play_no)
        self.assertFalse(no_details["allowed"])
        self.assertFalse(no_details["attacked_this_turn"])

        # Auto-continue handlers registered
        registry = default_semantic_choice_registry()
        for op in (PICK_UP_THE_PACE_TRIGGER_OP, PICK_UP_THE_PACE_PLAY_OP):
            h = registry.handler_for_operation(op)
            prep = h.prepare(
                {"op": op, "p2_b5_30_version": 1, "_actor": "p1", "_source_ref": ench.ref},
                sink,
            )
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
