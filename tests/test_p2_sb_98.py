"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-98`` (``p2-b3-38``).

Covers 2 cards:
1. Triarch Stalker (``1b3ae9c3-1940-4fb8-a47c-2d9e1790f4a3``, 40K)
   - ``Targeting Relay — At the beginning of combat on your turn, choose an
     opponent.``
   - ``Creatures attacking the last chosen player have menace.``
2. Ashling the Pilgrim (``bc92f0ba-2cf0-453c-a0d3-98a8784fe55b``, CMM)
   - ``{1}{R}: Put a +1/+1 counter on Ashling. If this is the third time this
     ability has resolved this turn, remove all +1/+1 counters from Ashling,
     and it deals that much damage to each creature and each player.``
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.p2_combat_triggers_15_runtime import (
    ASHLING_THE_PILGRIM_CAPABILITY,
    ASHLING_THE_PILGRIM_EVENT,
    ASHLING_THE_PILGRIM_NAME,
    ASHLING_THE_PILGRIM_OP,
    ASHLING_THE_PILGRIM_ORACLE_ID,
    AshlingThePilgrimIntent,
    P2_B3_38_OPS,
    TRIARCH_STALKER_CHOSEN_EVENT,
    TRIARCH_STALKER_MENACE_CAPABILITY,
    TRIARCH_STALKER_NAME,
    TRIARCH_STALKER_ORACLE_ID,
    TRIARCH_STALKER_RELAY_CAPABILITY,
    TRIARCH_STALKER_RELAY_OP,
    TriarchStalkerRelayIntent,
    active_triarch_stalker_targets,
    ashling_resolution_count_this_turn,
    bind_p2_b3_38_effect,
    execute_p2_b3_38_intent,
    triarch_stalker_grants_menace,
    triarch_stalker_last_chosen_player,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_38.json"
_TARGET_ORACLE_IDS = (TRIARCH_STALKER_ORACLE_ID, ASHLING_THE_PILGRIM_ORACLE_ID)


def _cloned_registry_with_sb98_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        TRIARCH_STALKER_RELAY_CAPABILITY,
        TRIARCH_STALKER_MENACE_CAPABILITY,
        ASHLING_THE_PILGRIM_CAPABILITY,
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    seed: int = 98,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB98 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb98_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )


class _RecordingSink:
    def __init__(self, state):
        self.state = state
        self.events: list[tuple[str, str, dict]] = []

    def emit_event(self, code, summary, details, *, changed_players=None, actor=None):
        self.events.append((code, summary, dict(details)))


def _place_permanent(
    state,
    *,
    object_id: str,
    ref: str,
    controller: str,
    printed_name: str,
    oracle_id: str,
    type_line: str = "Creature — Test",
    counters: dict[str, int] | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=controller,
        controller=controller,
        zone="battlefield",
        marked_damage=0,
        annotations={"type_line": type_line},
    )
    if counters:
        card.counters.update(counters)
    state.cards[object_id] = card
    bf = state.players[controller].zones.setdefault("battlefield", [])
    if ref not in bf:
        bf.append(ref)
    return card


class TestP2SB98WireAndRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_matches_both_cards_with_real_oracle_ids(self) -> None:
        data = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)

        handlers = load_p2_wire_spec_handlers(_WIRE_SPEC_PATH.parent)
        matched_faces = {
            name for h in handlers for name in h.face_names
        }
        self.assertIn(TRIARCH_STALKER_NAME, matched_faces)
        self.assertIn(ASHLING_THE_PILGRIM_NAME, matched_faces)

        for name, expected_oid in (
            (TRIARCH_STALKER_NAME, TRIARCH_STALKER_ORACLE_ID),
            (ASHLING_THE_PILGRIM_NAME, ASHLING_THE_PILGRIM_ORACLE_ID),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces), 1)
            face = ir.faces[0]
            self.assertTrue(face.nodes, f"{name} should compile to non-empty nodes")
            self.assertTrue(
                all(n.lowerable for n in face.nodes),
                f"{name} nodes should all be lowerable; nodes={face.nodes}",
            )

    def test_default_choice_registry_registers_sb98_handlers(self) -> None:
        registry = default_semantic_choice_registry()
        for op in (TRIARCH_STALKER_RELAY_OP, ASHLING_THE_PILGRIM_OP):
            self.assertIn(op, P2_B3_38_OPS)
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

    def test_register_generated_programs_with_trusted_caps(self) -> None:
        cap_reg = _cloned_registry_with_sb98_trusted()
        sem_reg = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem_reg,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )


