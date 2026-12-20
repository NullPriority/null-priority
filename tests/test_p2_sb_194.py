"""Unit tests for P2 Stage B batch ``p2-sb-194`` (``p2-b5-14``).

Cards covered:
1. Heroic Teamwork (``8025313d-048d-4a43-bc01-22398939a7e7``)
2. Beast Mode (``a465f8a9-d5aa-4dfa-b674-7aa1798cb0bd``)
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
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_static_control_13_runtime import (
    BEAST_MODE_KEYWORD_OP,
    BEAST_MODE_NAME,
    BEAST_MODE_OP,
    BEAST_MODE_ORACLE_ID,
    BEAST_MODE_STATS_KEY,
    BEAST_MODE_THRESHOLD,
    HEROIC_TEAMWORK_KEYWORD_OP,
    HEROIC_TEAMWORK_NAME,
    HEROIC_TEAMWORK_OP,
    HEROIC_TEAMWORK_ORACLE_ID,
    HEROIC_TEAMWORK_STATS_KEY,
    HEROIC_TEAMWORK_THRESHOLD,
    P2_B5_14_INTENT_TYPES,
    P2_B5_14_OPS,
    BeastModeIntent,
    HeroicTeamworkIntent,
    bind_p2_b5_14_effect,
    build_teamwork_declaration,
    validate_teamwork_payment,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_14.json"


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
        game_id="test-p2-sb-194",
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
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        tapped=tapped,
        marked_damage=0,
        annotations={},
    )
    state.cards[object_id] = card
    state.players[card.controller if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


class TestP2Sb194(unittest.TestCase):
    db: CardDatabase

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
    ) -> CardInstance:
        rec = self.db.lookup(name)
        assert rec is not None, f"Missing card in DB: {name}"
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
        )

    def test_wire_spec_and_registrations_p2_sb_194(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers), {HEROIC_TEAMWORK_NAME, BEAST_MODE_NAME})
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        for op in P2_B5_14_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_14_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_heroic_teamwork_two_targets_with_teamwork_draws_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, HEROIC_TEAMWORK_NAME, object_id="s1", ref="spell_1", zone="hand", owner="p1"
        )
        c1 = self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="battlefield", owner="p1"
        )
        c2 = self._add_db_card(
            state, "Hill Giant", object_id="c2", ref="giant_1", zone="battlefield", owner="p1"
        )
        draw_card = self._add_db_card(
            state, "Plains", object_id="l1", ref="plains_1", zone="library", owner="p1"
        )

        # Teamwork 3 satisfied by Hill Giant (power 3)
        decl = build_teamwork_declaration(sink, "p1", HEROIC_TEAMWORK_THRESHOLD, ["giant_1"])
        self.assertIsInstance(decl, TeamworkDeclaration)
        paid = validate_teamwork_payment(sink, "p1", spell, decl)
        self.assertEqual([c.ref for c in paid], ["giant_1"])

        item = StackItem(
            ref="stack_1",
            stack_id="1",
            label=HEROIC_TEAMWORK_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={
                "effects": [],
                "teamwork_declaration": decl,
                "teamwork_already_paid": False,
            },
        )
        _, bound = (
            item,
            bind_p2_b5_14_effect(
                sink,
                item,
                {"op": HEROIC_TEAMWORK_OP, "p2_b5_14_version": 1, "player": "$controller"},
            ),
        )
        assert bound is not None
        self.assertTrue(bound["used_teamwork"])

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HEROIC_TEAMWORK_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_refs": ["bear_1", "giant_1"]}, sink)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["pumped_refs"], ["bear_1", "giant_1"])
        self.assertTrue(c2.tapped)
        self.assertFalse(c1.tapped)
        self.assertEqual(details["drawn_ref"], draw_card.ref)
        self.assertIn(draw_card.object_id, state.players["p1"].zones["hand"])
        self.assertEqual(len(state.players["p1"].stats[HEROIC_TEAMWORK_STATS_KEY]), 2)

    def test_heroic_teamwork_without_teamwork_no_draw_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="battlefield", owner="p1"
        )
        self._add_db_card(
            state, "Plains", object_id="l1", ref="plains_1", zone="library", owner="p1"
        )
        intent = HeroicTeamworkIntent(
            source_ref="spell_1",
            controller="p1",
            target_refs=("bear_1",),
            used_teamwork=False,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertIsNone(details["drawn_ref"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)
        self.assertEqual(len(state.players["p1"].zones["library"]), 1)

    def test_heroic_teamwork_insufficient_power_raises_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, HEROIC_TEAMWORK_NAME, object_id="s1", ref="spell_1", zone="hand", owner="p1"
        )
        self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="battlefield", owner="p1"
        )
        decl = build_teamwork_declaration(sink, "p1", HEROIC_TEAMWORK_THRESHOLD, ["bear_1"])
        with self.assertRaises(ValueError):
            validate_teamwork_payment(sink, "p1", spell, decl)

    def test_heroic_teamwork_fizzle_no_draw_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="graveyard", owner="p1"
        )
        self._add_db_card(
            state, "Plains", object_id="l1", ref="plains_1", zone="library", owner="p1"
        )
        intent = HeroicTeamworkIntent(
            source_ref="spell_1",
            controller="p1",
            target_refs=("bear_1",),
            used_teamwork=True,
            turn_sequence=1,
        )
        _, details = execute_creation_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertIsNone(details["drawn_ref"])
        self.assertEqual(len(state.players["p1"].zones["hand"]), 0)

    def test_beast_mode_with_and_without_teamwork_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        spell = self._add_db_card(
            state, BEAST_MODE_NAME, object_id="s2", ref="spell_2", zone="hand", owner="p1"
        )
        bear = self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="battlefield", owner="p1"
        )
        decl = build_teamwork_declaration(sink, "p1", BEAST_MODE_THRESHOLD, ["bear_1"])
        paid = validate_teamwork_payment(sink, "p1", spell, decl)
        self.assertEqual([c.ref for c in paid], ["bear_1"])

        item = StackItem(
            ref="stack_2",
            stack_id="2",
            label=BEAST_MODE_NAME,
            kind="spell",
            controller="p1",
            source_object_id=spell.object_id,
            context={"effects": [], "teamwork_declaration": decl},
        )
        bound = bind_p2_b5_14_effect(
            sink,
            item,
            {"op": BEAST_MODE_OP, "p2_b5_14_version": 1, "player": "$controller"},
        )
        assert bound is not None
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BEAST_MODE_OP)
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_ref": "bear_1"}, sink)
        _, details = execute_creation_intent(sink, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertTrue(bear.tapped)
        self.assertTrue(details["counter_added"])
        self.assertEqual(bear.counters.get("+1/+1"), 1)
        self.assertEqual(details["granted_keywords"], ["trample"])
        self.assertEqual(details["power_delta"], 2)
        self.assertEqual(details["toughness_delta"], 2)
        self.assertEqual(len(state.players["p1"].stats[BEAST_MODE_STATS_KEY]), 1)

        # Without teamwork: no additional +1/+1 counter
        no_tw = BeastModeIntent(
            source_ref="spell_3",
            controller="p1",
            target_ref="bear_1",
            used_teamwork=False,
            turn_sequence=1,
        )
        _, details2 = execute_creation_intent(sink, no_tw)
        self.assertFalse(details2["counter_added"])
        self.assertEqual(bear.counters.get("+1/+1"), 1)

    def test_keyword_handlers_auto_continue_and_invalid_targets_p2_sb_194(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        self._add_db_card(
            state, "Grizzly Bears", object_id="c1", ref="bear_1", zone="battlefield", owner="p1"
        )
        registry = default_semantic_choice_registry()
        for kw_op in (HEROIC_TEAMWORK_KEYWORD_OP, BEAST_MODE_KEYWORD_OP):
            kw = registry.handler_for_operation(kw_op)
            prep = kw.prepare({}, sink)
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)

        ht = registry.handler_for_operation(HEROIC_TEAMWORK_OP)
        with self.assertRaises(SemanticChoiceError):
            ht.complete(
                {"op": HEROIC_TEAMWORK_OP, "p2_b5_14_version": 1, "_actor": "p1", "_source_ref": "s1"},
                {"target_refs": ["bear_1", "bear_1"]},
                sink,
            )

        bm = registry.handler_for_operation(BEAST_MODE_OP)
        with self.assertRaises(SemanticChoiceError):
            bm.complete(
                {"op": BEAST_MODE_OP, "p2_b5_14_version": 1, "_actor": "p1", "_source_ref": "s2"},
                {"target_ref": "missing_ref"},
                sink,
            )
