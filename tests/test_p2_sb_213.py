"""Unit tests for P2 Stage B batch ``p2-sb-213`` (``p2-b5-33``).

Cards covered:
1. Stunning Shot (``0c0bb9b0-e7e0-465e-826b-2e56032aed1b``)
2. Team Tactics (``98b99d7c-d006-471a-8583-0468743c1597``)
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
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_15_runtime import (
    P2_B5_33_INTENT_TYPES,
    P2_B5_33_OPS,
    STUNNING_SHOT_NAME,
    STUNNING_SHOT_OP,
    STUNNING_SHOT_ORACLE_ID,
    STUNNING_SHOT_TAP_STUN_OP,
    TEAM_TACTICS_ANNOTATION,
    TEAM_TACTICS_KEYWORD_OP,
    TEAM_TACTICS_NAME,
    TEAM_TACTICS_OP,
    TEAM_TACTICS_ORACLE_ID,
    TEAM_TACTICS_STATS_KEY,
    TEAM_TACTICS_THRESHOLD,
    StunningShotCountersIntent,
    StunningShotTapStunIntent,
    TeamTacticsIntent,
    bind_p2_b5_33_effect,
    build_teamwork_declaration,
    validate_teamwork_payment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_33.json"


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


def _make_state(*seats: str, active: str | None = None, turn_sequence: int = 1) -> GameState:
    seat_list = list(seats) if seats else ["p1", "p2"]
    active_seat = active or seat_list[0]
    players = {}
    for seat in seat_list:
        p = PlayerState(seat=seat, name=seat, in_game=True, life=40)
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
        game_id="test-p2-sb-213",
        config=GameConfig(seed=42),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seat_list},
        commander_oracle_ids={seat: [] for seat in seat_list},
        turn_order=seat_list,
        current_turn=None,
        last_normal_turn_player=None,
        active_player=active_seat,
        priority_player=active_seat,
        phase="main",
        step="precombat_main",
        turn_sequence=turn_sequence,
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
    name: str,
    oracle_id: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    power: str | None = "2",
    toughness: str | None = "2",
    tapped: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    annotations: dict = {}
    if type_line:
        annotations["type_line"] = type_line
    if power is not None:
        annotations["power"] = power
    if toughness is not None:
        annotations["toughness"] = toughness
    card = CardInstance(
        object_id=str(object_id),
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
    )
    state.cards[str(object_id)] = card
    if zone in state.players[ctrl].zones:
        state.players[ctrl].zones[zone].append(str(object_id))
    return card


def _stack_item(
    *,
    controller: str,
    source_object_id: str,
    label: str,
    context: dict | None = None,
) -> StackItem:
    return StackItem(
        ref=f"stack_{source_object_id}",
        stack_id=str(source_object_id),
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=str(source_object_id),
        context=dict(context or {}),
    )


class TestP2SB213(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_oracle_ids_p2_sb_213(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                material = node["match"]["exact_material"]
                self.assertNotIn("(", material)
                self.assertNotIn(")", material)

        shot_rec = self.db.lookup(STUNNING_SHOT_NAME)
        self.assertIsNotNone(shot_rec)
        self.assertEqual(shot_rec.oracle_id, STUNNING_SHOT_ORACLE_ID)

        tactics_rec = self.db.lookup(TEAM_TACTICS_NAME)
        self.assertIsNotNone(tactics_rec)
        self.assertEqual(tactics_rec.oracle_id, TEAM_TACTICS_ORACLE_ID)

    def test_registry_and_intent_types_registered_p2_sb_213(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_33_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_type in P2_B5_33_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

    def test_stunning_shot_interactive_both_targets_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        spell = _add_card(
            state,
            object_id="1",
            ref="shot_1",
            name=STUNNING_SHOT_NAME,
            oracle_id=STUNNING_SHOT_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
            power=None,
            toughness=None,
        )
        ally = _add_card(
            state,
            object_id="2",
            ref="ally_1",
            name="Bear Ally",
            oracle_id="00000000-0000-0000-0000-000000000001",
            owner="p1",
        )
        opp = _add_card(
            state,
            object_id="3",
            ref="opp_1",
            name="Bear Opp",
            oracle_id="00000000-0000-0000-0000-000000000002",
            owner="p2",
        )

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(STUNNING_SHOT_OP)
        effect1 = {
            "op": STUNNING_SHOT_OP,
            "p2_b5_33_version": 1,
            "_actor": "p1",
            "_source_ref": spell.ref,
        }
        prep1 = h1.prepare(effect1, sink)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, ("ally_1",))
        comp1 = h1.complete(effect1, {"ally_target_refs": ["ally_1"]}, sink)
        self.assertEqual(len(comp1.intents), 1)
        self.assertIsInstance(comp1.intents[0], StunningShotCountersIntent)
        self.assertEqual(len(comp1.prepend_effects), 1)
        execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(ally.counters.get("+1/+1"), 2)

        h2 = registry.handler_for_operation(STUNNING_SHOT_TAP_STUN_OP)
        effect2 = comp1.prepend_effects[0]
        prep2 = h2.prepare(effect2, sink)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, ("opp_1",))
        comp2 = h2.complete(effect2, {"opponent_target_refs": ["opp_1"]}, sink)
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], StunningShotTapStunIntent)
        execute_creation_intent(sink, comp2.intents[0])
        self.assertTrue(opp.tapped)
        self.assertEqual(opp.counters.get("stun"), 1)

    def test_stunning_shot_presupplied_and_optional_zero_targets_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="10",
            ref="shot_2",
            name=STUNNING_SHOT_NAME,
            oracle_id=STUNNING_SHOT_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Sorcery",
            power=None,
            toughness=None,
        )
        ally = _add_card(
            state,
            object_id="11",
            ref="ally_2",
            name="Elf Ally",
            oracle_id="00000000-0000-0000-0000-000000000003",
            owner="p1",
        )
        opp = _add_card(
            state,
            object_id="12",
            ref="opp_2",
            name="Elf Opp",
            oracle_id="00000000-0000-0000-0000-000000000004",
            owner="p2",
        )

        registry = default_semantic_choice_registry()
        h1 = registry.handler_for_operation(STUNNING_SHOT_OP)
        h2 = registry.handler_for_operation(STUNNING_SHOT_TAP_STUN_OP)

        # Zero targets chosen for both
        prep_none = h1.prepare(
            {
                "op": STUNNING_SHOT_OP,
                "p2_b5_33_version": 1,
                "_actor": "p1",
                "_source_ref": "shot_2",
                "ally_target_refs": [],
                "opponent_target_refs": [],
            },
            sink,
        )
        self.assertIsNone(prep_none.request)
        execute_creation_intent(sink, prep_none.preparation_intents[0])
        prep_none2 = h2.prepare(prep_none.auto_continue.prepend_effects[0], sink)
        self.assertIsNone(prep_none2.request)
        execute_creation_intent(sink, prep_none2.preparation_intents[0])
        self.assertEqual(ally.counters.get("+1/+1", 0), 0)
        self.assertFalse(opp.tapped)
        self.assertEqual(opp.counters.get("stun", 0), 0)

        # Reject opponent creature as ally target
        with self.assertRaises(SemanticChoiceError):
            h1.prepare(
                {
                    "op": STUNNING_SHOT_OP,
                    "p2_b5_33_version": 1,
                    "_actor": "p1",
                    "_source_ref": "shot_2",
                    "ally_target_ref": "opp_2",
                },
                sink,
            )

        # Reject own creature as opponent target
        with self.assertRaises(SemanticChoiceError):
            h2.prepare(
                {
                    "op": STUNNING_SHOT_TAP_STUN_OP,
                    "p2_b5_33_version": 1,
                    "_actor": "p1",
                    "_source_ref": "shot_2",
                    "opponent_target_ref": "ally_2",
                },
                sink,
            )

    def test_stunning_shot_independent_fizzle_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        ally = _add_card(
            state,
            object_id="21",
            ref="ally_fizzle",
            name="Knight",
            oracle_id="00000000-0000-0000-0000-000000000005",
            owner="p1",
        )
        opp = _add_card(
            state,
            object_id="22",
            ref="opp_ok",
            name="Goblin",
            oracle_id="00000000-0000-0000-0000-000000000006",
            owner="p2",
        )
        # Ally leaves battlefield before resolution
        ally.zone = "graveyard"
        _, details_ally = execute_creation_intent(
            sink,
            StunningShotCountersIntent(
                actor="p1",
                source_ref="shot_3",
                ally_target_ref="ally_fizzle",
                turn_sequence=1,
            ),
        )
        self.assertTrue(details_ally["fizzled"])
        self.assertEqual(ally.counters.get("+1/+1", 0), 0)

        _, details_opp = execute_creation_intent(
            sink,
            StunningShotTapStunIntent(
                actor="p1",
                source_ref="shot_3",
                opponent_target_ref="opp_ok",
                turn_sequence=1,
            ),
        )
        self.assertFalse(details_opp["fizzled"])
        self.assertTrue(opp.tapped)
        self.assertEqual(opp.counters.get("stun"), 1)

    def test_team_tactics_without_teamwork_grants_double_strike_only_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        spell = _add_card(
            state,
            object_id="30",
            ref="tt_1",
            name=TEAM_TACTICS_NAME,
            oracle_id=TEAM_TACTICS_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        target = _add_card(
            state,
            object_id="31",
            ref="hero_1",
            name="Vanguard",
            oracle_id="00000000-0000-0000-0000-000000000007",
            owner="p1",
            power="2",
            toughness="2",
        )

        registry = default_semantic_choice_registry()
        kw_handler = registry.handler_for_operation(TEAM_TACTICS_KEYWORD_OP)
        kw_prep = kw_handler.prepare(
            {
                "op": TEAM_TACTICS_KEYWORD_OP,
                "p2_b5_33_version": 1,
                "_actor": "p1",
                "_source_ref": spell.ref,
                "threshold": TEAM_TACTICS_THRESHOLD,
            },
            sink,
        )
        self.assertIsNone(kw_prep.request)

        handler = registry.handler_for_operation(TEAM_TACTICS_OP)
        effect = {
            "op": TEAM_TACTICS_OP,
            "p2_b5_33_version": 1,
            "_actor": "p1",
            "_source_ref": spell.ref,
            "threshold": TEAM_TACTICS_THRESHOLD,
            "used_teamwork": False,
        }
        prep = handler.prepare(effect, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(effect, {"target_ref": target.ref}, sink)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], TeamTacticsIntent)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(details["granted_keywords"], ["double strike"])
        self.assertFalse(details["used_teamwork"])
        self.assertFalse(target.tapped)
        riders = state.players["p1"].stats.get(TEAM_TACTICS_STATS_KEY, [])
        self.assertEqual(len(riders), 1)
        self.assertEqual(riders[0]["granted_keywords"], ["double strike"])
        self.assertEqual(riders[0]["kind"], TEAM_TACTICS_ANNOTATION)

    def test_team_tactics_with_teamwork_grants_double_strike_and_trample_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        spell = _add_card(
            state,
            object_id="40",
            ref="tt_2",
            name=TEAM_TACTICS_NAME,
            oracle_id=TEAM_TACTICS_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        helper = _add_card(
            state,
            object_id="41",
            ref="helper_1",
            name="Scout",
            oracle_id="00000000-0000-0000-0000-000000000008",
            owner="p1",
            power="1",
            toughness="1",
        )
        target = _add_card(
            state,
            object_id="42",
            ref="hero_2",
            name="Champion",
            oracle_id="00000000-0000-0000-0000-000000000009",
            owner="p1",
            power="3",
            toughness="3",
        )

        decl = build_teamwork_declaration(
            sink, "p1", TEAM_TACTICS_THRESHOLD, [helper.ref]
        )
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertTrue(decl.declared)
        self.assertEqual(decl.threshold, 1)
        paid = validate_teamwork_payment(sink, "p1", spell, decl)
        self.assertEqual(len(paid), 1)

        item = _stack_item(
            controller="p1",
            source_object_id=spell.object_id,
            label=TEAM_TACTICS_NAME,
            context={
                "teamwork_declaration": decl,
                "target_ref": target.ref,
            },
        )
        bound = bind_p2_b5_33_effect(
            sink,
            item,
            {
                "op": TEAM_TACTICS_OP,
                "p2_b5_33_version": 1,
                "threshold": TEAM_TACTICS_THRESHOLD,
            },
        )
        self.assertIsNotNone(bound)
        self.assertTrue(bound["used_teamwork"])
        self.assertEqual(bound["target_ref"], target.ref)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(TEAM_TACTICS_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["granted_keywords"], ["double strike", "trample"])
        self.assertTrue(helper.tapped)
        self.assertEqual(details["tapped_teamwork_refs"], [helper.ref])

        # Threshold mismatch rejected
        bad_decl = TeamworkDeclaration(threshold=2, declared=False, identities=())
        bad_item = _stack_item(
            controller="p1",
            source_object_id=spell.object_id,
            label=TEAM_TACTICS_NAME,
            context={"teamwork_declaration": bad_decl},
        )
        with self.assertRaises(SemanticNodeError):
            bind_p2_b5_33_effect(
                sink,
                bad_item,
                {
                    "op": TEAM_TACTICS_OP,
                    "p2_b5_33_version": 1,
                    "threshold": TEAM_TACTICS_THRESHOLD,
                },
            )

    def test_team_tactics_fizzle_and_insufficient_power_p2_sb_213(self) -> None:
        state = _make_state("p1", "p2")
        sink = _FakeSink(state, self.db)
        spell = _add_card(
            state,
            object_id="50",
            ref="tt_3",
            name=TEAM_TACTICS_NAME,
            oracle_id=TEAM_TACTICS_ORACLE_ID,
            owner="p1",
            zone="stack",
            type_line="Instant",
            power=None,
            toughness=None,
        )
        wall = _add_card(
            state,
            object_id="51",
            ref="wall_1",
            name="Wall",
            oracle_id="00000000-0000-0000-0000-000000000010",
            owner="p1",
            power="0",
            toughness="4",
        )
        decl = build_teamwork_declaration(
            sink, "p1", TEAM_TACTICS_THRESHOLD, [wall.ref]
        )
        with self.assertRaises(Exception):
            validate_teamwork_payment(sink, "p1", spell, decl)

        # Fizzled target
        _, details = execute_creation_intent(
            sink,
            TeamTacticsIntent(
                controller="p1",
                source_ref=spell.ref,
                target_ref="missing_target",
                used_teamwork=False,
                teamwork_threshold=TEAM_TACTICS_THRESHOLD,
                teamwork_refs=(),
                teamwork_already_paid=False,
                turn_sequence=1,
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["granted_keywords"], [])


if __name__ == "__main__":
    unittest.main()
