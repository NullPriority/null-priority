"""Unit tests for P2 Stage B batch ``p2-sb-230`` (``p2-b5-50``).

Cards covered:
1. Moku, Meandering Drummer (``d6e1b1ff-e4e5-4814-9a20-2d527014463f``)
2. Reckless Blaze (``75137acb-dc8e-439b-8d84-c5cf682ff6bc``)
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
from quorune.semantic_runtime.p2_combat_triggers_05_runtime import (
    MOKU_CAPABILITY,
    MOKU_EVENT,
    MOKU_NAME,
    MOKU_OP,
    MOKU_OPTION_DECLINE,
    MOKU_OPTION_PAY,
    MOKU_ORACLE_ID,
    P2_B5_50_INTENT_TYPES,
    P2_B5_50_OPS,
    RECKLESS_BLAZE_CAPABILITY,
    RECKLESS_BLAZE_DAMAGE,
    RECKLESS_BLAZE_DEATH_MANA_EVENT,
    RECKLESS_BLAZE_EVENT,
    RECKLESS_BLAZE_NAME,
    RECKLESS_BLAZE_OP,
    RECKLESS_BLAZE_ORACLE_ID,
    RECKLESS_BLAZE_STATS_KEY,
    MokuMeanderingDrummerIntent,
    RecklessBlazeIntent,
    bind_p2_b5_50_effect,
    has_moku_granted_haste,
    is_moku_noncreature_cast_trigger,
    moku_eot_power_toughness_delta,
    trigger_reckless_blaze_death_mana,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_50.json"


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
        game_id="test-p2-sb-230",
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
        phase="main1",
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
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    annotations: dict | None = None,
    marked_damage: int = 0,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=marked_damage,
        annotations=dict(annotations) if annotations is not None else {},
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
        counters={},
    )
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    kind: str,
    controller: str,
    source_object_id: str | None,
    effects: list[dict],
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "trigger" else source_object_id,
        context={"effects": effects},
    )


class TestP2SB230(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registrations_p2_sb_230(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {MOKU_NAME, RECKLESS_BLAZE_NAME})

        # Verify DB oracle ids match constants
        self.assertEqual(self.card_db.lookup(MOKU_NAME).oracle_id, MOKU_ORACLE_ID)
        self.assertEqual(self.card_db.lookup(RECKLESS_BLAZE_NAME).oracle_id, RECKLESS_BLAZE_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in P2_B5_50_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_50_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        item = _make_stack_item(
            stack_id="1",
            ref="stack:1",
            label=MOKU_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="10",
            effects=[{"op": MOKU_OP}],
        )
        bound = bind_p2_b5_50_effect(None, item, {"op": MOKU_OP})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["source_ref"], "10")

    def test_moku_trigger_filter_p2_sb_230(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        sorcery = _add_card(
            state,
            object_id="1",
            ref="obj:1",
            oracle_id=RECKLESS_BLAZE_ORACLE_ID,
            name=RECKLESS_BLAZE_NAME,
            zone="stack",
            owner="p1",
            annotations={"type_line": "Sorcery — Lesson"},
        )
        creature = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            oracle_id=MOKU_ORACLE_ID,
            name=MOKU_NAME,
            zone="stack",
            owner="p1",
            annotations={"type_line": "Legendary Creature — Human Bard Ally"},
        )
        self.assertTrue(is_moku_noncreature_cast_trigger(sink, "p1", "p1", sorcery))
        self.assertFalse(is_moku_noncreature_cast_trigger(sink, "p1", "p1", creature))
        self.assertFalse(is_moku_noncreature_cast_trigger(sink, "p1", "p2", sorcery))

    def test_moku_pay_pumps_and_grants_haste_p2_sb_230(self) -> None:
        state = _make_state(turn_seq=3)
        state.players["p1"].mana_pool["C"] = 1
        sink = _FakeSink(state, self.card_db)

        moku = _add_card(
            state,
            object_id="10",
            ref="obj:10",
            oracle_id=MOKU_ORACLE_ID,
            name=MOKU_NAME,
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Legendary Creature — Human Bard Ally", "power": 2, "toughness": 2},
        )
        ally = _add_card(
            state,
            object_id="11",
            ref="obj:11",
            oracle_id=MOKU_ORACLE_ID,
            name="Ally Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Ally", "power": 1, "toughness": 1},
        )
        opp_creature = _add_card(
            state,
            object_id="12",
            ref="obj:12",
            oracle_id=MOKU_ORACLE_ID,
            name="Opponent Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Goblin", "power": 2, "toughness": 2},
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MOKU_OP)
        item = _make_stack_item(
            stack_id="100",
            ref="stack:100",
            label=MOKU_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="10",
            effects=[{"op": MOKU_OP, "controller": "p1", "source_ref": "obj:10"}],
        )
        prep = handler.prepare(sink, item, item.context["effects"][0])
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (MOKU_OPTION_PAY, MOKU_OPTION_DECLINE))

        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, MOKU_OPTION_PAY)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["paid"])
        self.assertTrue(details["pumped_moku"])
        self.assertEqual(state.players["p1"].mana_pool["C"], 0)
        self.assertEqual(moku_eot_power_toughness_delta(sink, moku), (2, 1))
        self.assertEqual(moku_eot_power_toughness_delta(sink, ally), (0, 0))
        self.assertTrue(has_moku_granted_haste(sink, moku))
        self.assertTrue(has_moku_granted_haste(sink, ally))
        self.assertFalse(has_moku_granted_haste(sink, opp_creature))
        self.assertTrue(any(ev.code == MOKU_EVENT for ev in state.events))

        # End of turn expiry
        state.turn_sequence = 4
        self.assertEqual(moku_eot_power_toughness_delta(sink, moku), (0, 0))
        self.assertFalse(has_moku_granted_haste(sink, ally))

    def test_moku_decline_and_insufficient_mana_p2_sb_230(self) -> None:
        state = _make_state(turn_seq=1)
        sink = _FakeSink(state, self.card_db)
        moku = _add_card(
            state,
            object_id="10",
            ref="obj:10",
            oracle_id=MOKU_ORACLE_ID,
            name=MOKU_NAME,
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Legendary Creature — Human Bard Ally"},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MOKU_OP)
        effect = {"op": MOKU_OP, "controller": "p1", "source_ref": "obj:10"}
        item = _make_stack_item(
            stack_id="101",
            ref="stack:101",
            label=MOKU_NAME,
            kind="trigger",
            controller="p1",
            source_object_id="10",
            effects=[effect],
        )

        # No mana -> auto continue
        prep_no_mana = handler.prepare(sink, item, effect)
        self.assertIsNone(prep_no_mana.request)
        self.assertIsNotNone(prep_no_mana.auto_continue)

        # With mana -> decline spends nothing
        state.players["p1"].mana_pool["R"] = 1
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, MOKU_OPTION_DECLINE)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["paid"])
        self.assertEqual(state.players["p1"].mana_pool["R"], 1)
        self.assertEqual(moku_eot_power_toughness_delta(sink, moku), (0, 0))
        self.assertFalse(has_moku_granted_haste(sink, moku))

        # Invalid response raises
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, "invalid_option")

    def test_moku_left_battlefield_still_grants_haste_p2_sb_230(self) -> None:
        state = _make_state(turn_seq=2)
        state.players["p1"].mana_pool["R"] = 1
        sink = _FakeSink(state, self.card_db)
        moku = _add_card(
            state,
            object_id="10",
            ref="obj:10",
            oracle_id=MOKU_ORACLE_ID,
            name=MOKU_NAME,
            zone="graveyard",
            owner="p1",
            annotations={"type_line": "Legendary Creature — Human Bard Ally"},
        )
        ally = _add_card(
            state,
            object_id="11",
            ref="obj:11",
            oracle_id=MOKU_ORACLE_ID,
            name="Ally Creature",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Ally"},
        )
        intent = MokuMeanderingDrummerIntent(controller="p1", source_ref="obj:10", paid=True)
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["paid"])
        self.assertFalse(details["pumped_moku"])
        self.assertEqual(moku_eot_power_toughness_delta(sink, moku), (0, 0))
        self.assertTrue(has_moku_granted_haste(sink, ally))

    def test_reckless_blaze_damage_and_delayed_death_mana_p2_sb_230(self) -> None:
        state = _make_state(turn_seq=5)
        sink = _FakeSink(state, self.card_db)
        own_c1 = _add_card(
            state,
            object_id="20",
            ref="obj:20",
            oracle_id=MOKU_ORACLE_ID,
            name="Own Creature 1",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        own_c2 = _add_card(
            state,
            object_id="21",
            ref="obj:21",
            oracle_id=MOKU_ORACLE_ID,
            name="Own Creature 2",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Goblin"},
        )
        opp_c1 = _add_card(
            state,
            object_id="22",
            ref="obj:22",
            oracle_id=MOKU_ORACLE_ID,
            name="Opponent Creature 1",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Elf"},
        )
        noncreature = _add_card(
            state,
            object_id="23",
            ref="obj:23",
            oracle_id=RECKLESS_BLAZE_ORACLE_ID,
            name="Some Artifact",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Artifact"},
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(RECKLESS_BLAZE_OP)
        effect = {"op": RECKLESS_BLAZE_OP, "controller": "p1", "source_ref": "obj:99"}
        item = _make_stack_item(
            stack_id="200",
            ref="stack:200",
            label=RECKLESS_BLAZE_NAME,
            kind="spell",
            controller="p1",
            source_object_id="99",
            effects=[effect],
        )
        prep = handler.prepare(sink, item, effect)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        comp = handler.complete(sink, item, effect, None, None)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], RecklessBlazeIntent)

        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["damage"], RECKLESS_BLAZE_DAMAGE)
        self.assertEqual(own_c1.marked_damage, 5)
        self.assertEqual(own_c2.marked_damage, 5)
        self.assertEqual(opp_c1.marked_damage, 5)
        self.assertEqual(noncreature.marked_damage, 0)
        self.assertIn(RECKLESS_BLAZE_STATS_KEY, state.players["p1"].stats)
        self.assertTrue(any(ev.code == RECKLESS_BLAZE_EVENT for ev in state.events))

        # Own creature dies this turn -> +R
        self.assertEqual(trigger_reckless_blaze_death_mana(sink, own_c1), 1)
        self.assertEqual(state.players["p1"].mana_pool["R"], 1)
        self.assertTrue(any(ev.code == RECKLESS_BLAZE_DEATH_MANA_EVENT for ev in state.events))

        # Same creature cannot trigger twice
        self.assertEqual(trigger_reckless_blaze_death_mana(sink, own_c1), 0)
        self.assertEqual(state.players["p1"].mana_pool["R"], 1)

        # Opponent creature dies -> +0
        self.assertEqual(trigger_reckless_blaze_death_mana(sink, opp_c1), 0)
        self.assertEqual(state.players["p1"].mana_pool["R"], 1)

        # Later turn -> rider expired, +0
        state.turn_sequence = 6
        self.assertEqual(trigger_reckless_blaze_death_mana(sink, own_c2), 0)
        self.assertEqual(state.players["p1"].mana_pool["R"], 1)


if __name__ == "__main__":
    unittest.main()
