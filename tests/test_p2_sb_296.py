"""Unit and contract tests for P2 Stage B batch ``p2-sb-296`` (``p2-b6-56``):

1. Maeve, Insidious Singer (``2494daad-c81d-4a80-ba5d-e7011af8de46``)
2. Split Decision (``5f725d51-e133-488c-9ca9-1c7b0523b5bd``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.p2_combat_triggers_10_choices import (
    MaeveInsidiousSingerChoiceHandler,
    SplitDecisionChoiceHandler,
    SplitDecisionVoteChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_combat_triggers_16_runtime import (
    MAEVE_CAPABILITY,
    MAEVE_GOAD_STATS_KEY,
    MAEVE_HANDLER_ID,
    MAEVE_NAME,
    MAEVE_OP,
    MAEVE_ORACLE_ID,
    MAEVE_WATCHER_STATS_KEY,
    SPLIT_DECISION_CAPABILITY,
    SPLIT_DECISION_HANDLER_ID,
    SPLIT_DECISION_NAME,
    SPLIT_DECISION_OP,
    SPLIT_DECISION_ORACLE_ID,
    SPLIT_DECISION_STATS_KEY,
    SPLIT_DECISION_VOTE_HANDLER_ID,
    SPLIT_DECISION_VOTE_OP,
    MaeveInsidiousSingerGoadIntent,
    SplitDecisionResolveIntent,
    bind_p2_b6_56_effect,
    resolve_maeve_attack_draw_triggers,
)
from tests.common import resolve_pinned_card_db

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b6_56.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db
        self._next_event_id = 1

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> Event:
        ev = Event(
            event_id=self._next_event_id,
            revision=self._next_event_id,
            turn_sequence=self.state.turn_sequence,
            active_player=actor,
            phase="main1",
            step="main",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self._next_event_id += 1
        self.state.events.append(ev)
        return ev

    def draw_cards(self, seat: str, count: int) -> list[str]:
        player = self.state.players[seat]
        drawn: list[str] = []
        for _ in range(count):
            lib = player.zones.setdefault("library", [])
            hand = player.zones.setdefault("hand", [])
            if not lib:
                break
            oid = lib.pop(0)
            hand.append(oid)
            if oid in self.state.cards:
                self.state.cards[oid].zone = "hand"
            drawn.append(oid)
        return drawn


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3"), turn_sequence: int = 1) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for p in players.values():
        p.zones.setdefault("battlefield", [])
        p.zones.setdefault("hand", [])
        p.zones.setdefault("library", [])
        p.zones.setdefault("graveyard", [])
        p.zones.setdefault("stack", [])
    state = GameState(
        game_id="test-p2-sb-296",
        config=GameConfig(seed=42),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence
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
    annotations: dict[str, Any] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    state.cards[object_id] = card
    state.players[card.controller if zone == "battlefield" else owner].zones.setdefault(zone, []).append(object_id)
    return card


class TestP2Sb296(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_spec_and_registry_registration_p2_sb_296(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(MAEVE_NAME, by_name)
        self.assertIn(SPLIT_DECISION_NAME, by_name)

        maeve_rec = self.card_db.by_oracle_id(MAEVE_ORACLE_ID)
        split_rec = self.card_db.by_oracle_id(SPLIT_DECISION_ORACLE_ID)
        self.assertIsNotNone(maeve_rec)
        self.assertIsNotNone(split_rec)

        maeve_exact = by_name[MAEVE_NAME]["nodes"][0]["match"]["exact_material"]
        split_exact = by_name[SPLIT_DECISION_NAME]["nodes"][0]["match"]["exact_material"]
        self.assertIn(maeve_exact, maeve_rec.oracle_text)
        self.assertIn(split_exact, split_rec.oracle_text)

        reg = default_semantic_choice_registry()
        self.assertIn(MAEVE_OP, reg.operations)
        self.assertIn(SPLIT_DECISION_OP, reg.operations)
        self.assertIn(SPLIT_DECISION_VOTE_OP, reg.operations)
        self.assertEqual(reg.handler_for_operation(MAEVE_OP).handler_id, MAEVE_HANDLER_ID)
        self.assertEqual(reg.handler_for_operation(SPLIT_DECISION_OP).handler_id, SPLIT_DECISION_HANDLER_ID)
        self.assertEqual(reg.handler_for_operation(SPLIT_DECISION_VOTE_OP).handler_id, SPLIT_DECISION_VOTE_HANDLER_ID)
        self.assertEqual(reg.handler_for_operation(MAEVE_OP).capability, MAEVE_CAPABILITY)
        self.assertEqual(reg.handler_for_operation(SPLIT_DECISION_OP).capability, SPLIT_DECISION_CAPABILITY)

    def test_maeve_goad_and_delayed_attack_draw_p2_sb_296(self) -> None:
        state = _make_state(("p1", "p2", "p3"), turn_sequence=2)
        sink = _FakeSink(state, self.card_db)

        maeve = _add_card(
            state,
            object_id="obj-maeve",
            ref="card:maeve",
            oracle_id=MAEVE_ORACLE_ID,
            printed_name=MAEVE_NAME,
            zone="battlefield",
            owner="p1",
        )
        # Put a creature under p2's control.
        creature = _add_card(
            state,
            object_id="obj-bear",
            ref="card:bear",
            oracle_id=MAEVE_ORACLE_ID,
            printed_name=MAEVE_NAME,
            zone="battlefield",
            owner="p2",
        )
        # Give p1 two cards in library to draw.
        _add_card(
            state,
            object_id="obj-lib-1",
            ref="card:lib1",
            oracle_id=SPLIT_DECISION_ORACLE_ID,
            printed_name=SPLIT_DECISION_NAME,
            zone="library",
            owner="p1",
        )
        _add_card(
            state,
            object_id="obj-lib-2",
            ref="card:lib2",
            oracle_id=SPLIT_DECISION_ORACLE_ID,
            printed_name=SPLIT_DECISION_NAME,
            zone="library",
            owner="p1",
        )

        item = StackItem(
            ref="stack:maeve-1",
            stack_id="stack:maeve-1",
            label="Maeve ability",
            kind="activated_ability",
            controller="p1",
            source_object_id=maeve.object_id,
            context={"effects": [{"op": MAEVE_OP}]},
        )
        bound = bind_p2_b6_56_effect(sink, item, {"op": MAEVE_OP})
        self.assertIsNotNone(bound)

        handler = MaeveInsidiousSingerChoiceHandler()
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIn(creature.ref, prep.request.choice.legal_refs)

        comp = handler.complete(sink, item, prep.continuation_effect, {"target_ref": creature.ref})
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, MaeveInsidiousSingerGoadIntent)

        actor, res = execute_creation_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(res["goaded"])
        self.assertTrue(res["watcher_registered"])
        self.assertEqual(len(state.players["p1"].stats[MAEVE_GOAD_STATS_KEY]), 1)
        self.assertEqual(len(state.players["p1"].stats[MAEVE_WATCHER_STATS_KEY]), 1)

        # Attacking p1 (controller) does NOT draw a card.
        no_draw = resolve_maeve_attack_draw_triggers(sink, creature.ref, "p1")
        self.assertEqual(no_draw, [])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

        # Attacking opponent p3 draws a card for p1.
        drew = resolve_maeve_attack_draw_triggers(sink, creature.ref, "p3")
        self.assertEqual(len(drew), 1)
        self.assertEqual(len(state.players["p1"].zones["hand"]), 1)

        # Next turn, delayed trigger does NOT fire (expired at end of turn).
        state.turn_sequence = 3
        expired = resolve_maeve_attack_draw_triggers(sink, creature.ref, "p3")
        self.assertEqual(expired, [])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 1)

    def test_maeve_auto_continues_with_no_creatures_p2_sb_296(self) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=1)
        sink = _FakeSink(state, self.card_db)
        item = StackItem(
            ref="stack:maeve-empty",
            stack_id="stack:maeve-empty",
            label="Maeve ability",
            kind="activated_ability",
            controller="p1",
            source_object_id="obj-maeve",
            context={"effects": [{"op": MAEVE_OP}]},
        )
        prep = MaeveInsidiousSingerChoiceHandler().prepare(sink, item, {"op": MAEVE_OP, "controller": "p1"})
        self.assertIsNotNone(prep.auto_continue)
        self.assertIsNone(prep.request)

    def test_split_decision_denial_counters_spell_p2_sb_296(self) -> None:
        state = _make_state(("p1", "p2", "p3"), turn_sequence=1)
        sink = _FakeSink(state, self.card_db)

        target_card = _add_card(
            state,
            object_id="obj-target-spell",
            ref="card:target-spell",
            oracle_id=SPLIT_DECISION_ORACLE_ID,
            printed_name=SPLIT_DECISION_NAME,
            zone="stack",
            owner="p2",
        )
        target_item = StackItem(
            ref="stack:target-1",
            stack_id="stack:target-1",
            label="Target Instant",
            kind="spell",
            controller="p2",
            source_object_id=target_card.object_id,
            card_object_id=target_card.object_id,
            context={"type_line": "Instant"},
        )
        state.stack.append(target_item)

        sd_item = StackItem(
            ref="stack:sd-1",
            stack_id="stack:sd-1",
            label=SPLIT_DECISION_NAME,
            kind="spell",
            controller="p1",
            source_object_id="obj-sd",
            context={"effects": [{"op": SPLIT_DECISION_OP}]},
        )
        state.stack.append(sd_item)

        bound = bind_p2_b6_56_effect(sink, sd_item, {"op": SPLIT_DECISION_OP})
        self.assertEqual(bound["order"], ["p1", "p2", "p3"])

        # Step 1: choose target spell.
        target_handler = SplitDecisionChoiceHandler()
        prep = target_handler.prepare(sink, sd_item, bound)
        self.assertIsNotNone(prep.request)
        comp = target_handler.complete(sink, sd_item, prep.continuation_effect, {"target_ref": target_item.ref})
        self.assertEqual(len(comp.prepend_effects), 1)

        # Step 2: APNAP vote starting with p1 -> denial (2) vs duplication (1).
        vote_handler = SplitDecisionVoteChoiceHandler()
        eff = comp.prepend_effects[0]

        prep_p1 = vote_handler.prepare(sink, sd_item, eff)
        self.assertEqual(prep_p1.public_context["voter"] if hasattr(prep_p1, "public_context") else prep_p1.request.public_context["voter"], "p1")
        comp_p1 = vote_handler.complete(sink, sd_item, prep_p1.continuation_effect, {"vote": "duplication"})

        prep_p2 = vote_handler.prepare(sink, sd_item, comp_p1.prepend_effects[0])
        self.assertEqual(prep_p2.request.public_context["voter"], "p2")
        comp_p2 = vote_handler.complete(sink, sd_item, prep_p2.continuation_effect, {"vote": "denial"})

        prep_p3 = vote_handler.prepare(sink, sd_item, comp_p2.prepend_effects[0])
        self.assertEqual(prep_p3.request.public_context["voter"], "p3")
        comp_p3 = vote_handler.complete(sink, sd_item, prep_p3.continuation_effect, {"vote": "denial"})

        self.assertEqual(len(comp_p3.intents), 1)
        intent = comp_p3.intents[0]
        self.assertIsInstance(intent, SplitDecisionResolveIntent)

        _, res = execute_creation_intent(sink, intent)
        self.assertEqual(res["outcome"], "counter")
        self.assertEqual(res["denial_votes"], 2)
        self.assertEqual(res["duplication_votes"], 1)
        self.assertNotIn(target_item, state.stack)
        self.assertIn(target_card.object_id, state.players["p2"].zones["graveyard"])
        self.assertEqual(target_card.zone, "graveyard")
        self.assertEqual(len(state.players["p1"].stats[SPLIT_DECISION_STATS_KEY]), 1)

    def test_split_decision_tie_copies_spell_p2_sb_296(self) -> None:
        state = _make_state(("p1", "p2"), turn_sequence=1)
        sink = _FakeSink(state, self.card_db)

        target_card = _add_card(
            state,
            object_id="obj-target-2",
            ref="card:target-2",
            oracle_id=SPLIT_DECISION_ORACLE_ID,
            printed_name=SPLIT_DECISION_NAME,
            zone="stack",
            owner="p2",
        )
        target_item = StackItem(
            ref="stack:target-2",
            stack_id="stack:target-2",
            label="Target Sorcery",
            kind="spell",
            controller="p2",
            source_object_id=target_card.object_id,
            card_object_id=target_card.object_id,
            context={"type_line": "Sorcery", "targets": ["p2"]},
        )
        state.stack.append(target_item)

        intent = SplitDecisionResolveIntent(
            controller="p1",
            source_ref="stack:sd-tie",
            target_ref=target_item.ref,
            order=("p1", "p2"),
            votes=(("p1", "duplication"), ("p2", "denial")),
            new_targets=("p1",),
        )
        _, res = execute_creation_intent(sink, intent)
        self.assertEqual(res["outcome"], "copy")
        self.assertEqual(res["denial_votes"], 1)
        self.assertEqual(res["duplication_votes"], 1)
        self.assertIsNotNone(res["copy_ref"])
        self.assertIn(target_item, state.stack)
        copy_item = state.stack[-1]
        self.assertEqual(copy_item.ref, res["copy_ref"])
        self.assertTrue(copy_item.context.get("is_copy"))
        self.assertEqual(copy_item.controller, "p1")
        self.assertEqual(copy_item.context.get("targets"), ["p1"])


if __name__ == "__main__":
    unittest.main()
