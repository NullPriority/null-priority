"""Unit tests for Incremental Growth and Roiling Waters mechanics."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_choices.scaled_counters_and_multi_bounce import (
    SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS,
    IncrementalGrowthChoiceHandler,
    RoilingWatersChoiceHandler,
    RoilingWatersDrawTargetChoiceHandler,
)
from quorune.semantic_runtime.scaled_counters_and_multi_bounce import (
    INCREMENTAL_GROWTH_CAPABILITY,
    INCREMENTAL_GROWTH_EVENT,
    INCREMENTAL_GROWTH_OP,
    INCREMENTAL_GROWTH_ORACLE_ID,
    INCREMENTAL_GROWTH_STATS_KEY,
    ROILING_WATERS_CAPABILITY,
    ROILING_WATERS_DRAW_OP,
    ROILING_WATERS_EVENT,
    ROILING_WATERS_OP,
    ROILING_WATERS_ORACLE_ID,
    ROILING_WATERS_STATS_KEY,
    IncrementalGrowthIntent,
    RoilingWatersIntent,
    execute_scaled_counters_and_multi_bounce_intent,
)
from tests.common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = (
    REPO_ROOT
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "scaled_counters_and_multi_bounce.json"
)
CAP_FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "scaled_counters_and_multi_bounce.json"
BEAR_ORACLE_ID = "00000000-0000-0000-0000-000000000001"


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
    seats: tuple[str, ...] = ("p1", "p2", "p3"),
    active_player: str = "p1",
    seed: int = 42,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-scaled-counters-multi-bounce",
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
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "Creature — Bear",
    oracle_id: str = BEAR_ORACLE_ID,
    annotations: dict | None = None,
    counters: dict | None = None,
    tapped: bool = False,
    marked_damage: int = 0,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = {"type_line": type_line}
    if annotations:
        ann.update(annotations)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=marked_damage,
        tapped=tapped,
        counters=dict(counters or {}),
        annotations=ann,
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
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=stack_id,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=source_object_id,
        context={"effects": [{"op": op, "player": "$controller"}]},
    )


def _cloned_capability_registry() -> CapabilityRegistry:
    doc = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    doc = dict(doc)
    caps = list(doc.get("capabilities", ()))
    existing = {str(cap["id"]) for cap in caps}
    frag = json.loads(CAP_FRAGMENT_PATH.read_text(encoding="utf-8"))
    for cap in frag["capabilities"]:
        if str(cap["id"]) not in existing:
            caps.append(cap)
            existing.add(str(cap["id"]))
    doc["capabilities"] = caps
    return CapabilityRegistry(doc)


class TestScaledCountersAndMultiBounce(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())
        cls.choice_registry = SemanticChoiceRegistry()
        for handler in SCALED_COUNTERS_AND_MULTI_BOUNCE_CHOICE_HANDLERS:
            cls.choice_registry.register(handler)

    def test_wire_spec_and_compile_exact(self) -> None:
        if not CAP_FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {CAP_FRAGMENT_PATH}")
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = load_p2_wire_spec_handlers()
        covered_faces = set().union(*(h.face_names for h in handlers))
        self.assertIn("Incremental Growth", covered_faces)
        self.assertIn("Roiling Waters", covered_faces)

        cap_reg = _cloned_capability_registry()
        for oid, expected_op, expected_cap in (
            (INCREMENTAL_GROWTH_ORACLE_ID, INCREMENTAL_GROWTH_OP, INCREMENTAL_GROWTH_CAPABILITY),
            (ROILING_WATERS_ORACLE_ID, ROILING_WATERS_OP, ROILING_WATERS_CAPABILITY),
        ):
            rec = self.card_db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            ir = compile_oracle_card(rec, capability_registry=cap_reg)
            self.assertEqual(len(ir.faces), 1)
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), 1)
            self.assertTrue(nodes[0].lowerable, f"{rec.name} node not lowerable: {nodes[0]}")
            if not nodes[0].exact:
                self.assertEqual(len(ir.faces[0].residuals), 1)
                self.assertEqual(
                    ir.faces[0].residuals[0].blockers,
                    ("capability:evidence_index:unverified",),
                )
            else:
                self.assertEqual(nodes[0].residual_ids, ())
            self.assertEqual(nodes[0].effects[0]["op"], expected_op)
            self.assertIn(expected_cap, nodes[0].capability_closure)

    def test_incremental_growth_applies_scaled_counters(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(state, object_id="1", ref="obj:1", printed_name="Bear A", zone="battlefield", owner="p1")
        c2 = _add_card(state, object_id="2", ref="obj:2", printed_name="Bear B", zone="battlefield", owner="p2")
        c3 = _add_card(state, object_id="3", ref="obj:3", printed_name="Bear C", zone="battlefield", owner="p3")
        item = _make_stack_item(
            stack_id="10",
            ref="stk:10",
            label="Incremental Growth",
            controller="p1",
            source_object_id="10",
            op=INCREMENTAL_GROWTH_OP,
        )
        handler = self.choice_registry.handler_for_operation(INCREMENTAL_GROWTH_OP)
        self.assertIsInstance(handler, IncrementalGrowthChoiceHandler)
        prep = handler.prepare(sink, item, {"op": INCREMENTAL_GROWTH_OP})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 3)
        self.assertEqual(prep.request.choice.maximum, 3)

        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            ["obj:3", "obj:1", "obj:2"],
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], IncrementalGrowthIntent)
        self.assertTrue(execute_scaled_counters_and_multi_bounce_intent(sink, comp.intents[0]))

        self.assertEqual(c3.counters.get("+1/+1"), 1)
        self.assertEqual(c1.counters.get("+1/+1"), 2)
        self.assertEqual(c2.counters.get("+1/+1"), 3)
        self.assertEqual(state.players["p1"].stats[INCREMENTAL_GROWTH_STATS_KEY][-1]["fizzled"], False)
        self.assertTrue(any(e.code == INCREMENTAL_GROWTH_EVENT for e in state.events))

    def test_incremental_growth_requires_three_distinct_targets(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        _add_card(state, object_id="1", ref="obj:1", printed_name="Bear A", zone="battlefield", owner="p1")
        _add_card(state, object_id="2", ref="obj:2", printed_name="Bear B", zone="battlefield", owner="p2")
        item = _make_stack_item(
            stack_id="11",
            ref="stk:11",
            label="Incremental Growth",
            controller="p1",
            source_object_id="11",
            op=INCREMENTAL_GROWTH_OP,
        )
        handler = IncrementalGrowthChoiceHandler()
        # Only 2 creatures on battlefield -> auto-continue with no targets.
        prep_insufficient = handler.prepare(sink, item, {"op": INCREMENTAL_GROWTH_OP})
        self.assertIsNone(prep_insufficient.request)
        self.assertIsNotNone(prep_insufficient.auto_continue)

        # Add a 3rd creature and check duplicate/wrong-count rejection.
        _add_card(state, object_id="3", ref="obj:3", printed_name="Bear C", zone="battlefield", owner="p2")
        prep = handler.prepare(sink, item, {"op": INCREMENTAL_GROWTH_OP})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:1", "obj:1", "obj:2"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, ["obj:1", "obj:2"])

    def test_incremental_growth_partial_and_full_fizzle(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        c1 = _add_card(state, object_id="1", ref="obj:1", printed_name="Bear A", zone="battlefield", owner="p1")
        c2 = _add_card(state, object_id="2", ref="obj:2", printed_name="Bear B", zone="battlefield", owner="p2")
        c3 = _add_card(state, object_id="3", ref="obj:3", printed_name="Bear C", zone="battlefield", owner="p3")

        # Partial fizzle: c1 left battlefield before resolution -> c2 still gets 2, c3 still gets 3!
        c1.zone = "graveyard"
        intent = IncrementalGrowthIntent(
            controller="p1",
            source_ref="stk:12",
            target_refs=("obj:1", "obj:2", "obj:3"),
        )
        execute_scaled_counters_and_multi_bounce_intent(sink, intent)
        self.assertEqual(c1.counters.get("+1/+1", 0), 0)
        self.assertEqual(c2.counters.get("+1/+1"), 2)
        self.assertEqual(c3.counters.get("+1/+1"), 3)
        rec = state.players["p1"].stats[INCREMENTAL_GROWTH_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["skipped_refs"], ["obj:1"])

        # Full fizzle: all targets illegal.
        c2.annotations["shroud"] = True
        c3.zone = "exile"
        execute_scaled_counters_and_multi_bounce_intent(
            sink,
            IncrementalGrowthIntent(
                controller="p1",
                source_ref="stk:13",
                target_refs=("obj:1", "obj:2", "obj:3"),
            ),
        )
        self.assertEqual(c2.counters.get("+1/+1"), 2)
        self.assertEqual(c3.counters.get("+1/+1"), 3)
        self.assertTrue(state.players["p1"].stats[INCREMENTAL_GROWTH_STATS_KEY][-1]["fizzled"])

    def test_roiling_waters_bounces_to_owners_and_draws(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        # p1's own creature -> must NOT be legal bounce target.
        _add_card(state, object_id="1", ref="obj:1", printed_name="Own Bear", zone="battlefield", owner="p1", controller="p1")
        # Stolen creature owned by p1, currently controlled by p2 -> MUST return to p1's hand!
        stolen = _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Stolen Bear",
            zone="battlefield",
            owner="p1",
            controller="p2",
            tapped=True,
            marked_damage=2,
            counters={"+1/+1": 3},
        )
        opp = _add_card(state, object_id="3", ref="obj:3", printed_name="Opp Bear", zone="battlefield", owner="p3", controller="p3")
        # Library cards for p2 to draw.
        d1 = _add_card(state, object_id="20", ref="obj:20", printed_name="Draw 1", zone="library", owner="p2")
        d2 = _add_card(state, object_id="21", ref="obj:21", printed_name="Draw 2", zone="library", owner="p2")

        item = _make_stack_item(
            stack_id="30",
            ref="stk:30",
            label="Roiling Waters",
            controller="p1",
            source_object_id="30",
            op=ROILING_WATERS_OP,
        )
        step1 = self.choice_registry.handler_for_operation(ROILING_WATERS_OP)
        step2 = self.choice_registry.handler_for_operation(ROILING_WATERS_DRAW_OP)
        self.assertIsInstance(step1, RoilingWatersChoiceHandler)
        self.assertIsInstance(step2, RoilingWatersDrawTargetChoiceHandler)

        prep1 = step1.prepare(sink, item, {"op": ROILING_WATERS_OP})
        self.assertEqual(set(prep1.request.choice.legal_refs), {"obj:2", "obj:3"})
        self.assertEqual(prep1.request.choice.minimum, 0)
        self.assertEqual(prep1.request.choice.maximum, 2)

        comp1 = step1.complete(sink, item, prep1.continuation_effect, prep1.request, ["obj:2", "obj:3"])
        self.assertEqual(len(comp1.prepend_effects), 1)
        follow_up = comp1.prepend_effects[0]
        self.assertEqual(follow_up["op"], ROILING_WATERS_DRAW_OP)

        prep2 = step2.prepare(sink, item, follow_up)
        comp2 = step2.complete(sink, item, prep2.continuation_effect, prep2.request, "p2")
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], RoilingWatersIntent)
        self.assertTrue(execute_scaled_counters_and_multi_bounce_intent(sink, comp2.intents[0]))

        # Bounced to owners' hands (not controllers') with battlefield state reset.
        self.assertEqual(stolen.zone, "hand")
        self.assertEqual(stolen.controller, "p1")
        self.assertFalse(stolen.tapped)
        self.assertEqual(stolen.marked_damage, 0)
        self.assertEqual(stolen.counters, {})
        self.assertIn("2", state.players["p1"].zones["hand"])
        self.assertEqual(opp.zone, "hand")
        self.assertIn("3", state.players["p3"].zones["hand"])

        # p2 drew 2 cards.
        self.assertEqual(d1.zone, "hand")
        self.assertEqual(d2.zone, "hand")
        self.assertIn("20", state.players["p2"].zones["hand"])
        self.assertIn("21", state.players["p2"].zones["hand"])
        self.assertTrue(any(e.code == ROILING_WATERS_EVENT for e in state.events))

    def test_roiling_waters_zero_bounce_targets_still_draws(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        d1 = _add_card(state, object_id="30", ref="obj:30", printed_name="Card 1", zone="library", owner="p1")
        d2 = _add_card(state, object_id="31", ref="obj:31", printed_name="Card 2", zone="library", owner="p1")
        item = _make_stack_item(
            stack_id="32",
            ref="stk:32",
            label="Roiling Waters",
            controller="p1",
            source_object_id="32",
            op=ROILING_WATERS_OP,
        )
        step1 = RoilingWatersChoiceHandler()
        step2 = RoilingWatersDrawTargetChoiceHandler()
        # With no opponent creatures, prepare falls directly through to player selection.
        prep = step1.prepare(sink, item, {"op": ROILING_WATERS_OP})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, "draw_target_player")
        comp = step2.complete(sink, item, prep.continuation_effect, prep.request, "p1")
        execute_scaled_counters_and_multi_bounce_intent(sink, comp.intents[0])
        self.assertEqual(d1.zone, "hand")
        self.assertEqual(d2.zone, "hand")

    def test_roiling_waters_partial_and_full_fizzle(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.card_db)
        opp = _add_card(state, object_id="40", ref="obj:40", printed_name="Opp Bear", zone="battlefield", owner="p2", controller="p2")
        d1 = _add_card(state, object_id="41", ref="obj:41", printed_name="Card 1", zone="library", owner="p1")
        d2 = _add_card(state, object_id="42", ref="obj:42", printed_name="Card 2", zone="library", owner="p1")

        # Bounce target leaves battlefield before resolution -> draw still resolves.
        opp.zone = "graveyard"
        execute_scaled_counters_and_multi_bounce_intent(
            sink,
            RoilingWatersIntent(
                controller="p1",
                source_ref="stk:40",
                bounce_target_refs=("obj:40",),
                draw_target_player="p1",
            ),
        )
        self.assertEqual(d1.zone, "hand")
        self.assertEqual(d2.zone, "hand")
        rec = state.players["p1"].stats[ROILING_WATERS_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["skipped_bounce_refs"], ["obj:40"])

        # All targets illegal (bounce target dead + draw target out of game) -> fizzle.
        state.players["p3"].in_game = False
        execute_scaled_counters_and_multi_bounce_intent(
            sink,
            RoilingWatersIntent(
                controller="p1",
                source_ref="stk:41",
                bounce_target_refs=("obj:40",),
                draw_target_player="p3",
            ),
        )
        self.assertTrue(state.players["p1"].stats[ROILING_WATERS_STATS_KEY][-1]["fizzled"])


if __name__ == "__main__":
    unittest.main()
