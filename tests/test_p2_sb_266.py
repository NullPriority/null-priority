"""Focused Stage B tests for P2 Batch 6 ``p2-sb-266`` (``p2-b6-26``)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.damage_removal_09_choices import (
    CorporealProjectionChoiceHandler,
    CorporealProjectionTargetChoiceHandler,
    CovetousElegyChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_corporeal_covetous_runtime import (
    CORPOREAL_PROJECTION_MODE_NORMAL,
    CORPOREAL_PROJECTION_MODE_OVERLOAD,
    CORPOREAL_PROJECTION_OP,
    CORPOREAL_PROJECTION_ORACLE_ID,
    CORPOREAL_PROJECTION_TARGET_OP,
    COVETOUS_ELEGY_OP,
    COVETOUS_ELEGY_ORACLE_ID,
    CorporealProjectionIntent,
    CovetousElegyIntent,
    bind_p2_b6_26_effect,
    create_myriad_attack_tokens,
    has_myriad,
    myriad_grant_count,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item


class _DummySink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=len(self.state.events) + 1,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.turn_order[0],
            phase="main1",
            step="main1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3")) -> tuple[GameState, CardDatabase, _DummySink]:
    db = CardDatabase(resolve_pinned_card_db())
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("stack", [])
    state = GameState(
        game_id="test-p2-sb-266",
        config=GameConfig(seed=266),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={s: "Test" for s in seats},
        commander_oracle_ids={s: "" for s in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = 3
    sink = _DummySink(state, db)
    return state, db, sink


def _add_creature(
    state: GameState,
    oid: str,
    seat: str,
    name: str,
    *,
    oracle_id: str = "",
    type_line: str = "Creature \u2014 Human",
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=f"obj:{oid}",
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone="battlefield",
        owner=seat,
        controller=seat,
    )
    state.cards[oid] = card
    state.players[seat].zones["battlefield"].append(oid)
    return card


def _make_stack_item(ref: str, controller: str, op: str, **extra) -> StackItem:
    return make_effect_stack_item(
        ref=ref,
        stack_id=ref.replace(":", "_"),
        label=op,
        controller=controller,
        source_object_id=None,
        op=op,
        effect_fields={"controller": controller, **extra},
    )


class TestP2SB266(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_266(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b6_26.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = [h["card_name"] for h in data["handlers"]]
        self.assertEqual(names, ["Corporeal Projection", "Covetous Elegy"])
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(CORPOREAL_PROJECTION_OP))
        self.assertIsNotNone(registry.handler_for_operation(CORPOREAL_PROJECTION_TARGET_OP))
        self.assertIsNotNone(registry.handler_for_operation(COVETOUS_ELEGY_OP))

        db = CardDatabase(resolve_pinned_card_db())
        cp_rec = db.by_oracle_id(CORPOREAL_PROJECTION_ORACLE_ID)
        ce_rec = db.by_oracle_id(COVETOUS_ELEGY_ORACLE_ID)
        self.assertEqual(cp_rec.name, "Corporeal Projection")
        self.assertEqual(ce_rec.name, "Covetous Elegy")

    def test_corporeal_projection_normal_target_and_myriad_tokens_p2_sb_266(self) -> None:
        state, db, sink = _make_state(("p1", "p2", "p3"))
        c1 = _add_creature(state, "c1", "p1", "Alpha")
        c2 = _add_creature(state, "c2", "p1", "Beta")
        _add_creature(state, "c3", "p2", "Opponent Guy")

        item = _make_stack_item("stack:cp1", "p1", CORPOREAL_PROJECTION_OP)
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": CORPOREAL_PROJECTION_OP, "controller": "p1"}
        )
        self.assertEqual(bound["op"], CORPOREAL_PROJECTION_OP)

        handler = CorporealProjectionChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        comp = handler.complete(
            sink, item, prep.continuation_effect, prep.request, CORPOREAL_PROJECTION_MODE_NORMAL
        )
        self.assertEqual(len(comp.prepend_effects), 1)
        target_effect = comp.prepend_effects[0]

        t_handler = CorporealProjectionTargetChoiceHandler()
        t_prep = t_handler.prepare(sink, item, target_effect)
        self.assertIsInstance(t_prep.request.choice, ObjectChoice)
        self.assertEqual(t_prep.request.choice.legal_refs, ("obj:c1", "obj:c2"))

        # Reject opponent creature as target.
        with self.assertRaises(SemanticChoiceError):
            t_handler.complete(sink, item, t_prep.continuation_effect, t_prep.request, ["obj:c3"])

        t_comp = t_handler.complete(
            sink, item, t_prep.continuation_effect, t_prep.request, ["obj:c1"]
        )
        intent = t_comp.intents[0]
        self.assertIsInstance(intent, CorporealProjectionIntent)
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["overloaded"])
        self.assertTrue(has_myriad(sink, c1))
        self.assertFalse(has_myriad(sink, c2))
        self.assertEqual(myriad_grant_count(sink, c1), 1)

        # Attacking p2 with myriad in a 3-player game creates 1 token attacking p3.
        tokens = create_myriad_attack_tokens(
            sink, c1, controller="p1", defending_player="p2"
        )
        self.assertEqual(len(tokens), 1)
        tok_card = next(c for c in state.cards.values() if c.ref == tokens[0])
        self.assertTrue(tok_card.is_token)
        self.assertTrue(tok_card.tapped)
        self.assertEqual(tok_card.annotations["attacking_player"], "p3")

        # Next turn: end-of-turn myriad grant expires.
        state.turn_sequence = 4
        self.assertFalse(has_myriad(sink, c1))

    def test_corporeal_projection_overload_grants_all_p2_sb_266(self) -> None:
        state, db, sink = _make_state(("p1", "p2", "p3"))
        c1 = _add_creature(state, "c1", "p1", "Alpha")
        c2 = _add_creature(state, "c2", "p1", "Beta")
        c3 = _add_creature(state, "c3", "p2", "Enemy")

        item = _make_stack_item("stack:cp2", "p1", CORPOREAL_PROJECTION_OP)
        handler = CorporealProjectionChoiceHandler()
        prep = handler.prepare(
            sink, item, {"op": CORPOREAL_PROJECTION_OP, "controller": "p1"}
        )
        comp = handler.complete(
            sink, item, prep.continuation_effect, prep.request, CORPOREAL_PROJECTION_MODE_OVERLOAD
        )
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["overloaded"])
        self.assertEqual(details["granted_count"], 2)
        self.assertTrue(has_myriad(sink, c1))
        self.assertTrue(has_myriad(sink, c2))
        self.assertFalse(has_myriad(sink, c3))

    def test_corporeal_projection_prebound_overload_p2_sb_266(self) -> None:
        state, db, sink = _make_state(("p1", "p2"))
        _add_creature(state, "c1", "p1", "Alpha")
        item = _make_stack_item("stack:cp3", "p1", CORPOREAL_PROJECTION_OP, overloaded=True)
        bound = bind_p2_b6_26_effect(sink, item, {"op": CORPOREAL_PROJECTION_OP, "controller": "p1"})
        self.assertTrue(bound["overloaded"])
        handler = CorporealProjectionChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_covetous_elegy_apnap_keep_two_sacrifice_rest_treasures_p2_sb_266(self) -> None:
        state, db, sink = _make_state(("p1", "p2", "p3"))
        # p1 has 3 creatures -> keeps 2, sacrifices 1
        _add_creature(state, "p1_a", "p1", "P1 A")
        _add_creature(state, "p1_b", "p1", "P1 B")
        _add_creature(state, "p1_c", "p1", "P1 C")
        # p2 has 4 creatures -> keeps 2, sacrifices 2
        _add_creature(state, "p2_a", "p2", "P2 A")
        _add_creature(state, "p2_b", "p2", "P2 B")
        _add_creature(state, "p2_c", "p2", "P2 C")
        _add_creature(state, "p2_d", "p2", "P2 D")
        # p3 has 1 creature -> keeps 1 (or 0); keeps 1 here
        _add_creature(state, "p3_a", "p3", "P3 A")

        item = _make_stack_item("stack:ce1", "p1", COVETOUS_ELEGY_OP)
        _, bound = _bind_original_occurrence_result(
            sink, item, {"op": COVETOUS_ELEGY_OP, "controller": "p1"}
        )
        handler = CovetousElegyChoiceHandler()

        # Round 1: p1 chooses 2 creatures (rejects 3).
        p1_prep = handler.prepare(sink, item, bound)
        self.assertEqual(p1_prep.request.public_context["choosing_player"], "p1")
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                item,
                p1_prep.continuation_effect,
                p1_prep.request,
                ["obj:p1_a", "obj:p1_b", "obj:p1_c"],
            )
        p1_comp = handler.complete(
            sink,
            item,
            p1_prep.continuation_effect,
            p1_prep.request,
            ["obj:p1_a", "obj:p1_b"],
        )
        self.assertEqual(len(p1_comp.prepend_effects), 1)

        # Round 2: p2 chooses 2 creatures.
        p2_prep = handler.prepare(sink, item, p1_comp.prepend_effects[0])
        self.assertEqual(p2_prep.request.public_context["choosing_player"], "p2")
        p2_comp = handler.complete(
            sink,
            item,
            p2_prep.continuation_effect,
            p2_prep.request,
            ["obj:p2_a", "obj:p2_b"],
        )
        self.assertEqual(len(p2_comp.prepend_effects), 1)

        # Round 3: p3 chooses 1 creature.
        p3_prep = handler.prepare(sink, item, p2_comp.prepend_effects[0])
        self.assertEqual(p3_prep.request.public_context["choosing_player"], "p3")
        p3_comp = handler.complete(
            sink,
            item,
            p3_prep.continuation_effect,
            p3_prep.request,
            ["obj:p3_a"],
        )
        intent = p3_comp.intents[0]
        self.assertIsInstance(intent, CovetousElegyIntent)

        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["sacrificed_count"], 3)  # p1_c, p2_c, p2_d
        self.assertEqual(details["opponent_creature_count"], 3)  # p2_a, p2_b, p3_a
        self.assertEqual(details["treasure_count"], 3)
        self.assertEqual(state.cards["p1_c"].zone, "graveyard")
        self.assertEqual(state.cards["p2_c"].zone, "graveyard")
        self.assertEqual(state.cards["p2_d"].zone, "graveyard")
        self.assertEqual(state.cards["p1_a"].zone, "battlefield")
        self.assertEqual(state.cards["p3_a"].zone, "battlefield")

    def test_covetous_elegy_skips_empty_board_and_counts_post_sac_p2_sb_266(self) -> None:
        state, db, sink = _make_state(("p1", "p2", "p3"))
        # p1 has 0 creatures (skipped)
        # p2 has 3 creatures -> keeps 2, sacrifices 1
        _add_creature(state, "p2_1", "p2", "Two 1")
        _add_creature(state, "p2_2", "p2", "Two 2")
        _add_creature(state, "p2_3", "p2", "Two 3")
        # p3 has 1 creature -> keeps 0, sacrifices 1
        _add_creature(state, "p3_1", "p3", "Three 1")

        item = _make_stack_item("stack:ce2", "p1", COVETOUS_ELEGY_OP)
        handler = CovetousElegyChoiceHandler()

        prep1 = handler.prepare(sink, item, {"op": COVETOUS_ELEGY_OP, "controller": "p1"})
        self.assertEqual(prep1.request.public_context["choosing_player"], "p2")
        comp1 = handler.complete(
            sink, item, prep1.continuation_effect, prep1.request, ["obj:p2_1", "obj:p2_2"]
        )

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertEqual(prep2.request.public_context["choosing_player"], "p3")
        comp2 = handler.complete(
            sink, item, prep2.continuation_effect, prep2.request, []
        )
        actor, details = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["sacrificed_count"], 2)  # p2_3, p3_1
        self.assertEqual(details["opponent_creature_count"], 2)  # p2_1, p2_2
        self.assertEqual(details["treasure_count"], 2)
        for tref in details["treasure_refs"]:
            tcard = next(c for c in state.cards.values() if c.ref == tref)
            self.assertTrue(tcard.is_token)
            self.assertTrue(tcard.tapped)
            self.assertEqual(tcard.controller, "p1")
            self.assertEqual(tcard.printed_name, "Treasure")


if __name__ == "__main__":
    unittest.main()
