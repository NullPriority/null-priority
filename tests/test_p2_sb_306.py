"""Unit tests for P2 Stage B batch ``p2-sb-306`` (``p2-b7-06``):
1. Aegar, the Freezing Flame
2. Arcane Investigator
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_draw_library_02_runtime import (
    AEGAR_CAPABILITY,
    AEGAR_EVENT,
    AEGAR_OP,
    AEGAR_STATS_KEY,
    ARCANE_INVESTIGATOR_BRANCH_DRAW,
    ARCANE_INVESTIGATOR_BRANCH_LOOK,
    ARCANE_INVESTIGATOR_CAPABILITY,
    ARCANE_INVESTIGATOR_EVENT,
    ARCANE_INVESTIGATOR_OP,
    ARCANE_INVESTIGATOR_STATS_KEY,
    AegarExcessDamageDrawIntent,
    ArcaneInvestigatorIntent,
    aegar_should_trigger,
    arcane_investigator_branch,
    arcane_investigator_roll,
    record_damage_dealt_this_turn,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db

AEGAR_OID = "592d847e-e3f3-425d-89f9-01ab533ad581"
ARCANE_INVESTIGATOR_OID = "19b229c4-1c21-4c7c-a25e-4e8c1cd4ed4b"

SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b7_06.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 42,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-p2-sb-306",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    return state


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
    ctrl = controller if controller is not None else owner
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
    if zone in state.players[owner].zones:
        state.players[owner].zones[zone].append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    stack_id: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_context: dict | None = None,
) -> StackItem:
    ctx: dict = {"effects": [{"op": op, "player": "$controller"}]}
    if extra_context:
        ctx.update(extra_context)
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None,
        context=ctx,
    )


class TestP2SB306(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()
        cls.spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))

    def test_wire_spec_matches_db_and_registry_p2_sb_306(self) -> None:
        handlers = {h["card_name"]: h for h in self.spec["handlers"]}
        self.assertEqual(
            set(handlers.keys()),
            {"Aegar, the Freezing Flame", "Arcane Investigator"},
        )
        for name, oid in (
            ("Aegar, the Freezing Flame", AEGAR_OID),
            ("Arcane Investigator", ARCANE_INVESTIGATOR_OID),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            handler = handlers[name]
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            node = handler["nodes"][0]
            self.assertEqual(node["match"]["exact_material"], rec.oracle_text)
            self.assertTrue(node["lowerable"])

        self.assertIsNotNone(self.registry.handler_for_operation(AEGAR_OP))
        self.assertIsNotNone(self.registry.handler_for_operation(ARCANE_INVESTIGATOR_OP))

    def test_aegar_triggers_on_giant_wizard_or_spell_excess_damage_p2_sb_306(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        aegar = _add_card(
            state,
            object_id="1",
            ref="obj:aegar",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="battlefield",
            owner="p1",
        )
        victim = _add_card(
            state,
            object_id="2",
            ref="obj:opp_creature",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="battlefield",
            owner="p2",
        )
        lib_card = _add_card(
            state,
            object_id="3",
            ref="obj:lib1",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="library",
            owner="p1",
        )
        # Direct excess damage by a Giant/Wizard (Aegar itself) triggers.
        self.assertTrue(
            aegar_should_trigger(
                sink,
                "p1",
                victim.ref,
                excess_amount=2,
                damage_source_ref=aegar.ref,
            )
        )
        # Direct excess damage by a spell controlled by p1 triggers.
        self.assertTrue(
            aegar_should_trigger(
                sink,
                "p1",
                victim.ref,
                excess_amount=1,
                damage_source_controller="p1",
                damage_source_is_spell=True,
            )
        )
        # Intervening-if satisfied by earlier qualifying damage this turn.
        record_damage_dealt_this_turn(
            sink,
            controller="p1",
            victim_ref=victim.ref,
            damage_source_ref=aegar.ref,
            damage_source_controller="p1",
            amount=1,
            excess_amount=0,
        )
        self.assertTrue(
            aegar_should_trigger(
                sink,
                "p1",
                victim.ref,
                excess_amount=3,
                damage_source_controller="p1",
                damage_source_is_spell=False,
                damage_source_subtypes=("goblin",),
            )
        )

        item = _make_stack_item(
            ref="stack:aegar",
            stack_id="100",
            label="Aegar trigger",
            kind="triggered_ability",
            controller="p1",
            source_object_id=aegar.object_id,
            op=AEGAR_OP,
            extra_context={
                "victim_ref": victim.ref,
                "excess_amount": 2,
                "damage_source_ref": aegar.ref,
            },
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(AEGAR_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["drew_card"])
        self.assertEqual(details["reason"], "drew_card")
        self.assertEqual(state.players["p1"].zones["hand"], [lib_card.object_id])
        self.assertEqual(state.players["p1"].zones["library"], [])
        self.assertEqual(len(state.players["p1"].stats[AEGAR_STATS_KEY]), 1)
        self.assertEqual(state.events[-1].code, AEGAR_EVENT)

    def test_aegar_negative_conditions_and_empty_library_p2_sb_306(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        aegar = _add_card(
            state,
            object_id="1",
            ref="obj:aegar",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="battlefield",
            owner="p1",
        )
        opp_creature = _add_card(
            state,
            object_id="2",
            ref="obj:opp_c",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="battlefield",
            owner="p2",
        )
        own_creature = _add_card(
            state,
            object_id="3",
            ref="obj:own_c",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="battlefield",
            owner="p1",
        )
        # No excess damage.
        self.assertFalse(
            aegar_should_trigger(
                sink,
                "p1",
                opp_creature.ref,
                excess_amount=0,
                damage_source_ref=aegar.ref,
            )
        )
        # Victim controlled by Aegar's controller.
        self.assertFalse(
            aegar_should_trigger(
                sink,
                "p1",
                own_creature.ref,
                excess_amount=2,
                damage_source_ref=aegar.ref,
            )
        )
        # Victim is neither creature nor planeswalker.
        self.assertFalse(
            aegar_should_trigger(
                sink,
                "p1",
                "obj:opp_artifact",
                victim_controller="p2",
                victim_types=("artifact",),
                excess_amount=2,
                damage_source_ref=aegar.ref,
            )
        )
        # Non-Giant, non-Wizard, non-spell damage does not satisfy intervening-if.
        self.assertFalse(
            aegar_should_trigger(
                sink,
                "p1",
                opp_creature.ref,
                excess_amount=2,
                damage_source_controller="p1",
                damage_source_is_spell=False,
                damage_source_subtypes=("bear",),
            )
        )
        # Empty library handled gracefully.
        _, details = execute_creation_intent(
            sink,
            AegarExcessDamageDrawIntent(
                controller="p1",
                source_ref=aegar.ref,
                victim_ref=opp_creature.ref,
                excess_amount=2,
                qualifying_damage=True,
            ),
        )
        self.assertFalse(details["drew_card"])
        self.assertEqual(details["reason"], "library_empty")

    def test_arcane_investigator_roll_helper_and_bounds_p2_sb_306(self) -> None:
        state = _make_state(seed=77)
        sink = _FakeSink(state, self.card_db)
        occ1 = arcane_investigator_roll(
            sink, actor="p1", source_ref="obj:ai", stack_ref="stack:1"
        )
        occ2 = arcane_investigator_roll(
            sink, actor="p1", source_ref="obj:ai", stack_ref="stack:1"
        )
        self.assertEqual(occ1.results[0], occ2.results[0])
        self.assertTrue(1 <= occ1.results[0] <= 20)
        self.assertEqual(arcane_investigator_branch(1), ARCANE_INVESTIGATOR_BRANCH_DRAW)
        self.assertEqual(arcane_investigator_branch(9), ARCANE_INVESTIGATOR_BRANCH_DRAW)
        self.assertEqual(arcane_investigator_branch(10), ARCANE_INVESTIGATOR_BRANCH_LOOK)
        self.assertEqual(arcane_investigator_branch(20), ARCANE_INVESTIGATOR_BRANCH_LOOK)
        with self.assertRaises(SemanticNodeError):
            ArcaneInvestigatorIntent(controller="p1", source_ref="obj:ai", d20_roll=0)
        with self.assertRaises(SemanticNodeError):
            ArcaneInvestigatorIntent(controller="p1", source_ref="obj:ai", d20_roll=21)

    def test_arcane_investigator_1_to_9_draws_card_p2_sb_306(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        ai = _add_card(
            state,
            object_id="1",
            ref="obj:ai",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="battlefield",
            owner="p1",
        )
        top_card = _add_card(
            state,
            object_id="2",
            ref="obj:top",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack:ai_low",
            stack_id="200",
            label="Search the Room",
            kind="activated_ability",
            controller="p1",
            source_object_id=ai.object_id,
            op=ARCANE_INVESTIGATOR_OP,
            extra_context={"d20_roll_override": 5},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(ARCANE_INVESTIGATOR_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["d20_roll"], 5)
        self.assertEqual(details["branch"], ARCANE_INVESTIGATOR_BRANCH_DRAW)
        self.assertTrue(details["drew_card"])
        self.assertEqual(state.players["p1"].zones["hand"], [top_card.object_id])
        self.assertEqual(state.events[-1].code, ARCANE_INVESTIGATOR_EVENT)

    def test_arcane_investigator_10_to_20_look_three_hidden_info_p2_sb_306(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        ai = _add_card(
            state,
            object_id="1",
            ref="obj:ai",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="battlefield",
            owner="p1",
        )
        # Library list: index 0 is bottom, index -1 is top.
        c_deep = _add_card(
            state,
            object_id="10",
            ref="obj:deep",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="library",
            owner="p1",
        )
        c3 = _add_card(
            state,
            object_id="11",
            ref="obj:c3",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="library",
            owner="p1",
        )
        c2 = _add_card(
            state,
            object_id="12",
            ref="obj:c2",
            oracle_id=ARCANE_INVESTIGATOR_OID,
            printed_name="Arcane Investigator",
            zone="library",
            owner="p1",
        )
        c1 = _add_card(
            state,
            object_id="13",
            ref="obj:c1",
            oracle_id=AEGAR_OID,
            printed_name="Aegar, the Freezing Flame",
            zone="library",
            owner="p1",
        )
        item = _make_stack_item(
            ref="stack:ai_high",
            stack_id="201",
            label="Search the Room",
            kind="activated_ability",
            controller="p1",
            source_object_id=ai.object_id,
            op=ARCANE_INVESTIGATOR_OP,
            extra_context={"d20_roll_override": 17},
        )
        _, bound = _bind_original_occurrence_result(sink, item, item.context["effects"][0])
        handler = self.registry.handler_for_operation(ARCANE_INVESTIGATOR_OP)
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        # Legal refs are top-to-bottom: (c1, c2, c3).
        self.assertEqual(prep.request.choice.legal_refs, (c1.ref, c2.ref, c3.ref))
        # Hidden info: public_context omits card refs/identities.
        self.assertNotIn("legal_refs", prep.request.public_context)
        self.assertNotIn("looked_refs", prep.request.public_context)
        self.assertEqual(prep.request.public_context["looked_count"], 3)

        # Reject illegal selection.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                prep.continuation_effect,
                prep.request,
                {"chosen_hand_ref": c_deep.ref},
            )

        completion = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"chosen_hand_ref": c2.ref, "bottom_order": [c3.ref, c1.ref]},
        )
        actor, details = execute_creation_intent(sink, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["branch"], ARCANE_INVESTIGATOR_BRANCH_LOOK)
        self.assertEqual(details["looked_count"], 3)
        self.assertEqual(details["hand_count"], 1)
        self.assertEqual(details["bottomed_count"], 2)
        # Hidden info: public event details omit specific refs.
        self.assertNotIn("chosen_hand_ref", details)
        self.assertNotIn("bottom_order", details)

        # Chosen card went to hand.
        self.assertEqual(state.players["p1"].zones["hand"], [c2.object_id])
        self.assertEqual(c2.zone, "hand")
        # bottom_order=[c3, c1] -> c1 at index 0 (very bottom), c3 at index 1, c_deep at top.
        self.assertEqual(
            state.players["p1"].zones["library"],
            [c1.object_id, c3.object_id, c_deep.object_id],
        )
        # Controller-only record captures full details.
        rec = state.players["p1"].stats[ARCANE_INVESTIGATOR_STATS_KEY][-1]
        self.assertEqual(rec["chosen_hand_ref"], c2.ref)
        self.assertEqual(rec["bottom_order"], [c3.ref, c1.ref])


if __name__ == "__main__":
    unittest.main()
