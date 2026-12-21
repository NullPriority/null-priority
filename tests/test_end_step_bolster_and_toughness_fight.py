"""Unit tests for end-step bolster scaled by tapped creatures (Dragonscale General)
and mutual toughness-based damage (Grim Contest).
"""
from __future__ import annotations

import json
import pathlib
import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry, read_capability_registry_document,
)
from quorune.semantic_choices.end_step_bolster_and_toughness_fight import (
    DragonscaleGeneralChoiceHandler,
    END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS,
    GrimContestChoiceHandler,
    register_end_step_bolster_and_toughness_fight_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.end_step_bolster_and_toughness_fight import (
    BOLSTER_COUNTER_NAME,
    DRAGONSCALE_GENERAL_CAPABILITY,
    DRAGONSCALE_GENERAL_EVENT,
    DRAGONSCALE_GENERAL_NAME,
    DRAGONSCALE_GENERAL_OP,
    DRAGONSCALE_GENERAL_ORACLE_ID,
    DRAGONSCALE_GENERAL_STATS_KEY,
    DRAGONSCALE_GENERAL_TEMPLATE_ID,
    DragonscaleGeneralEndStepBolsterIntent,
    GRIM_CONTEST_CAPABILITY,
    GRIM_CONTEST_EVENT,
    GRIM_CONTEST_NAME,
    GRIM_CONTEST_OP,
    GRIM_CONTEST_ORACLE_ID,
    GRIM_CONTEST_STATS_KEY,
    GRIM_CONTEST_TEMPLATE_ID,
    GrimContestToughnessFightIntent,
    TEMPORARY_PT_MODIFIERS_KEY,
    bind_end_step_bolster_and_toughness_fight_effect,
    execute_end_step_bolster_and_toughness_fight_intent,
)
from tests.common import resolve_pinned_card_db

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
_SHARD_00_PATH = (
    _REPO_ROOT
    / "quorune"
    / "rules"
    / "capability-registry-shards"
    / "shard-00.json"
)
_RULE_INDEX_PATH = _REPO_ROOT / "rules" / "rule-index.json"


@dataclass
class _FakeCard:
    object_id: str
    ref: str
    printed_name: str
    zone: str
    owner: str
    controller: str
    oracle_id: str = ""
    tapped: bool = False
    annotations: dict[str, Any] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    marked_damage: int = 0


@dataclass
class _FakePlayer:
    seat: str
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "library": [],
            "hand": [],
            "graveyard": [],
            "battlefield": [],
            "exile": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _FakeState:
    players: dict[str, _FakePlayer] = field(default_factory=dict)
    cards: dict[str, _FakeCard] = field(default_factory=dict)
    battlefield: list[str] = field(default_factory=list)
    turn_sequence: int = 1
    events: list[dict[str, Any]] = field(default_factory=list)


class _FakeSink:
    def __init__(self, state: _FakeState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))
        self.state.events.append(
            {
                "actor": actor,
                "code": code,
                "summary": summary,
                "details": dict(details),
            }
        )


@dataclass
class _FakeStackItem:
    controller: str
    ref: str
    context: dict[str, Any] = field(default_factory=dict)


def _make_creature(
    state: _FakeState,
    *,
    ref: str,
    name: str,
    controller: str,
    power: int,
    toughness: int,
    tapped: bool = False,
    zone: str = "battlefield",
    annotations: dict[str, Any] | None = None,
    counters: dict[str, int] | None = None,
) -> _FakeCard:
    ann: dict[str, Any] = {
        "type_line": "Creature — Human",
        "power": power,
        "toughness": toughness,
    }
    if annotations:
        ann.update(annotations)
    card = _FakeCard(
        object_id=ref,
        ref=ref,
        printed_name=name,
        zone=zone,
        owner=controller,
        controller=controller,
        tapped=tapped,
        annotations=ann,
        counters=dict(counters or {}),
    )
    state.cards[ref] = card
    player = state.players.setdefault(controller, _FakePlayer(seat=controller))
    if zone == "battlefield":
        player.zones["battlefield"].append(ref)
        state.battlefield.append(ref)
    else:
        player.zones.setdefault(zone, []).append(ref)
    return card


