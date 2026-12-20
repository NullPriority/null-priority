"""Stage B tests for P2 Batch 6 ``p2-sb-290`` (``p2-b6-50``).

Covers:
1. Wizard Mentor — ``{T}: Return this creature and target creature you control
   to their owner's hand.``
2. Dread Slaver — ``Whenever a creature dealt damage by this creature this turn
   dies, return it to the battlefield under your control. That creature is a
   black Zombie in addition to its other colors and types.``
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.reanimate_graveyard_wizard_dread_choices import (
    DreadSlaverChoiceHandler,
    WizardMentorChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.reanimate_graveyard_wizard_dread_runtime import (
    DREAD_SLAVER_DAMAGE_STATS_KEY,
    DREAD_SLAVER_OP,
    DREAD_SLAVER_STATS_KEY,
    DREAD_SLAVER_ZOMBIE_ANNOTATION,
    WIZARD_MENTOR_OP,
    WIZARD_MENTOR_STATS_KEY,
    DreadSlaverIntent,
    WizardMentorIntent,
    dread_slaver_reanimate_colors_and_subtypes,
    record_dread_slaver_damage,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

WIZARD_MENTOR_OID = "a1fb1b77-a49f-4447-bbe0-156407f192e2"
DREAD_SLAVER_OID = "8110f092-41b0-4e53-a7d7-f7e3cbc4a52a"
GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player="p1",
            phase="main1",
            step="main1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(card_db: CardDatabase, turn_sequence: int = 1) -> tuple[GameState, _FakeSink]:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    for ps in players.values():
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack", "command"):
            ps.zones.setdefault(zone, [])
    state = GameState(
        game_id="test_p2_sb_290",
        config=GameConfig(seed=290),
        players=players,
        turn_order=["p1", "p2"],
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": [], "p2": []},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    return state, _FakeSink(state, card_db)


def _add_card(
    state: GameState,
    card_db: CardDatabase,
    *,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann: dict = {}
    if type_line is not None:
        ann["type_line"] = type_line
    else:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and rec.type_line:
            ann["type_line"] = rec.type_line
    card = CardInstance(
        object_id=object_id,
        ref=f"ref_{object_id}",
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb290(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_290(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_50.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn("Wizard Mentor", by_name)
        self.assertIn("Dread Slaver", by_name)

        wm_db = self.card_db.by_oracle_id(WIZARD_MENTOR_OID)
        ds_db = self.card_db.by_oracle_id(DREAD_SLAVER_OID)
        self.assertIsNotNone(wm_db)
        self.assertIsNotNone(ds_db)
        self.assertEqual(
            by_name["Wizard Mentor"]["nodes"][0]["match"]["exact_material"],
            wm_db.oracle_text,
        )
        self.assertEqual(
            by_name["Dread Slaver"]["nodes"][0]["match"]["exact_material"],
            ds_db.oracle_text,
        )
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        self.assertIn(WIZARD_MENTOR_OP, registry.operations)
        self.assertIn(DREAD_SLAVER_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(WIZARD_MENTOR_OP),
            WizardMentorChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(DREAD_SLAVER_OP),
            DreadSlaverChoiceHandler,
        )

    def test_wizard_mentor_bounces_self_and_target_to_owners_hand_p2_sb_290(self) -> None:
        state, sink = _make_state(self.card_db)
        mentor = _add_card(
            state,
            self.card_db,
            object_id="1",
            oracle_id=WIZARD_MENTOR_OID,
            printed_name="Wizard Mentor",
            zone="battlefield",
            owner="p1",
        )
        stolen = _add_card(
            state,
            self.card_db,
            object_id="2",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p1",
            type_line="Creature — Bear",
        )
        opp_creature = _add_card(
            state,
            self.card_db,
            object_id="3",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
        )
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label="Wizard Mentor ability",
            kind="activated_ability",
            controller="p1",
            source_object_id=mentor.object_id,
            context={"effects": [{"op": WIZARD_MENTOR_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink,
            item,
            {"op": WIZARD_MENTOR_OP, "source_ref": mentor.ref},
        )
        handler = WizardMentorChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(mentor.ref, prep.request.choice.legal_refs)
        self.assertIn(stolen.ref, prep.request.choice.legal_refs)
        self.assertNotIn(opp_creature.ref, prep.request.choice.legal_refs)

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, stolen.ref)
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], WizardMentorIntent)
        _, details = execute_creation_intent(sink, completion.intents[0])

        self.assertTrue(details["source_returned"])
        self.assertTrue(details["target_returned"])
        self.assertEqual(mentor.zone, "hand")
        self.assertEqual(mentor.controller, "p1")
        self.assertIn(mentor.object_id, state.players["p1"].zones["hand"])
        self.assertEqual(stolen.zone, "hand")
        self.assertEqual(stolen.controller, "p2")
        self.assertIn(stolen.object_id, state.players["p2"].zones["hand"])
        self.assertEqual(opp_creature.zone, "battlefield")
        self.assertEqual(len(state.players["p1"].stats[WIZARD_MENTOR_STATS_KEY]), 1)

    def test_wizard_mentor_target_self_deduplicates_p2_sb_290(self) -> None:
        state, sink = _make_state(self.card_db)
        mentor = _add_card(
            state,
            self.card_db,
            object_id="10",
            oracle_id=WIZARD_MENTOR_OID,
            printed_name="Wizard Mentor",
            zone="battlefield",
            owner="p1",
        )
        intent = WizardMentorIntent(
            controller="p1",
            source_ref=mentor.ref,
            target_ref=mentor.ref,
            source_object_id=mentor.object_id,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["reason"], "bounced_self_only")
        self.assertEqual(details["returned_object_ids"], [mentor.object_id])
        self.assertEqual(mentor.zone, "hand")
        self.assertEqual(state.players["p1"].zones["hand"].count(mentor.object_id), 1)

    def test_wizard_mentor_illegal_target_at_resolution_p2_sb_290(self) -> None:
        state, sink = _make_state(self.card_db)
        mentor = _add_card(
            state,
            self.card_db,
            object_id="20",
            oracle_id=WIZARD_MENTOR_OID,
            printed_name="Wizard Mentor",
            zone="battlefield",
            owner="p1",
        )
        target = _add_card(
            state,
            self.card_db,
            object_id="21",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p1",
            type_line="Creature — Bear",
        )
        intent = WizardMentorIntent(
            controller="p1",
            source_ref=mentor.ref,
            target_ref=target.ref,
            source_object_id=mentor.object_id,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["reason"], "target_illegal_at_resolution")
        self.assertFalse(details["source_returned"])
        self.assertFalse(details["target_returned"])
        self.assertEqual(mentor.zone, "battlefield")

    def test_dread_slaver_reanimates_as_black_zombie_p2_sb_290(self) -> None:
        state, sink = _make_state(self.card_db, turn_sequence=3)
        slaver = _add_card(
            state,
            self.card_db,
            object_id="30",
            oracle_id=DREAD_SLAVER_OID,
            printed_name="Dread Slaver",
            zone="battlefield",
            owner="p1",
        )
        bear = _add_card(
            state,
            self.card_db,
            object_id="31",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        bear.annotations["colors"] = ["G"]
        record_dread_slaver_damage(sink, slaver.ref, bear.ref, turn_sequence=3, controller="p1")
        self.assertEqual(len(state.players["p1"].stats[DREAD_SLAVER_DAMAGE_STATS_KEY]), 1)

        # Simulate bear dying to p2's graveyard
        state.players["p2"].zones["battlefield"].remove(bear.object_id)
        bear.zone = "graveyard"
        state.players["p2"].zones["graveyard"].append(bear.object_id)

        item = StackItem(
            ref="stk_ds",
            stack_id="2",
            label="Dread Slaver trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=slaver.object_id,
            context={"effects": [{"op": DREAD_SLAVER_OP}]},
        )
        _, bound = _bind_original_occurrence_result(
            sink,
            item,
            {
                "op": DREAD_SLAVER_OP,
                "source_ref": slaver.ref,
                "target_ref": bear.ref,
                "target_object_id": bear.object_id,
                "turn_sequence": 3,
            },
        )
        handler = DreadSlaverChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], DreadSlaverIntent)

        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["reanimated"])
        self.assertEqual(details["reason"], "reanimated_as_black_zombie")
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.controller, "p1")
        self.assertIn(bear.object_id, state.players["p1"].zones["battlefield"])
        self.assertIn(DREAD_SLAVER_ZOMBIE_ANNOTATION, bear.annotations)
        traits = dread_slaver_reanimate_colors_and_subtypes(sink, bear)
        self.assertIn("B", traits["colors"])
        self.assertIn("G", traits["colors"])
        self.assertIn("zombie", traits["subtypes"])
        self.assertIn("bear", traits["subtypes"])
        self.assertEqual(len(state.players["p1"].stats[DREAD_SLAVER_STATS_KEY]), 1)

    def test_dread_slaver_ignores_undamaged_or_wrong_turn_or_exiled_p2_sb_290(self) -> None:
        state, sink = _make_state(self.card_db, turn_sequence=4)
        slaver = _add_card(
            state,
            self.card_db,
            object_id="40",
            oracle_id=DREAD_SLAVER_OID,
            printed_name="Dread Slaver",
            zone="battlefield",
            owner="p1",
        )
        bear_old = _add_card(
            state,
            self.card_db,
            object_id="41",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Bear",
        )
        # Damage recorded on an earlier turn (turn 2 != turn 4)
        record_dread_slaver_damage(sink, slaver.ref, bear_old.ref, turn_sequence=2, controller="p1")
        _, d_old = execute_creation_intent(
            sink,
            DreadSlaverIntent(
                controller="p1",
                source_ref=slaver.ref,
                target_ref=bear_old.ref,
                target_object_id=bear_old.object_id,
                turn_sequence=4,
            ),
        )
        self.assertFalse(d_old["reanimated"])
        self.assertEqual(d_old["reason"], "not_damaged_by_source_this_turn")
        self.assertEqual(bear_old.zone, "graveyard")

        # Exiled instead of in graveyard
        bear_exiled = _add_card(
            state,
            self.card_db,
            object_id="42",
            oracle_id=GRIZZLY_BEARS_OID,
            printed_name="Grizzly Bears",
            zone="exile",
            owner="p2",
            type_line="Creature — Bear",
        )
        _, d_exiled = execute_creation_intent(
            sink,
            DreadSlaverIntent(
                controller="p1",
                source_ref=slaver.ref,
                target_ref=bear_exiled.ref,
                target_object_id=bear_exiled.object_id,
                turn_sequence=4,
                damaged_by_source=True,
            ),
        )
        self.assertFalse(d_exiled["reanimated"])
        self.assertEqual(d_exiled["reason"], "target_not_in_graveyard")
        self.assertEqual(bear_exiled.zone, "exile")


if __name__ == "__main__":
    unittest.main()