class TestTriarchStalkerP2SB98(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_targeting_relay_multiplayer_choice_overwrite_and_menace(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C", "D"))
        state = engine.state
        stalker = _place_permanent(
            state,
            object_id="obj-stalker-1",
            ref="stalker-1",
            controller="A",
            printed_name=TRIARCH_STALKER_NAME,
            oracle_id=TRIARCH_STALKER_ORACLE_ID,
            type_line="Artifact Creature — Necron",
        )
        attacker_a = _place_permanent(
            state,
            object_id="obj-atk-a",
            ref="atk-a",
            controller="A",
            printed_name="Swamp Bear",
            oracle_id="00000000-0000-0000-0000-000000000001",
        )
        attacker_c = _place_permanent(
            state,
            object_id="obj-atk-c",
            ref="atk-c",
            controller="C",
            printed_name="Other Bear",
            oracle_id="00000000-0000-0000-0000-000000000002",
        )

        item = StackItem(
            ref="stk-relay-1",
            stack_id="stk-relay-1",
            label="Targeting Relay",
            kind="triggered_ability",
            controller="A",
            source_object_id=stalker.object_id,
        )
        bound = bind_p2_b3_38_effect(
            engine,
            item,
            {"op": TRIARCH_STALKER_RELAY_OP, "p2_b3_38_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(set(bound["_opponent_candidates"]), {"B", "C", "D"})
        self.assertNotIn("A", bound["_opponent_candidates"])

        handler = default_semantic_choice_registry().handler_for_operation(TRIARCH_STALKER_RELAY_OP)
        ctx = SimpleNamespace(actor="A", query=None)
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {"opponent": "A"}, None)

        completion = handler.complete(continuation, {"opponent": "B"}, None)
        sink = _RecordingSink(state)
        for intent in completion.intents:
            execute_p2_b3_38_intent(sink, intent)

        self.assertEqual(triarch_stalker_last_chosen_player(state, stalker.object_id), "B")
        self.assertEqual(active_triarch_stalker_targets(state), frozenset({"B"}))
        self.assertTrue(
            triarch_stalker_grants_menace(state, attacker_id=attacker_a.object_id, defending_player="B")
        )
        self.assertTrue(
            triarch_stalker_grants_menace(state, attacker_id=attacker_c.object_id, defending_player="B")
        )
        self.assertFalse(
            triarch_stalker_grants_menace(state, attacker_id=attacker_a.object_id, defending_player="C")
        )
        self.assertEqual(sink.events[-1][0], TRIARCH_STALKER_CHOSEN_EVENT)

        # Resolve Targeting Relay again choosing D -> overwrites B ("last chosen player").
        completion2 = handler.complete(continuation, {"opponent": "D"}, None)
        for intent in completion2.intents:
            execute_p2_b3_38_intent(sink, intent)
        self.assertEqual(triarch_stalker_last_chosen_player(state, stalker.object_id), "D")
        self.assertFalse(
            triarch_stalker_grants_menace(state, attacker_id=attacker_a.object_id, defending_player="B")
        )
        self.assertTrue(
            triarch_stalker_grants_menace(state, attacker_id=attacker_a.object_id, defending_player="D")
        )

        # Removing Triarch Stalker from battlefield clears static menace grant.
        stalker.zone = "graveyard"
        state.players["A"].zones["battlefield"].remove(stalker.ref)
        self.assertIsNone(triarch_stalker_last_chosen_player(state, stalker.object_id))
        self.assertFalse(
            triarch_stalker_grants_menace(state, attacker_id=attacker_a.object_id, defending_player="D")
        )

    def test_targeting_relay_auto_continues_with_single_opponent(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        state = engine.state
        stalker = _place_permanent(
            state,
            object_id="obj-stalker-1v1",
            ref="stalker-1v1",
            controller="A",
            printed_name=TRIARCH_STALKER_NAME,
            oracle_id=TRIARCH_STALKER_ORACLE_ID,
            type_line="Artifact Creature — Necron",
        )
        handler = default_semantic_choice_registry().handler_for_operation(TRIARCH_STALKER_RELAY_OP)
        ctx = SimpleNamespace(actor="A", query=None)
        prep = handler.prepare(
            {
                "op": TRIARCH_STALKER_RELAY_OP,
                "p2_b3_38_version": 1,
                "_actor": "A",
                "_source_object_id": stalker.object_id,
                "_source_logical_object_id": getattr(stalker, "logical_object_id", None),
                "_opponent_candidates": ("B",),
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, TriarchStalkerRelayIntent)
        self.assertEqual(intent.chosen_opponent, "B")


class TestAshlingThePilgrimP2SB98(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ashling_counters_third_resolution_sweep_and_fourth_does_not_repeat(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B", "C"))
        state = engine.state
        state.turn_sequence = 3
        initial_life = {pid: state.players[pid].life for pid in ("A", "B", "C")}

        ashling = _place_permanent(
            state,
            object_id="obj-ashling",
            ref="ashling-1",
            controller="A",
            printed_name=ASHLING_THE_PILGRIM_NAME,
            oracle_id=ASHLING_THE_PILGRIM_ORACLE_ID,
            type_line="Legendary Creature — Elemental Shaman",
        )
        bystander = _place_permanent(
            state,
            object_id="obj-bystander",
            ref="bystander-1",
            controller="B",
            printed_name="Hill Giant",
            oracle_id="00000000-0000-0000-0000-000000000003",
            type_line="Creature — Giant",
        )

        handler = default_semantic_choice_registry().handler_for_operation(ASHLING_THE_PILGRIM_OP)
        sink = _RecordingSink(state)
        ctx = SimpleNamespace(actor="A", query=None)

        def activate_and_resolve():
            item = StackItem(
                ref="stk-ashling",
                stack_id="stk-ashling",
                label=ASHLING_THE_PILGRIM_NAME,
                kind="activated_ability",
                controller="A",
                source_object_id=ashling.object_id,
            )
            bound = bind_p2_b3_38_effect(
                engine,
                item,
                {"op": ASHLING_THE_PILGRIM_OP, "p2_b3_38_version": 1, "player": "$controller"},
            )
            prep = handler.prepare(bound, ctx)
            self.assertIsNone(prep.request)
            self.assertIsNotNone(prep.auto_continue)
            for intent in prep.preparation_intents:
                self.assertIsInstance(intent, AshlingThePilgrimIntent)
                execute_p2_b3_38_intent(sink, intent)

        # 1st resolution: +1/+1 counter only.
        activate_and_resolve()
        self.assertEqual(ashling.counters.get("+1/+1", 0), 1)
        self.assertEqual(ashling.marked_damage, 0)
        self.assertEqual(bystander.marked_damage, 0)
        self.assertEqual(ashling_resolution_count_this_turn(state, ashling.object_id), 1)

        # 2nd resolution: 2nd +1/+1 counter only.
        activate_and_resolve()
        self.assertEqual(ashling.counters.get("+1/+1", 0), 2)
        self.assertEqual(ashling.marked_damage, 0)
        self.assertEqual(bystander.marked_damage, 0)

        # 3rd resolution: adds 3rd counter, removes all 3, deals 3 damage to each creature & player.
        activate_and_resolve()
        self.assertEqual(ashling.counters.get("+1/+1", 0), 0)
        self.assertEqual(ashling.marked_damage, 3)
        self.assertEqual(bystander.marked_damage, 3)
        for pid in ("A", "B", "C"):
            self.assertEqual(state.players[pid].life, initial_life[pid] - 3)
        self.assertEqual(sink.events[-1][0], ASHLING_THE_PILGRIM_EVENT)
        self.assertTrue(sink.events[-1][2]["triggered_sweep"])
        self.assertEqual(sink.events[-1][2]["damage_amount"], 3)

        # 4th resolution same turn: adds 1 counter, does NOT sweep again.
        activate_and_resolve()
        self.assertEqual(ashling.counters.get("+1/+1", 0), 1)
        self.assertEqual(ashling.marked_damage, 3)
        self.assertEqual(bystander.marked_damage, 3)
        for pid in ("A", "B", "C"):
            self.assertEqual(state.players[pid].life, initial_life[pid] - 3)
        self.assertFalse(sink.events[-1][2]["triggered_sweep"])

        # Next turn: count resets to 1.
        state.turn_sequence = 4
        activate_and_resolve()
        self.assertEqual(ashling_resolution_count_this_turn(state, ashling.object_id), 1)
        self.assertEqual(ashling.counters.get("+1/+1", 0), 2)
        self.assertFalse(sink.events[-1][2]["triggered_sweep"])

    def test_ashling_uses_total_existing_plus_one_counters_on_sweep(self) -> None:
        engine = _build_engine(self.db, seats=("A", "B"))
        state = engine.state
        state.turn_sequence = 1
        initial_life_b = state.players["B"].life

        ashling = _place_permanent(
            state,
            object_id="obj-ashling-extra",
            ref="ashling-extra",
            controller="A",
            printed_name=ASHLING_THE_PILGRIM_NAME,
            oracle_id=ASHLING_THE_PILGRIM_ORACLE_ID,
            type_line="Legendary Creature — Elemental Shaman",
            counters={"+1/+1": 2},
        )
        sink = _RecordingSink(state)
        for _ in range(3):
            execute_p2_b3_38_intent(
                sink,
                AshlingThePilgrimIntent(
                    actor="A",
                    source_object_id=ashling.object_id,
                    source_logical_object_id=getattr(ashling, "logical_object_id", None),
                ),
            )
        # Started with 2 + added 3 = 5 damage dealt, all counters removed.
        self.assertEqual(ashling.counters.get("+1/+1", 0), 0)
        self.assertEqual(ashling.marked_damage, 5)
        self.assertEqual(state.players["B"].life, initial_life_b - 5)


if __name__ == "__main__":
    unittest.main()
