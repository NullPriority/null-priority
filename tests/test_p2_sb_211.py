"""Unit tests for P2 Stage B batch ``p2-sb-211`` (``p2-b5-31``).

Cards covered:
1. Powerful Broker (``2b3d76e7-faaa-4e6f-9e21-a88dd719247e``)
2. Rhino's Rampage (``0a744206-04c4-46cb-b64d-cf192c9324df``)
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
from quorune.semantic_runtime.damage_removal_powerful_rhino_runtime import (
    P2_B5_31_INTENT_TYPES,
    P2_B5_31_OPS,
    POWERFUL_BROKER_CAPABILITY,
    POWERFUL_BROKER_EVENT,
    POWERFUL_BROKER_NAME,
    POWERFUL_BROKER_OP,
    POWERFUL_BROKER_ORACLE_ID,
    RHINOS_OPTION_DECLINE,
    RHINOS_RAMPAGE_CAPABILITY,
    RHINOS_RAMPAGE_DESTROY_EVENT,
    RHINOS_RAMPAGE_DESTROY_OP,
    RHINOS_RAMPAGE_EVENT,
    RHINOS_RAMPAGE_NAME,
    RHINOS_RAMPAGE_OP,
    RHINOS_RAMPAGE_ORACLE_ID,
    RHINOS_RAMPAGE_RIVAL_OP,
    PowerfulBrokerIntent,
    RhinosRampageDestroyArtifactIntent,
    RhinosRampageIntent,
    bind_p2_b5_31_effect,
    can_activate_powerful_broker_sorcery,
    compute_rhinos_rampage_excess,
    legal_noncreature_artifacts_mv_le_3,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_31.json"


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
        game_id="test-p2-sb-211",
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
    counters: dict[str, int] | None = None,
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
        counters=dict(counters) if counters is not None else {},
    )
    state.cards[object_id] = card
    state.players[ctrl].zones.setdefault(zone, []).append(object_id)
    return card


def _make_stack_item(
    *,
    ref: str,
    label: str,
    controller: str,
    source_object_id: str,
    op: str,
    kind: str = "spell",
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=ref,
        label=label,
        kind=kind,
        controller=controller,
        source_object_id=source_object_id,
        card_object_id=None if kind == "trigger" else source_object_id,
        context={"effects": [{"op": op, "controller": controller, "source_ref": ref}]},
    )


class TestP2Sb211(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_registry_and_wire_spec_p2_sb_211(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(handlers), {POWERFUL_BROKER_NAME, RHINOS_RAMPAGE_NAME})
        for h in handlers.values():
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        broker_rec = self.db.lookup(POWERFUL_BROKER_NAME)
        rampage_rec = self.db.lookup(RHINOS_RAMPAGE_NAME)
        self.assertEqual(broker_rec.oracle_id, POWERFUL_BROKER_ORACLE_ID)
        self.assertEqual(rampage_rec.oracle_id, RHINOS_RAMPAGE_ORACLE_ID)

        registry = default_semantic_choice_registry()
        for op in P2_B5_31_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B5_31_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        bound = bind_p2_b5_31_effect(
            None,
            _make_stack_item(
                ref="stk-1",
                label=POWERFUL_BROKER_NAME,
                controller="p1",
                source_object_id="1",
                op=POWERFUL_BROKER_OP,
                kind="activated",
            ),
            {"op": POWERFUL_BROKER_OP},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["controller"], "p1")

    def test_powerful_broker_permanent_counters_p2_sb_211(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        broker = _add_card(
            state,
            object_id="1",
            ref="obj_broker",
            oracle_id=POWERFUL_BROKER_ORACLE_ID,
            name=POWERFUL_BROKER_NAME,
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 2, "charge": 1, "zero_kind": 0},
        )
        item = _make_stack_item(
            ref="stk_broker",
            label=POWERFUL_BROKER_NAME,
            controller="p1",
            source_object_id="1",
            op=POWERFUL_BROKER_OP,
            kind="activated",
        )
        effect = {"op": POWERFUL_BROKER_OP, "controller": "p1", "source_ref": "obj_broker"}
        handler = default_semantic_choice_registry().handler_for_operation(POWERFUL_BROKER_OP)
        prep = handler.prepare(sink, item, effect)
        self.assertIsNotNone(prep.request)
        self.assertIn("obj_broker", prep.request.choice.legal_values)
        self.assertIn("player:p1", prep.request.choice.legal_values)

        comp = handler.complete(sink, item, effect, prep.request, "obj_broker")
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["added"], {"+1/+1": 1, "charge": 1})
        self.assertEqual(broker.counters["+1/+1"], 3)
        self.assertEqual(broker.counters["charge"], 2)
        self.assertEqual(broker.counters["zero_kind"], 0)
        self.assertEqual(state.events[-1].code, POWERFUL_BROKER_EVENT)

    def test_powerful_broker_player_counters_p2_sb_211(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="obj_broker",
            oracle_id=POWERFUL_BROKER_ORACLE_ID,
            name=POWERFUL_BROKER_NAME,
            zone="battlefield",
            owner="p1",
        )
        state.players["p2"].counters = {"poison": 4, "experience": 1}
        item = _make_stack_item(
            ref="stk_broker",
            label=POWERFUL_BROKER_NAME,
            controller="p1",
            source_object_id="1",
            op=POWERFUL_BROKER_OP,
            kind="activated",
        )
        effect = {"op": POWERFUL_BROKER_OP, "controller": "p1", "source_ref": "obj_broker"}
        handler = default_semantic_choice_registry().handler_for_operation(POWERFUL_BROKER_OP)
        prep = handler.prepare(sink, item, effect)
        comp = handler.complete(sink, item, effect, prep.request, "player:p2")
        actor, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["target_kind"], "player")
        self.assertEqual(details["added"], {"poison": 1, "experience": 1})
        self.assertEqual(state.players["p2"].counters["poison"], 5)
        self.assertEqual(state.players["p2"].counters["experience"], 2)

    def test_powerful_broker_sorcery_and_fizzle_p2_sb_211(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        broker = _add_card(
            state,
            object_id="1",
            ref="obj_broker",
            oracle_id=POWERFUL_BROKER_ORACLE_ID,
            name=POWERFUL_BROKER_NAME,
            zone="battlefield",
            owner="p1",
        )
        self.assertTrue(can_activate_powerful_broker_sorcery(sink, broker, "p1"))
        state.phase = "combat"
        self.assertFalse(can_activate_powerful_broker_sorcery(sink, broker, "p1"))
        state.phase = "main1"
        state.active_player = "p2"
        self.assertFalse(can_activate_powerful_broker_sorcery(sink, broker, "p1"))
        state.active_player = "p1"
        state.stack.append(
            _make_stack_item(
                ref="other",
                label="Other",
                controller="p1",
                source_object_id="9",
                op="noop",
            )
        )
        self.assertFalse(can_activate_powerful_broker_sorcery(sink, broker, "p1"))
        state.stack.clear()
        broker.tapped = True
        self.assertFalse(can_activate_powerful_broker_sorcery(sink, broker, "p1"))

        # Fizzle when permanent leaves battlefield before resolution.
        broker.zone = "graveyard"
        _, details = execute_creation_intent(
            sink,
            PowerfulBrokerIntent(
                controller="p1",
                source_ref="obj_broker",
                target_kind="permanent",
                target_id="obj_broker",
            ),
        )
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["added"], {})

    def test_rhinos_rampage_excess_destroys_artifact_p2_sb_211(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        own = _add_card(
            state,
            object_id="1",
            ref="own_beast",
            oracle_id="fake-own",
            name="Own Beast",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Beast", "power": 3, "toughness": 3},
        )
        opp = _add_card(
            state,
            object_id="2",
            ref="opp_bear",
            oracle_id="fake-opp",
            name="Opp Bear",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature — Bear", "power": 2, "toughness": 2},
        )
        sol_ring = _add_card(
            state,
            object_id="3",
            ref="opp_ring",
            oracle_id="fake-ring",
            name="Test Ring",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact", "mana_value": 1},
        )
        _add_card(
            state,
            object_id="4",
            ref="opp_big_art",
            oracle_id="fake-big",
            name="Big Artifact",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact", "mana_value": 4},
        )
        _add_card(
            state,
            object_id="5",
            ref="opp_art_creat",
            oracle_id="fake-ac",
            name="Artifact Creature",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact Creature — Golem", "mana_value": 2},
        )

        # Only noncreature artifact with MV <= 3 is legal.
        self.assertEqual(legal_noncreature_artifacts_mv_le_3(sink), ("opp_ring",))
        # Own 3/3 gets +1/+0 -> 4 power vs 2/2 -> excess 2!
        self.assertEqual(compute_rhinos_rampage_excess(sink, "p1", "own_beast", "opp_bear"), 2)

        reg = default_semantic_choice_registry()
        item = _make_stack_item(
            ref="stk_rr",
            label=RHINOS_RAMPAGE_NAME,
            controller="p1",
            source_object_id="99",
            op=RHINOS_RAMPAGE_OP,
        )
        h1 = reg.handler_for_operation(RHINOS_RAMPAGE_OP)
        e1 = {"op": RHINOS_RAMPAGE_OP, "controller": "p1", "source_ref": "stk_rr"}
        p1 = h1.prepare(sink, item, e1)
        c1 = h1.complete(sink, item, e1, p1.request, "own_beast")
        self.assertEqual(len(c1.prepend_effects), 1)
        e2 = dict(c1.prepend_effects[0])
        self.assertEqual(e2["op"], RHINOS_RAMPAGE_RIVAL_OP)

        h2 = reg.handler_for_operation(RHINOS_RAMPAGE_RIVAL_OP)
        p2 = h2.prepare(sink, item, e2)
        c2 = h2.complete(sink, item, e2, p2.request, "opp_bear")
        self.assertEqual(len(c2.intents), 1)
        self.assertEqual(len(c2.prepend_effects), 1)
        e3 = dict(c2.prepend_effects[0])
        self.assertEqual(e3["op"], RHINOS_RAMPAGE_DESTROY_OP)
        self.assertEqual(e3["excess_damage"], 2)

        _, fight_details = execute_creation_intent(sink, c2.intents[0])
        self.assertTrue(fight_details["pump_applied"])
        self.assertTrue(fight_details["fought"])
        self.assertEqual(fight_details["damage_to_opponent"], 4)
        self.assertEqual(fight_details["damage_to_own"], 2)
        self.assertEqual(fight_details["excess_damage"], 2)
        self.assertEqual(opp.marked_damage, 4)
        self.assertEqual(own.marked_damage, 2)
        self.assertEqual(state.events[-1].code, RHINOS_RAMPAGE_EVENT)

        h3 = reg.handler_for_operation(RHINOS_RAMPAGE_DESTROY_OP)
        p3 = h3.prepare(sink, item, e3)
        self.assertIn(RHINOS_OPTION_DECLINE, p3.request.choice.legal_values)
        self.assertIn("opp_ring", p3.request.choice.legal_values)
        self.assertNotIn("opp_big_art", p3.request.choice.legal_values)
        self.assertNotIn("opp_art_creat", p3.request.choice.legal_values)

        with self.assertRaises(SemanticChoiceError):
            h3.complete(sink, item, e3, p3.request, "opp_big_art")

        c3 = h3.complete(sink, item, e3, p3.request, "opp_ring")
        _, d_details = execute_creation_intent(sink, c3.intents[0])
        self.assertTrue(d_details["destroyed"])
        self.assertEqual(sol_ring.zone, "graveyard")
        self.assertIn("3", state.players["p2"].zones["graveyard"])
        self.assertEqual(state.events[-1].code, RHINOS_RAMPAGE_DESTROY_EVENT)

    def test_rhinos_rampage_edge_cases_p2_sb_211(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="own_small",
            oracle_id="fake-own",
            name="Own Small",
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature", "power": 1, "toughness": 2},
        )
        _add_card(
            state,
            object_id="2",
            ref="opp_wall",
            oracle_id="fake-opp",
            name="Opp Wall",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Creature", "power": 0, "toughness": 4},
        )
        indes = _add_card(
            state,
            object_id="3",
            ref="indes_art",
            oracle_id="fake-indes",
            name="Indestructible Artifact",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Artifact", "mana_value": 2, "indestructible": True},
        )

        # 1 + 1 = 2 power vs 4 toughness -> 0 excess -> no destroy prompt!
        reg = default_semantic_choice_registry()
        item = _make_stack_item(
            ref="stk_rr2",
            label=RHINOS_RAMPAGE_NAME,
            controller="p1",
            source_object_id="99",
            op=RHINOS_RAMPAGE_OP,
        )
        h2 = reg.handler_for_operation(RHINOS_RAMPAGE_RIVAL_OP)
        e2 = {
            "op": RHINOS_RAMPAGE_RIVAL_OP,
            "controller": "p1",
            "source_ref": "stk_rr2",
            "own_creature_ref": "own_small",
        }
        p2 = h2.prepare(sink, item, e2)
        c2 = h2.complete(sink, item, e2, p2.request, "opp_wall")
        self.assertEqual(c2.prepend_effects, ())

        # Indestructible artifact survives destroy.
        _, ind_details = execute_creation_intent(
            sink,
            RhinosRampageDestroyArtifactIntent(
                controller="p1",
                source_ref="stk_rr2",
                artifact_ref="indes_art",
            ),
        )
        self.assertFalse(ind_details["destroyed"])
        self.assertTrue(ind_details["indestructible"])
        self.assertEqual(indes.zone, "battlefield")

        # Decline option does not destroy anything.
        _, dec_details = execute_creation_intent(
            sink,
            RhinosRampageDestroyArtifactIntent(
                controller="p1",
                source_ref="stk_rr2",
                artifact_ref="",
            ),
        )
        self.assertFalse(dec_details["destroyed"])
        self.assertTrue(dec_details["declined"])


if __name__ == "__main__":
    unittest.main()
