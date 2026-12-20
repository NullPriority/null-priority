"""Unit and integration tests for P2 Stage B batch ``p2-sb-198`` (``p2-b5-18``).

Cards covered:
1. Unstable Experiment (``5b7bbc76-22cc-482e-8d65-34cff34c93c8``)
2. We Say Thee Nay! (``1abe8246-d2f9-407b-8c16-83da0a6b7de3``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.connive import CONNIVE_CAPABILITY, FixedConniveSpec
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
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_static_control_06_runtime import (
    P2_B5_18_INTENT_TYPES,
    P2_B5_18_OPS,
    UNSTABLE_EXPERIMENT_NAME,
    UNSTABLE_EXPERIMENT_OP,
    UNSTABLE_EXPERIMENT_ORACLE_ID,
    WE_SAY_THEE_NAY_BASE_TAX,
    WE_SAY_THEE_NAY_NAME,
    WE_SAY_THEE_NAY_OP,
    WE_SAY_THEE_NAY_ORACLE_ID,
    WE_SAY_THEE_NAY_TAX_OP,
    WE_SAY_THEE_NAY_TEAMWORK_OP,
    WE_SAY_THEE_NAY_TEAMWORK_TAX,
    WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
    UnstableExperimentIntent,
    WeSayTheeNayIntent,
    WeSayTheeNayTaxIntent,
    WeSayTheeNayTeamworkIntent,
    bind_p2_b5_18_effect,
    build_teamwork_declaration,
    we_say_thee_nay_tax,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_18.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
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
        game_id="test-p2-sb-198",
        config=GameConfig(seed=198),
        players=players,
        cards={},
        deck_names={seat: f"{seat}-deck" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        turn_order=list(seats),
        current_turn=None,
        last_normal_turn_player=None,
        active_player=seats[0],
        turn_sequence=turn_seq,
        phase="main",
        step="main",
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
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    zone_seat = ctrl if zone == "battlefield" else owner
    if zone in state.players[zone_seat].zones:
        state.players[zone_seat].zones[zone].append(object_id)
    return card


class TestP2Sb198(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_db_records_p2_sb_198(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        ue_rec = self.db.lookup(UNSTABLE_EXPERIMENT_NAME)
        self.assertEqual(ue_rec.oracle_id, UNSTABLE_EXPERIMENT_ORACLE_ID)
        nay_rec = self.db.lookup(WE_SAY_THEE_NAY_NAME)
        self.assertEqual(nay_rec.oracle_id, WE_SAY_THEE_NAY_ORACLE_ID)

    def test_registry_and_intent_registration_p2_sb_198(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_18_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing handler for {op}")
        for intent_cls in P2_B5_18_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_unstable_experiment_draw_and_connive_nonland_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)

        creature = _add_card(
            state,
            object_id="101",
            ref="obj:101",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Lab Bear",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear", "power": 2},
        )
        _add_card(
            state,
            object_id="102",
            ref="obj:102",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="First Draw",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant"},
        )
        _add_card(
            state,
            object_id="103",
            ref="obj:103",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Second Draw",
            zone="library",
            owner="p1",
            annotations={"type_line": "Sorcery"},
        )

        # Ensure FixedConniveSpec reuses shared connive module.
        self.assertEqual(FixedConniveSpec(count=1).count, 1)
        self.assertEqual(CONNIVE_CAPABILITY, "hand.connive.fixed_count")

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(UNSTABLE_EXPERIMENT_OP)
        prep = handler.prepare(
            {
                "op": UNSTABLE_EXPERIMENT_OP,
                "p2_b5_18_version": 1,
                "_actor": "p1",
                "_source_ref": "obj:spell",
                "target_creature_ref": "obj:101",
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            prep.continuation_effect,
            {"target_player": "p1", "target_creature_ref": "obj:101", "discard_ref": "obj:102"},
            sink,
        )
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["drawn_ref"], "obj:102")
        self.assertTrue(details["connived"])
        self.assertEqual(details["connive_drawn_ref"], "obj:103")
        self.assertEqual(details["discarded_ref"], "obj:102")
        self.assertTrue(details["discarded_nonland"])
        self.assertTrue(details["counter_added"])
        self.assertEqual(creature.counters.get("+1/+1"), 1)
        self.assertEqual(state.cards["102"].zone, "graveyard")
        self.assertEqual(state.cards["103"].zone, "hand")

    def test_unstable_experiment_connive_land_no_counter_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)

        creature = _add_card(
            state,
            object_id="201",
            ref="obj:201",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Lab Bear",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear", "power": 2},
        )
        _add_card(
            state,
            object_id="202",
            ref="obj:202",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Island",
            zone="library",
            owner="p1",
            annotations={"type_line": "Basic Land — Island"},
        )
        _add_card(
            state,
            object_id="203",
            ref="obj:203",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Spell Card",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant"},
        )

        intent = UnstableExperimentIntent(
            actor="p1",
            source_ref="obj:spell",
            target_player="p1",
            target_creature_ref="obj:201",
            discard_ref="obj:202",
            turn_sequence=0,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["connived"])
        self.assertFalse(details["discarded_nonland"])
        self.assertFalse(details["counter_added"])
        self.assertEqual(creature.counters.get("+1/+1", 0), 0)
        self.assertEqual(state.cards["202"].zone, "graveyard")

    def test_unstable_experiment_opponent_draw_no_creature_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="301",
            ref="obj:301",
            oracle_id=UNSTABLE_EXPERIMENT_ORACLE_ID,
            printed_name="Opp Draw",
            zone="library",
            owner="p2",
            annotations={"type_line": "Instant"},
        )
        intent = UnstableExperimentIntent(
            actor="p1",
            source_ref="obj:spell",
            target_player="p2",
            target_creature_ref=None,
            discard_ref=None,
            turn_sequence=0,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["drawn_ref"], "obj:301")
        self.assertFalse(details["connived"])
        self.assertEqual(state.cards["301"].zone, "hand")

    def test_we_say_thee_nay_teamwork_declaration_and_tax_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)

        c1 = _add_card(
            state,
            object_id="401",
            ref="obj:401",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Helper One",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human", "power": 1},
        )
        c2 = _add_card(
            state,
            object_id="402",
            ref="obj:402",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Helper Two",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human", "power": 1},
        )

        decl = build_teamwork_declaration(
            sink, "p1", declared=True, tap_refs=("obj:401", "obj:402")
        )
        self.assertIsInstance(decl, TeamworkDeclaration)
        self.assertEqual(decl.threshold, WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD)
        self.assertEqual(we_say_thee_nay_tax(False), WE_SAY_THEE_NAY_BASE_TAX)
        self.assertEqual(we_say_thee_nay_tax(True), WE_SAY_THEE_NAY_TEAMWORK_TAX)

        intent = WeSayTheeNayTeamworkIntent(
            actor="p1",
            source_ref="obj:nay",
            declared=True,
            tap_refs=("obj:401", "obj:402"),
            turn_sequence=0,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["declared"])
        self.assertEqual(details["tapped_refs"], ["obj:401", "obj:402"])
        self.assertTrue(c1.tapped)
        self.assertTrue(c2.tapped)

    def test_we_say_thee_nay_teamwork_insufficient_power_raises_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="411",
            ref="obj:411",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Weak Helper",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Human", "power": 1},
        )
        intent = WeSayTheeNayTeamworkIntent(
            actor="p1",
            source_ref="obj:nay",
            declared=True,
            tap_refs=("obj:411",),
            turn_sequence=0,
        )
        with self.assertRaises(Exception):
            execute_creation_intent(sink, intent)

    def test_we_say_thee_nay_counter_unless_pay_2_and_4_p2_sb_198(self) -> None:
        # Case 1: Without teamwork, tax is {2}; controller cannot/does not pay -> countered.
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)
        target_card = _add_card(
            state,
            object_id="501",
            ref="obj:501",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Target Spell",
            zone="stack",
            owner="p2",
        )
        stack_item = StackItem(
            ref="stack:501",
            stack_id="501",
            label="Target Spell",
            kind="spell",
            controller="p2",
            source_object_id="501",
            card_object_id="501",
        )
        state.stack.append(stack_item)

        intent_no_tw = WeSayTheeNayIntent(
            actor="p1",
            source_ref="obj:nay",
            target_spell_ref="stack:501",
            used_teamwork=False,
            tax_paid=False,
            turn_sequence=0,
        )
        _, details = execute_creation_intent(sink, intent_no_tw)
        self.assertEqual(details["tax"], 2)
        self.assertTrue(details["countered"])
        self.assertEqual(len(state.stack), 0)
        self.assertEqual(target_card.zone, "graveyard")

        # Case 2: With teamwork, tax is {4}; controller pays {4} -> NOT countered.
        state2 = _make_state(("p1", "p2"))
        sink2 = _FakeSink(state2, self.db)
        state2.players["p2"].mana_pool = {"C": 4}
        target_card2 = _add_card(
            state2,
            object_id="502",
            ref="obj:502",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Target Spell 2",
            zone="stack",
            owner="p2",
        )
        stack_item2 = StackItem(
            ref="stack:502",
            stack_id="502",
            label="Target Spell 2",
            kind="spell",
            controller="p2",
            source_object_id="502",
            card_object_id="502",
        )
        state2.stack.append(stack_item2)

        intent_tw_paid = WeSayTheeNayTaxIntent(
            actor="p2",
            source_ref="obj:nay2",
            target_spell_ref="stack:502",
            used_teamwork=True,
            tax_paid=True,
            turn_sequence=0,
        )
        _, details2 = execute_creation_intent(sink2, intent_tw_paid)
        self.assertEqual(details2["tax"], 4)
        self.assertTrue(details2["tax_paid"])
        self.assertFalse(details2["countered"])
        self.assertEqual(len(state2.stack), 1)
        self.assertEqual(target_card2.zone, "stack")
        self.assertEqual(state2.players["p2"].mana_pool.get("C", 0), 0)

        # Case 3: With teamwork, tax is {4}; controller only has {3} -> countered.
        state3 = _make_state(("p1", "p2"))
        sink3 = _FakeSink(state3, self.db)
        state3.players["p2"].mana_pool = {"C": 3}
        target_card3 = _add_card(
            state3,
            object_id="503",
            ref="obj:503",
            oracle_id=WE_SAY_THEE_NAY_ORACLE_ID,
            printed_name="Target Spell 3",
            zone="stack",
            owner="p2",
        )
        stack_item3 = StackItem(
            ref="stack:503",
            stack_id="503",
            label="Target Spell 3",
            kind="spell",
            controller="p2",
            source_object_id="503",
            card_object_id="503",
        )
        state3.stack.append(stack_item3)

        intent_tw_short = WeSayTheeNayIntent(
            actor="p1",
            source_ref="obj:nay3",
            target_spell_ref="stack:503",
            used_teamwork=True,
            tax_paid=True,
            turn_sequence=0,
        )
        _, details3 = execute_creation_intent(sink3, intent_tw_short)
        self.assertEqual(details3["tax"], 4)
        self.assertFalse(details3["tax_paid"])
        self.assertTrue(details3["countered"])
        self.assertEqual(len(state3.stack), 0)
        self.assertEqual(target_card3.zone, "graveyard")

    def test_binder_and_version_validation_p2_sb_198(self) -> None:
        state = _make_state(("p1", "p2"))
        sink = _FakeSink(state, self.db)
        item = StackItem(
            ref="stack:900",
            stack_id="900",
            label="We Say Thee Nay!",
            kind="spell",
            controller="p1",
            source_object_id="900",
            context={"effects": [], "used_teamwork": True, "target_spell_ref": "stack:901"},
        )
        bound = bind_p2_b5_18_effect(
            sink,
            item,
            {"op": WE_SAY_THEE_NAY_OP, "p2_b5_18_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertTrue(bound["used_teamwork"])
        self.assertEqual(bound["target_spell_ref"], "stack:901")

        registry = default_semantic_choice_registry()
        with self.assertRaises(SemanticChoiceError):
            registry.handler_for_operation(WE_SAY_THEE_NAY_OP).prepare(
                {"op": WE_SAY_THEE_NAY_OP, "p2_b5_18_version": 99},
                sink,
            )


if __name__ == "__main__":
    unittest.main()
