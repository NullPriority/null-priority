"""Unit tests for P2 Stage B batch ``p2-sb-291`` (``p2-b6-51``).

Cards:
1. Engulfing Slagwurm (``0340cfcb-fc96-40d2-8175-31a0093615bb``)
2. Frontier Mastodon (``ae81040b-572d-4906-bacc-e7bae16e1130``)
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
from quorune.semantic_runtime.tokens_counters_04_runtime import (
    MASTODON_CAPABILITY,
    MASTODON_ENTER_WITH_COUNTER,
    MASTODON_ENTER_WITHOUT_COUNTER,
    MASTODON_EVENT,
    MASTODON_NAME,
    MASTODON_OP,
    MASTODON_ORACLE_ID,
    SLAGWURM_CAPABILITY,
    SLAGWURM_EVENT,
    SLAGWURM_NAME,
    SLAGWURM_OP,
    SLAGWURM_ORACLE_ID,
    EngulfingSlagwurmIntent,
    FrontierMastodonIntent,
    bind_p2_b6_51_effect,
    controller_has_ferocious,
)
from tests.common import resolve_pinned_card_db
from stack_item_support import make_effect_stack_item as _build_effect_stack_item

WIRE_SPEC_PATH = (
    Path(__file__).resolve().parent.parent
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b6_51.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=len(self.state.events) + 1,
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


def _make_state(turn_sequence: int = 1) -> GameState:
    players = {
        "p1": PlayerState(seat="p1", name="p1", in_game=True),
        "p2": PlayerState(seat="p2", name="p2", in_game=True),
    }
    state = GameState(
        game_id="test_p2_sb_291",
        config=GameConfig(seed=291),
        players=players,
        turn_order=("p1", "p2"),
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
    state.active_player = "p1"
    state.phase = "combat"
    state.step = "declare_blockers"
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("stack", [])
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    controller: str,
    owner: str | None = None,
    zone: str = "battlefield",
    annotations: dict | None = None,
    counters: dict | None = None,
) -> CardInstance:
    owner_seat = owner or controller
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner_seat,
        controller=controller,
    )
    if counters:
        card.counters = dict(counters)
    state.cards[object_id] = card
    state.players[owner_seat].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    extra_context: dict | None = None,
) -> StackItem:
    return _build_effect_stack_item(
        ref=ref, stack_id=ref, label=label, kind="triggered_ability", controller=controller,
        source_object_id=source_object_id, op=op,
        effect_fields={"p2_b6_51_version": 1, "player": "$controller"}, extra_context=extra_context,
    )


class TestP2Sb291(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_291(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(SLAGWURM_NAME, by_name)
        self.assertIn(MASTODON_NAME, by_name)

        slag_rec = self.db.by_oracle_id(SLAGWURM_ORACLE_ID)
        mast_rec = self.db.by_oracle_id(MASTODON_ORACLE_ID)
        self.assertEqual(slag_rec.name, SLAGWURM_NAME)
        self.assertEqual(mast_rec.name, MASTODON_NAME)
        self.assertEqual(
            by_name[SLAGWURM_NAME]["nodes"][0]["match"]["exact_material"],
            slag_rec.oracle_text,
        )
        self.assertEqual(
            by_name[MASTODON_NAME]["nodes"][0]["match"]["exact_material"],
            mast_rec.oracle_text,
        )

        registry = default_semantic_choice_registry()
        self.assertIn(SLAGWURM_OP, registry.operations)
        self.assertIn(MASTODON_OP, registry.operations)
        self.assertEqual(
            registry.handler_for_operation(SLAGWURM_OP).capability,
            SLAGWURM_CAPABILITY,
        )
        self.assertEqual(
            registry.handler_for_operation(MASTODON_OP).capability,
            MASTODON_CAPABILITY,
        )

    def test_engulfing_slagwurm_destroys_and_gains_life_p2_sb_291(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        slag = _add_card(
            state,
            object_id="obj_slag",
            ref="slag_1",
            oracle_id=SLAGWURM_ORACLE_ID,
            printed_name=SLAGWURM_NAME,
            controller="p1",
            annotations={"type_line": "Creature — Wurm", "power": 7, "toughness": 7},
        )
        bear = _add_card(
            state,
            object_id="obj_bear",
            ref="bear_1",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name="Runeclaw Bear",
            controller="p2",
            annotations={"type_line": "Creature — Bear", "power": 2, "toughness": 3},
            counters={"+1/+1": 2},
        )
        item = _make_stack_item(
            ref="stk_slag_1",
            label=SLAGWURM_NAME,
            controller="p1",
            source_object_id=slag.ref,
            op=SLAGWURM_OP,
            extra_context={"combat_creature_ref": bear.ref},
        )
        effect = bind_p2_b6_51_effect(sink, item, {"op": SLAGWURM_OP})
        self.assertIsNotNone(effect)
        self.assertEqual(effect["combat_creature_ref"], bear.ref)

        handler = default_semantic_choice_registry().handler_for_operation(SLAGWURM_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (bear.ref,))

        completion = handler.complete(sink, item, prep.continuation_effect, prep.request, bear.ref)
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, EngulfingSlagwurmIntent)

        p1_life_before = state.players["p1"].life
        actor, details = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["destroyed"])
        self.assertFalse(details["indestructible"])
        self.assertEqual(details["toughness"], 5)
        self.assertEqual(details["life_gained"], 5)
        self.assertEqual(bear.zone, "graveyard")
        self.assertIn(bear.object_id, state.players["p2"].zones["graveyard"])
        self.assertEqual(state.players["p1"].life, p1_life_before + 5)
        self.assertEqual(state.events[-1].code, SLAGWURM_EVENT)

    def test_engulfing_slagwurm_indestructible_still_gains_life_p2_sb_291(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        slag = _add_card(
            state,
            object_id="obj_slag_ind",
            ref="slag_ind",
            oracle_id=SLAGWURM_ORACLE_ID,
            printed_name=SLAGWURM_NAME,
            controller="p1",
            annotations={"type_line": "Creature — Wurm", "power": 7, "toughness": 7},
        )
        blocker = _add_card(
            state,
            object_id="obj_wall",
            ref="wall_1",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name="Indestructible Wall",
            controller="p2",
            annotations={
                "type_line": "Creature — Wall",
                "power": 0,
                "toughness": 6,
                "indestructible": True,
            },
        )
        p1_life_before = state.players["p1"].life
        _, details = execute_creation_intent(
            sink,
            EngulfingSlagwurmIntent(
                controller="p1",
                source_ref=slag.ref,
                combat_creature_ref=blocker.ref,
            ),
        )
        self.assertFalse(details["destroyed"])
        self.assertTrue(details["indestructible"])
        self.assertEqual(blocker.zone, "battlefield")
        self.assertEqual(details["life_gained"], 6)
        self.assertEqual(state.players["p1"].life, p1_life_before + 6)

    def test_engulfing_slagwurm_lki_and_empty_auto_continue_p2_sb_291(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        item = _make_stack_item(
            ref="stk_slag_empty",
            label=SLAGWURM_NAME,
            controller="p1",
            source_object_id="slag_gone",
            op=SLAGWURM_OP,
        )
        handler = default_semantic_choice_registry().handler_for_operation(SLAGWURM_OP)
        prep = handler.prepare(sink, item, {"op": SLAGWURM_OP, "controller": "p1", "source_ref": "slag_gone"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

        p1_life_before = state.players["p1"].life
        _, details = execute_creation_intent(
            sink,
            EngulfingSlagwurmIntent(
                controller="p1",
                source_ref="slag_gone",
                combat_creature_ref="vanished_1",
                lki_toughness=4,
            ),
        )
        self.assertTrue(details["left_battlefield"])
        self.assertFalse(details["destroyed"])
        self.assertEqual(details["life_gained"], 4)
        self.assertEqual(state.players["p1"].life, p1_life_before + 4)

    def test_frontier_mastodon_ferocious_met_and_boosted_p2_sb_291(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        mastodon = _add_card(
            state,
            object_id="obj_mast",
            ref="mast_1",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name=MASTODON_NAME,
            controller="p1",
            annotations={"type_line": "Creature — Elephant", "power": 3, "toughness": 2},
        )
        _add_card(
            state,
            object_id="obj_ally",
            ref="ally_1",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name="Ally",
            controller="p1",
            annotations={"type_line": "Creature — Beast", "power": 3, "toughness": 3},
            counters={"+1/+1": 1},
        )
        self.assertTrue(controller_has_ferocious(sink, "p1", exclude_ref=mastodon.ref))

        item = _make_stack_item(
            ref="stk_mast_1",
            label=MASTODON_NAME,
            controller="p1",
            source_object_id=mastodon.ref,
            op=MASTODON_OP,
        )
        effect = bind_p2_b6_51_effect(sink, item, {"op": MASTODON_OP})
        handler = default_semantic_choice_registry().handler_for_operation(MASTODON_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (MASTODON_ENTER_WITH_COUNTER,))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink, item, prep.continuation_effect, prep.request, MASTODON_ENTER_WITHOUT_COUNTER
            )

        completion = handler.complete(
            sink, item, prep.continuation_effect, prep.request, MASTODON_ENTER_WITH_COUNTER
        )
        intent = completion.intents[0]
        self.assertIsInstance(intent, FrontierMastodonIntent)
        self.assertTrue(intent.ferocious_met)

        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["ferocious_met"])
        self.assertEqual(details["counters_added"], 1)
        self.assertEqual(mastodon.counters.get("+1/+1"), 1)
        self.assertEqual(state.events[-1].code, MASTODON_EVENT)

    def test_frontier_mastodon_no_ferocious_and_excludes_self_p2_sb_291(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        mastodon = _add_card(
            state,
            object_id="obj_mast_2",
            ref="mast_2",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name=MASTODON_NAME,
            controller="p1",
            annotations={"type_line": "Creature — Elephant", "power": 5, "toughness": 2},
        )
        # Opponent's 7/7 does not satisfy controller's ferocious.
        _add_card(
            state,
            object_id="obj_opp_big",
            ref="opp_big_1",
            oracle_id=SLAGWURM_ORACLE_ID,
            printed_name=SLAGWURM_NAME,
            controller="p2",
            annotations={"type_line": "Creature — Wurm", "power": 7, "toughness": 7},
        )
        # Controller's other creature only has power 3.
        _add_card(
            state,
            object_id="obj_small",
            ref="small_1",
            oracle_id=MASTODON_ORACLE_ID,
            printed_name="Small Beast",
            controller="p1",
            annotations={"type_line": "Creature — Beast", "power": 3, "toughness": 3},
        )
        self.assertFalse(controller_has_ferocious(sink, "p1", exclude_ref=mastodon.ref))

        item = _make_stack_item(
            ref="stk_mast_2",
            label=MASTODON_NAME,
            controller="p1",
            source_object_id=mastodon.ref,
            op=MASTODON_OP,
        )
        effect = bind_p2_b6_51_effect(sink, item, {"op": MASTODON_OP})
        handler = default_semantic_choice_registry().handler_for_operation(MASTODON_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertEqual(prep.request.choice.legal_values, (MASTODON_ENTER_WITHOUT_COUNTER,))
        completion = handler.complete(
            sink, item, prep.continuation_effect, prep.request, MASTODON_ENTER_WITHOUT_COUNTER
        )
        _, details = execute_creation_intent(sink, completion.intents[0])
        self.assertFalse(details["ferocious_met"])
        self.assertEqual(details["counters_added"], 0)
        self.assertEqual(int((getattr(mastodon, "counters", None) or {}).get("+1/+1", 0)), 0)


if __name__ == "__main__":
    unittest.main()