class EndStepBolsterAndToughnessFightTests(unittest.TestCase):
    def test_bolster_fight_wire_spec_and_oracle_compilation(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        handler_faces = {
            name for h in handlers for name in h.face_names
        }
        self.assertIn(DRAGONSCALE_GENERAL_NAME, handler_faces)
        self.assertIn(GRIM_CONTEST_NAME, handler_faces)

        db = CardDatabase(resolve_pinned_card_db())
        reg = load_default_capability_registry()

        dg_rec = db.lookup(DRAGONSCALE_GENERAL_NAME)
        self.assertIsNotNone(dg_rec)
        self.assertEqual(dg_rec.oracle_id, DRAGONSCALE_GENERAL_ORACLE_ID)
        dg_ir = compile_oracle_card(dg_rec, capability_registry=reg)
        self.assertEqual(len(dg_ir.faces[0].nodes), 1)
        dg_node = dg_ir.faces[0].nodes[0]
        self.assertEqual(dg_node.template_id, DRAGONSCALE_GENERAL_TEMPLATE_ID)
        self.assertEqual(dg_node.kind, "triggered_ability")
        self.assertEqual(dg_node.active_zone, "battlefield")
        self.assertEqual(dg_node.event, "step.begin")
        self.assertEqual(dg_node.effects[0]["op"], DRAGONSCALE_GENERAL_OP)
        self.assertIn(
            DRAGONSCALE_GENERAL_CAPABILITY,
            dg_node.capability_dependencies,
        )

        gc_rec = db.lookup(GRIM_CONTEST_NAME)
        self.assertIsNotNone(gc_rec)
        self.assertEqual(gc_rec.oracle_id, GRIM_CONTEST_ORACLE_ID)
        gc_ir = compile_oracle_card(gc_rec, capability_registry=reg)
        self.assertEqual(len(gc_ir.faces[0].nodes), 1)
        gc_node = gc_ir.faces[0].nodes[0]
        self.assertEqual(gc_node.template_id, GRIM_CONTEST_TEMPLATE_ID)
        self.assertEqual(gc_node.kind, "spell_ability")
        self.assertEqual(gc_node.active_zone, "stack")
        self.assertEqual(gc_node.event, "resolve")
        self.assertEqual(gc_node.effects[0]["op"], GRIM_CONTEST_OP)
        self.assertIn(
            GRIM_CONTEST_CAPABILITY,
            gc_node.capability_dependencies,
        )

    def test_capability_fragment_schema_and_rules(self) -> None:
        shard0 = json.loads(_SHARD_00_PATH.read_text(encoding="utf-8"))
        expected_fields = set(shard0["capabilities"][0].keys())
        self.assertEqual(len(expected_fields), 20)

        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}

        registry = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        by_id = {
            entry["id"]: entry for entry in registry["capabilities"]
            if entry["id"] in {DRAGONSCALE_GENERAL_CAPABILITY, GRIM_CONTEST_CAPABILITY}
        }
        self.assertEqual(
            set(by_id.keys()),
            {DRAGONSCALE_GENERAL_CAPABILITY, GRIM_CONTEST_CAPABILITY},
        )
        for cap_id, entry in by_id.items():
            self.assertEqual(set(entry.keys()), expected_fields, cap_id)
            self.assertEqual(entry["blockers"], [])
            for rule_id in entry["official_rules"]:
                self.assertIn(rule_id, valid_rules, f"{cap_id}: {rule_id}")

    def test_bolster_fight_choice_registry_registration(self) -> None:
        registry = SemanticChoiceRegistry(())
        register_end_step_bolster_and_toughness_fight_choices(registry)
        self.assertEqual(len(END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_CHOICE_HANDLERS), 2)
        self.assertIsInstance(
            registry.handler_for_operation(DRAGONSCALE_GENERAL_OP),
            DragonscaleGeneralChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(GRIM_CONTEST_OP),
            GrimContestChoiceHandler,
        )

    def test_dragonscale_counts_tapped_at_resolution_and_allows_untapped_target(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")})
        sink = _FakeSink(state)
        dg = _make_creature(state, ref="dg", name=DRAGONSCALE_GENERAL_NAME, controller="p1", power=2, toughness=3, tapped=True)
        untapped_small = _make_creature(state, ref="small", name="Soldier", controller="p1", power=1, toughness=1, tapped=False)
        tapped_big = _make_creature(state, ref="big", name="Wall", controller="p1", power=0, toughness=5, tapped=True)
        # Opponent tapped creature must not be counted.
        _make_creature(state, ref="opp_tapped", name="Raider", controller="p2", power=2, toughness=2, tapped=True)

        # Before resolution, another controlled creature becomes tapped (now 3 tapped).
        extra = _make_creature(state, ref="extra", name="Scout", controller="p1", power=2, toughness=2, tapped=False)
        extra.tapped = True

        intent = DragonscaleGeneralEndStepBolsterIntent(
            controller="p1",
            source_ref=dg.ref,
            chosen_creature_ref=untapped_small.ref,
        )
        actor, details = execute_end_step_bolster_and_toughness_fight_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(details["bolster_amount"], 3)
        self.assertEqual(details["applied_creature_ref"], untapped_small.ref)
        self.assertEqual(details["counters_placed"], 3)
        self.assertEqual(untapped_small.counters.get(BOLSTER_COUNTER_NAME), 3)
        self.assertEqual(tapped_big.counters.get(BOLSTER_COUNTER_NAME, 0), 0)
        self.assertEqual(len(state.players["p1"].stats[DRAGONSCALE_GENERAL_STATS_KEY]), 1)
        self.assertEqual(sink.logs[-1][1], DRAGONSCALE_GENERAL_EVENT)

    def test_dragonscale_tie_choice_and_illegal_rejection(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1")})
        sink = _FakeSink(state)
        dg = _make_creature(state, ref="dg", name=DRAGONSCALE_GENERAL_NAME, controller="p1", power=2, toughness=3, tapped=True)
        c1 = _make_creature(state, ref="c1", name="Alpha", controller="p1", power=1, toughness=2, tapped=True)
        c2 = _make_creature(state, ref="c2", name="Beta", controller="p1", power=3, toughness=2, tapped=False)

        handler = DragonscaleGeneralChoiceHandler()
        item = _FakeStackItem(controller="p1", ref=dg.ref)
        bound = bind_end_step_bolster_and_toughness_fight_effect(
            sink, item, {"op": DRAGONSCALE_GENERAL_OP}
        )
        assert bound is not None
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)
        self.assertEqual(set(prep.request.choice.legal_refs), {c1.ref, c2.ref})

        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, prep.request, prep.continuation_effect, {"chosen_creature_ref": dg.ref})

        completion = handler.complete(sink, prep.request, prep.continuation_effect, {"chosen_creature_ref": c2.ref})
        self.assertEqual(len(completion.intents), 1)
        execute_end_step_bolster_and_toughness_fight_intent(sink, completion.intents[0])
        self.assertEqual(c2.counters.get(BOLSTER_COUNTER_NAME), 2)
        self.assertEqual(c1.counters.get(BOLSTER_COUNTER_NAME, 0), 0)

    def test_dragonscale_single_least_auto_continues_and_ignores_hexproof(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1")})
        sink = _FakeSink(state)
        dg = _make_creature(state, ref="dg", name=DRAGONSCALE_GENERAL_NAME, controller="p1", power=2, toughness=3, tapped=True)
        hex_tiny = _make_creature(
            state,
            ref="tiny",
            name="Spirit",
            controller="p1",
            power=1,
            toughness=1,
            tapped=False,
            annotations={"keywords": ["hexproof", "shroud", "protection from white"]},
        )

        handler = DragonscaleGeneralChoiceHandler()
        item = _FakeStackItem(controller="p1", ref=dg.ref)
        prep = handler.prepare(sink, item, {"op": DRAGONSCALE_GENERAL_OP, "controller": "p1", "source_ref": dg.ref})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_end_step_bolster_and_toughness_fight_intent(sink, prep.preparation_intents[0])
        self.assertEqual(hex_tiny.counters.get(BOLSTER_COUNTER_NAME), 1)

    def test_dragonscale_zero_tapped_and_no_creatures(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1")})
        sink = _FakeSink(state)
        handler = DragonscaleGeneralChoiceHandler()
        item = _FakeStackItem(controller="p1", ref="dg")

        prep_empty = handler.prepare(sink, item, {"op": DRAGONSCALE_GENERAL_OP, "controller": "p1", "source_ref": "dg"})
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        _, details_empty = execute_end_step_bolster_and_toughness_fight_intent(sink, prep_empty.preparation_intents[0])
        self.assertEqual(details_empty["counters_placed"], 0)

        untapped = _make_creature(state, ref="u1", name="Guard", controller="p1", power=1, toughness=2, tapped=False)
        prep_zero = handler.prepare(sink, item, {"op": DRAGONSCALE_GENERAL_OP, "controller": "p1", "source_ref": "dg"})
        self.assertIsNone(prep_zero.request)
        self.assertIsNotNone(prep_zero.auto_continue)
        _, details_zero = execute_end_step_bolster_and_toughness_fight_intent(sink, prep_zero.preparation_intents[0])
        self.assertEqual(details_zero["bolster_amount"], 0)
        self.assertEqual(details_zero["counters_placed"], 0)
        self.assertEqual(untapped.counters.get(BOLSTER_COUNTER_NAME, 0), 0)

    def test_grim_contest_mutual_toughness_damage_simultaneous(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")})
        sink = _FakeSink(state)
        mine = _make_creature(state, ref="mine", name="Wall", controller="p1", power=0, toughness=5)
        theirs = _make_creature(state, ref="theirs", name="Beast", controller="p2", power=7, toughness=3)

        intent = GrimContestToughnessFightIntent(
            controller="p1",
            source_ref="gc1",
            controlled_creature_ref=mine.ref,
            opponent_creature_ref=theirs.ref,
            had_targets=True,
        )
        actor, details = execute_end_step_bolster_and_toughness_fight_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["controlled_damage_dealt"], 5)
        self.assertEqual(details["opponent_damage_dealt"], 3)
        self.assertEqual(theirs.marked_damage, 5)
        self.assertEqual(mine.marked_damage, 3)
        self.assertEqual(len(state.players["p1"].stats[GRIM_CONTEST_STATS_KEY]), 1)
        self.assertEqual(sink.logs[-1][1], GRIM_CONTEST_EVENT)

    def test_grim_contest_either_target_illegal_deals_no_damage(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")})
        sink = _FakeSink(state)
        mine = _make_creature(state, ref="mine", name="A", controller="p1", power=2, toughness=4)
        theirs = _make_creature(state, ref="theirs", name="B", controller="p2", power=2, toughness=4)

        # Opponent creature leaves battlefield before resolution -> neither deals damage.
        theirs.zone = "graveyard"
        _, d1 = execute_end_step_bolster_and_toughness_fight_intent(
            sink,
            GrimContestToughnessFightIntent(
                controller="p1",
                source_ref="gc1",
                controlled_creature_ref=mine.ref,
                opponent_creature_ref=theirs.ref,
                had_targets=True,
            ),
        )
        self.assertTrue(d1["fizzled"])
        self.assertEqual(mine.marked_damage, 0)
        self.assertEqual(theirs.marked_damage, 0)

        # Controlled creature switches controller -> neither deals damage.
        theirs.zone = "battlefield"
        mine.controller = "p2"
        _, d2 = execute_end_step_bolster_and_toughness_fight_intent(
            sink,
            GrimContestToughnessFightIntent(
                controller="p1",
                source_ref="gc2",
                controlled_creature_ref=mine.ref,
                opponent_creature_ref=theirs.ref,
                had_targets=True,
            ),
        )
        self.assertTrue(d2["fizzled"])
        self.assertEqual(mine.marked_damage, 0)
        self.assertEqual(theirs.marked_damage, 0)

    def test_grim_contest_two_phase_selection_and_illegal_rejection(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")})
        sink = _FakeSink(state)
        mine = _make_creature(state, ref="mine", name="Defender", controller="p1", power=1, toughness=4)
        theirs = _make_creature(state, ref="theirs", name="Raider", controller="p2", power=4, toughness=2)

        handler = GrimContestChoiceHandler()
        item = _FakeStackItem(controller="p1", ref="gc1")
        bound = bind_end_step_bolster_and_toughness_fight_effect(
            sink, item, {"op": GRIM_CONTEST_OP}
        )
        assert bound is not None

        prep1 = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, (mine.ref,))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, prep1.request, prep1.continuation_effect, {"controlled_creature_ref": theirs.ref})

        comp1 = handler.complete(sink, prep1.request, prep1.continuation_effect, {"controlled_creature_ref": mine.ref})
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(sink, item, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, (theirs.ref,))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, prep2.request, prep2.continuation_effect, {"opponent_creature_ref": mine.ref})

        comp2 = handler.complete(sink, prep2.request, prep2.continuation_effect, {"opponent_creature_ref": theirs.ref})
        self.assertEqual(len(comp2.intents), 1)
        execute_end_step_bolster_and_toughness_fight_intent(sink, comp2.intents[0])
        self.assertEqual(theirs.marked_damage, 4)
        self.assertEqual(mine.marked_damage, 2)

    def test_grim_contest_zero_toughness_and_counters_modifiers(self) -> None:
        state = _FakeState(players={"p1": _FakePlayer("p1"), "p2": _FakePlayer("p2")})
        sink = _FakeSink(state)
        mine = _make_creature(
            state,
            ref="mine",
            name="Ornithopter",
            controller="p1",
            power=0,
            toughness=2,
            counters={"+1/+1": 1},
            annotations={
                TEMPORARY_PT_MODIFIERS_KEY: [
                    {"toughness_delta": 2, "turn_sequence": 1},
                ]
            },
        )
        theirs = _make_creature(
            state,
            ref="theirs",
            name="Fragile",
            controller="p2",
            power=5,
            toughness=1,
            annotations={
                TEMPORARY_PT_MODIFIERS_KEY: [
                    {"toughness_delta": -1, "turn_sequence": 1},
                ]
            },
        )

        _, details = execute_end_step_bolster_and_toughness_fight_intent(
            sink,
            GrimContestToughnessFightIntent(
                controller="p1",
                source_ref="gc1",
                controlled_creature_ref=mine.ref,
                opponent_creature_ref=theirs.ref,
                had_targets=True,
            ),
        )
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["controlled_damage_dealt"], 5)
        self.assertEqual(details["opponent_damage_dealt"], 0)
        self.assertEqual(theirs.marked_damage, 5)
        self.assertEqual(mine.marked_damage, 0)


if __name__ == "__main__":
    unittest.main()
