"""Stage B unit tests for P2 Batch 5 ``p2-sb-237`` (``p2-b5-57``).

Covers:
1. Vengeful Villagers (``ad6442c2-7aa2-4c24-8133-f679a3499bde``)
2. Waterbender's Restoration (``285046f6-b3c4-4eb7-8712-9dffebabc762``)
"""

from __future__ import annotations

import json
import pathlib
import unittest

from quorune.carddb import CardDatabase
from quorune.model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    PlayerState,
    StackItem,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_mana_casting_09_runtime import (
    VENGEFUL_VILLAGERS_NAME,
    VENGEFUL_VILLAGERS_OP,
    VENGEFUL_VILLAGERS_ORACLE_ID,
    VENGEFUL_VILLAGERS_SAC_OP,
    VILLAGERS_OPTION_DECLINE,
    WATERBENDERS_RESTORATION_COST_OP,
    WATERBENDERS_RESTORATION_NAME,
    WATERBENDERS_RESTORATION_OP,
    WATERBENDERS_RESTORATION_ORACLE_ID,
    WATERBENDERS_RESTORATION_STATS_KEY,
    VengefulVillagersSacStunIntent,
    VengefulVillagersTapIntent,
    WaterbendersRestorationExileIntent,
    apply_waterbend_tap_cost,
    compute_waterbend_payment,
    execute_p2_b5_57_end_step_returns,
    legal_waterbend_tap_candidates,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from quorune.tap_state import STUN_COUNTER_NAME
from tests.common import resolve_pinned_card_db

SPEC_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "p2_b5_57.json"
)


class _Sink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        ev = Event(
            event_id=self._next_event_id,
            revision=self._next_event_id,
            turn_sequence=1,
            active_player="p1",
            phase="main1",
            step="main",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self._next_event_id += 1
        self.state.events.append(ev)


def _make_state() -> GameState:
    return GameState(
        game_id="test-p2-sb-237",
        config=GameConfig(seed=237),
        turn_order=("p1", "p2"),
        players={
            "p1": PlayerState(seat="p1", name="p1", in_game=True),
            "p2": PlayerState(seat="p2", name="p2", in_game=True),
        },
        cards={},
        deck_names={"p1": "d1", "p2": "d2"},
        commander_oracle_ids={"p1": (), "p2": ()},
        current_turn=None,
        last_normal_turn_player=None,
    )


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    type_line: str = "Creature — Human",
    tapped: bool = False,
    entered_this_turn: bool = False,
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
        is_token=is_token,
        entered_battlefield_turn_sequence=1 if entered_this_turn else 0,
        acquired_control_turn_count=0 if entered_this_turn else 1,
    )
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    op: str,
    label: str,
    kind: str = "spell",
    source_object_id: str = "1",
    extra: dict | None = None,
) -> StackItem:
    effect = {"op": op, "controller": controller, "source_ref": ref}
    if extra:
        effect.update(extra)
    return StackItem(
        ref=ref,
        stack_id=f"stack:{ref}",
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "trigger" else source_object_id,
        context={"effects": [effect]},
    )


class TestP2Sb237(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_wiring_p2_sb_237(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in (
            VENGEFUL_VILLAGERS_OP,
            VENGEFUL_VILLAGERS_SAC_OP,
            WATERBENDERS_RESTORATION_OP,
        ):
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        state = _make_state()
        sink = _Sink(state, self.card_db)
        item = _make_stack_item(
            ref="stk-vv",
            controller="p1",
            op=VENGEFUL_VILLAGERS_OP,
            label=VENGEFUL_VILLAGERS_NAME,
            kind="trigger",
        )
        raw_effect = item.context["effects"][0]
        bound_item, bound_effect = _bind_original_occurrence_result(sink, item, raw_effect)
        self.assertIs(bound_item, item)
        self.assertEqual(bound_effect["op"], VENGEFUL_VILLAGERS_OP)
        self.assertEqual(bound_effect["controller"], "p1")

        cost_item = _make_stack_item(
            ref="stk-wr-cost",
            controller="p1",
            op=WATERBENDERS_RESTORATION_COST_OP,
            label=WATERBENDERS_RESTORATION_NAME,
        )
        _, bound_cost = _bind_original_occurrence_result(sink, cost_item, cost_item.context["effects"][0])
        self.assertEqual(bound_cost["op"], WATERBENDERS_RESTORATION_COST_OP)

    def test_vengeful_villagers_tap_sacrifice_artifact_adds_stun_p2_sb_237(self) -> None:
        state = _make_state()
        sink = _Sink(state, self.card_db)
        villagers = _add_card(
            state,
            object_id="1",
            ref="vv-1",
            oracle_id=VENGEFUL_VILLAGERS_ORACLE_ID,
            printed_name=VENGEFUL_VILLAGERS_NAME,
            owner="p1",
            type_line="Creature — Human Citizen",
        )
        clue = _add_card(
            state,
            object_id="2",
            ref="clue-1",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Sol Ring",
            owner="p1",
            type_line="Artifact",
        )
        opp_creature = _add_card(
            state,
            object_id="3",
            ref="opp-1",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Grizzly Bears",
            owner="p2",
            type_line="Creature — Bear",
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            ref="vv-1",
            controller="p1",
            op=VENGEFUL_VILLAGERS_OP,
            label=VENGEFUL_VILLAGERS_NAME,
            kind="trigger",
            source_object_id=villagers.object_id,
        )
        eff = item.context["effects"][0]
        h1 = registry.handler_for_operation(VENGEFUL_VILLAGERS_OP)
        prep1 = h1.prepare(sink, item, eff)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, ("opp-1",))

        comp1 = h1.complete(sink, item, eff, prep1.request, {"target_ref": "opp-1"})
        self.assertEqual(len(comp1.intents), 1)
        self.assertIsInstance(comp1.intents[0], VengefulVillagersTapIntent)
        self.assertEqual(len(comp1.prepend_effects), 1)
        execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(opp_creature.tapped)

        sac_eff = comp1.prepend_effects[0]
        h2 = registry.handler_for_operation(VENGEFUL_VILLAGERS_SAC_OP)
        prep2 = h2.prepare(sink, item, sac_eff)
        self.assertIsNotNone(prep2.request)
        self.assertIn(VILLAGERS_OPTION_DECLINE, prep2.request.choice.legal_values)
        self.assertIn("clue-1", prep2.request.choice.legal_values)
        self.assertIn("vv-1", prep2.request.choice.legal_values)

        comp2 = h2.complete(sink, item, sac_eff, prep2.request, {"sacrifice_ref": "clue-1"})
        self.assertIsInstance(comp2.intents[0], VengefulVillagersSacStunIntent)
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(clue.zone, "graveyard")
        self.assertEqual(opp_creature.counters.get(STUN_COUNTER_NAME), 1)

    def test_vengeful_villagers_decline_sac_no_stun_p2_sb_237(self) -> None:
        state = _make_state()
        sink = _Sink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="vv-1",
            oracle_id=VENGEFUL_VILLAGERS_ORACLE_ID,
            printed_name=VENGEFUL_VILLAGERS_NAME,
            owner="p1",
            type_line="Creature — Human Citizen",
        )
        opp_creature = _add_card(
            state,
            object_id="2",
            ref="opp-1",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Grizzly Bears",
            owner="p2",
            type_line="Creature — Bear",
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            ref="vv-1",
            controller="p1",
            op=VENGEFUL_VILLAGERS_OP,
            label=VENGEFUL_VILLAGERS_NAME,
            kind="trigger",
        )
        h1 = registry.handler_for_operation(VENGEFUL_VILLAGERS_OP)
        prep1 = h1.prepare(sink, item, item.context["effects"][0])
        comp1 = h1.complete(sink, item, item.context["effects"][0], prep1.request, "opp-1")
        execute_creation_intent(sink, comp1.intents[0])
        self.assertTrue(opp_creature.tapped)

        h2 = registry.handler_for_operation(VENGEFUL_VILLAGERS_SAC_OP)
        prep2 = h2.prepare(sink, item, comp1.prepend_effects[0])
        comp2 = h2.complete(
            sink,
            item,
            comp1.prepend_effects[0],
            prep2.request,
            VILLAGERS_OPTION_DECLINE,
        )
        execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(opp_creature.counters.get(STUN_COUNTER_NAME, 0), 0)

    def test_waterbend_payment_allows_summoning_sick_creatures_and_artifacts_p2_sb_237(self) -> None:
        state = _make_state()
        sink = _Sink(state, self.card_db)
        sick_creature = _add_card(
            state,
            object_id="1",
            ref="c-sick",
            oracle_id="00000000-0000-0000-0000-000000000010",
            printed_name="Grizzly Bears",
            owner="p1",
            type_line="Creature — Bear",
            entered_this_turn=True,
        )
        artifact = _add_card(
            state,
            object_id="2",
            ref="a-1",
            oracle_id="00000000-0000-0000-0000-000000000011",
            printed_name="Sol Ring",
            owner="p1",
            type_line="Artifact",
        )
        _add_card(
            state,
            object_id="3",
            ref="a-tapped",
            oracle_id="00000000-0000-0000-0000-000000000012",
            printed_name="Sol Ring",
            owner="p1",
            type_line="Artifact",
            tapped=True,
        )
        candidates = legal_waterbend_tap_candidates(sink, "p1")
        self.assertEqual(candidates, ("a-1", "c-sick"))

        plan = compute_waterbend_payment(sink, "p1", x_value=3, tapped_refs=("c-sick", "a-1"))
        self.assertEqual(plan["tap_reduction"], 2)
        self.assertEqual(plan["remaining_generic_mana"], 1)

        with self.assertRaises(ValueError):
            compute_waterbend_payment(sink, "p1", x_value=1, tapped_refs=("c-sick", "a-1"))

        apply_waterbend_tap_cost(sink, "p1", x_value=2, tapped_refs=("c-sick", "a-1"))
        self.assertTrue(sick_creature.tapped)
        self.assertTrue(artifact.tapped)

    def test_waterbenders_restoration_exile_and_return_under_owner_p2_sb_237(self) -> None:
        state = _make_state()
        sink = _Sink(state, self.card_db)
        own = _add_card(
            state,
            object_id="1",
            ref="own-1",
            oracle_id="00000000-0000-0000-0000-000000000020",
            printed_name="Grizzly Bears",
            owner="p1",
            controller="p1",
            type_line="Creature — Bear",
        )
        # Creature owned by p2 but currently controlled by p1:
        # must return under p2's (owner's) control at the beginning of the next end step!
        stolen = _add_card(
            state,
            object_id="2",
            ref="stolen-1",
            oracle_id="00000000-0000-0000-0000-000000000021",
            printed_name="Grizzly Bears",
            owner="p2",
            controller="p1",
            type_line="Creature — Bear",
        )
        # Token creature should not return from exile.
        token = _add_card(
            state,
            object_id="3",
            ref="tok-1",
            oracle_id="00000000-0000-0000-0000-000000000022",
            printed_name="Soldier",
            owner="p1",
            controller="p1",
            type_line="Token Creature — Soldier",
            is_token=True,
        )
        registry = default_semantic_choice_registry()
        item = _make_stack_item(
            ref="wr-1",
            controller="p1",
            op=WATERBENDERS_RESTORATION_OP,
            label=WATERBENDERS_RESTORATION_NAME,
            extra={"x_value": 3},
        )
        h = registry.handler_for_operation(WATERBENDERS_RESTORATION_OP)
        prep = h.prepare(sink, item, item.context["effects"][0])
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 3)
        self.assertEqual(prep.request.choice.maximum, 3)

        with self.assertRaises(SemanticChoiceError):
            h.complete(
                sink,
                item,
                item.context["effects"][0],
                prep.request,
                {"target_refs": ["own-1", "own-1", "stolen-1"]},
            )

        comp = h.complete(
            sink,
            item,
            item.context["effects"][0],
            prep.request,
            {"target_refs": ["own-1", "stolen-1", "tok-1"]},
        )
        self.assertIsInstance(comp.intents[0], WaterbendersRestorationExileIntent)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(own.zone, "exile")
        self.assertEqual(stolen.zone, "exile")
        self.assertEqual(token.zone, "exile")
        riders = state.players["p1"].stats.get(WATERBENDERS_RESTORATION_STATS_KEY, [])
        self.assertEqual(len(riders), 1)
        self.assertFalse(riders[0]["consumed"])

        results = execute_p2_b5_57_end_step_returns(sink)
        self.assertEqual(len(results), 1)
        self.assertEqual(own.zone, "battlefield")
        self.assertEqual(own.controller, "p1")
        self.assertEqual(stolen.zone, "battlefield")
        self.assertEqual(stolen.controller, "p2")
        self.assertEqual(token.zone, "exile")
        self.assertTrue(riders[0]["consumed"])

        # Subsequent end step does not re-trigger consumed rider.
        self.assertEqual(execute_p2_b5_57_end_step_returns(sink), [])


if __name__ == "__main__":
    unittest.main()
