"""Focused Stage B tests for P2 Batch 4 ``p2-sb-134`` (``p2-b4-14``).

Cards covered:
1. Grave Endeavor (``917dc5a0-071d-4658-ab58-29ac841260f7``)
2. Hellish Rebuke (``5d307515-6ea1-4b1f-8e4b-49bfebfbdfcc``)
"""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from tests.common import resolve_pinned_card_db
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_damage_removal_12_choices import (
    GraveEndeavorChoiceHandler,
    GraveEndeavorReturnChoiceHandler,
    HellishRebukeChoiceHandler,
    HellishRebukeTriggerChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_05_runtime import (
    GRAVE_ENDEAVOR_CAPABILITY,
    GRAVE_ENDEAVOR_EVENT,
    GRAVE_ENDEAVOR_NAME,
    GRAVE_ENDEAVOR_OP,
    GRAVE_ENDEAVOR_ORACLE_ID,
    GRAVE_ENDEAVOR_RETURN_OP,
    HELLISH_REBUKE_CAPABILITY,
    HELLISH_REBUKE_EVENT,
    HELLISH_REBUKE_NAME,
    HELLISH_REBUKE_OP,
    HELLISH_REBUKE_ORACLE_ID,
    HELLISH_REBUKE_STATS_KEY,
    HELLISH_REBUKE_TRIGGER_EVENT,
    HELLISH_REBUKE_TRIGGER_OP,
    GraveEndeavorResolveIntent,
    HellishRebukeIntent,
    HellishRebukeTriggerIntent,
    active_hellish_rebuke_grants_for,
    bind_p2_b4_14_effect,
    clear_expired_hellish_rebuke_grants,
    enqueue_hellish_rebuke_triggers_for_damage,
    roll_two_d10,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"


def _cloned_registry_with_sb134_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (GRAVE_ENDEAVOR_CAPABILITY, HELLISH_REBUKE_CAPABILITY):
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
    seats: tuple[str, ...] = ("A", "B", "C"),
    seed: int = 134,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB134 Test",
        (DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)),
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )
    engine.capabilities = _cloned_registry_with_sb134_trusted()
    if engine.semantics is None:
        engine.semantics = SemanticRegistry()
    return engine


def _put_card_in_zone(
    engine: CommanderEngine,
    owner: str,
    zone: str,
    *,
    name: str,
    oracle_id: str,
    ref: str,
    object_id: str,
    type_line: str,
    controller: str | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        annotations={"type_line": type_line},
    )
    engine.state.cards[object_id] = card
    engine.state.players[card.controller if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


def _find_seed_with_distinct_rolls(actor: str = "A") -> tuple[int, tuple[int, int]]:
    for seed in range(1, 50):
        r1, r2 = roll_two_d10(seed, actor, 1)
        if r1 != r2:
            return seed, (r1, r2)
    raise AssertionError("Expected a seed producing two distinct d10 results")


def _find_seed_with_equal_rolls(actor: str = "A") -> tuple[int, tuple[int, int]]:
    for seed in range(1, 500):
        r1, r2 = roll_two_d10(seed, actor, 1)
        if r1 == r2:
            return seed, (r1, r2)
    raise AssertionError("Expected a seed producing two equal d10 results")


class TestP2Sb134(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_134(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_name = {}
        for h in handlers:
            for fn in h.face_names:
                by_name[fn] = h
        assert GRAVE_ENDEAVOR_NAME in by_name
        assert HELLISH_REBUKE_NAME in by_name

        registry = default_semantic_choice_registry()
        assert isinstance(registry.handler_for_operation(GRAVE_ENDEAVOR_OP), GraveEndeavorChoiceHandler)
        assert isinstance(registry.handler_for_operation(GRAVE_ENDEAVOR_RETURN_OP), GraveEndeavorReturnChoiceHandler)
        assert isinstance(registry.handler_for_operation(HELLISH_REBUKE_OP), HellishRebukeChoiceHandler)
        assert isinstance(registry.handler_for_operation(HELLISH_REBUKE_TRIGGER_OP), HellishRebukeTriggerChoiceHandler)

        assert GraveEndeavorResolveIntent in CREATION_INTENT_TYPES
        assert HellishRebukeIntent in CREATION_INTENT_TYPES
        assert HellishRebukeTriggerIntent in CREATION_INTENT_TYPES

    def test_oracle_ids_match_pinned_db_p2_sb_134(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        ge = db.lookup(GRAVE_ENDEAVOR_NAME)
        hr = db.lookup(HELLISH_REBUKE_NAME)
        assert ge is not None and ge.oracle_id == GRAVE_ENDEAVOR_ORACLE_ID
        assert hr is not None and hr.oracle_id == HELLISH_REBUKE_ORACLE_ID

    def test_grave_endeavor_distinct_rolls_full_flow_p2_sb_134(self) -> None:
        seed, (r1, r2) = _find_seed_with_distinct_rolls("A")
        chosen, other = max(r1, r2), min(r1, r2)

        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db, seats=("A", "B", "C"), seed=seed)
        bear = _put_card_in_zone(
            engine,
            "A",
            "graveyard",
            name="Grizzly Bears",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            ref="card:bear:1",
            object_id="obj-bear-1",
            type_line="Creature — Bear",
        )

        life_a_before = engine.state.players["A"].life
        life_b_before = engine.state.players["B"].life
        life_c_before = engine.state.players["C"].life

        # Step 1: Roll two d10 and pause to pick one result.
        h1 = GraveEndeavorChoiceHandler()
        ctx = SimpleNamespace(actor="A", query=SimpleNamespace(state=engine.state, db=db))
        prep1 = h1.prepare(
            {"op": GRAVE_ENDEAVOR_OP, "p2_b4_14_version": 1, "_actor": "A", "_source_ref": "stack:ge:1"},
            ctx,
        )
        assert prep1.request is not None
        cont1 = SimpleNamespace(effect=prep1.continuation_effect)
        comp1 = h1.complete(cont1, {"result": chosen}, ctx.query)
        assert len(comp1.prepend_effects) == 1
        next_effect = comp1.prepend_effects[0]
        assert next_effect["op"] == GRAVE_ENDEAVOR_RETURN_OP
        assert next_effect["_chosen_result"] == chosen
        assert next_effect["_other_result"] == other

        # Step 2: Pause to choose a creature card from graveyard.
        h2 = GraveEndeavorReturnChoiceHandler()
        prep2 = h2.prepare(next_effect, ctx)
        assert prep2.request is not None
        cont2 = SimpleNamespace(effect=prep2.continuation_effect)
        comp2 = h2.complete(cont2, {"creature": bear.ref}, ctx.query)
        assert len(comp2.intents) == 1
        intent = comp2.intents[0]
        assert isinstance(intent, GraveEndeavorResolveIntent)

        # Execute intent.
        actor, payload = execute_creation_intent(engine, intent)
        assert actor == "A"
        assert payload["chosen_result"] == chosen
        assert payload["other_result"] == other
        assert payload["counters_added"] == chosen
        assert payload["returned_ref"] == bear.ref

        assert engine.state.cards[bear.object_id].zone == "battlefield"
        assert engine.state.cards[bear.object_id].controller == "A"
        assert int(engine.state.cards[bear.object_id].counters.get("+1/+1", 0)) == chosen
        assert engine.state.players["A"].life == life_a_before + other
        assert engine.state.players["B"].life == life_b_before - other
        assert engine.state.players["C"].life == life_c_before - other
        assert any(a.get("kind") == "die_roll" and a.get("sides") == 10 for a in engine.state.annotations)
        assert any(e.code == GRAVE_ENDEAVOR_EVENT for e in engine.state.events)

    def test_grave_endeavor_equal_rolls_and_empty_gy_p2_sb_134(self) -> None:
        seed, (r1, r2) = _find_seed_with_equal_rolls("A")
        assert r1 == r2

        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db, seats=("A", "B"), seed=seed)
        life_a_before = engine.state.players["A"].life
        life_b_before = engine.state.players["B"].life

        h1 = GraveEndeavorChoiceHandler()
        ctx = SimpleNamespace(actor="A", query=SimpleNamespace(state=engine.state, db=db))
        prep1 = h1.prepare(
            {"op": GRAVE_ENDEAVOR_OP, "p2_b4_14_version": 1, "_actor": "A", "_source_ref": "stack:ge:2"},
            ctx,
        )
        assert prep1.request is None
        assert prep1.auto_continue is not None
        next_effect = prep1.auto_continue.prepend_effects[0]

        h2 = GraveEndeavorReturnChoiceHandler()
        prep2 = h2.prepare(next_effect, ctx)
        assert prep2.request is None
        assert len(prep2.preparation_intents) == 1
        _, payload = execute_creation_intent(engine, prep2.preparation_intents[0])
        assert payload["returned_ref"] is None
        assert payload["counters_added"] == 0
        assert engine.state.players["A"].life == life_a_before + r1
        assert engine.state.players["B"].life == life_b_before - r1

    def test_hellish_rebuke_snapshot_trigger_and_expiry_p2_sb_134(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        engine = _build_engine(db, seats=("A", "B", "C"), seed=42)

        own_perm = _put_card_in_zone(
            engine,
            "A",
            "battlefield",
            name="Plains",
            oracle_id="bc71ebf6-2056-41f7-be35-b2e5c34afa99",
            ref="perm:a:1",
            object_id="obj-a-1",
            type_line="Basic Land — Plains",
        )
        opp_perm_before = _put_card_in_zone(
            engine,
            "B",
            "battlefield",
            name="Hill Giant",
            oracle_id="342199e0-15b6-4824-83da-25caef2592b3",
            ref="perm:b:1",
            object_id="obj-b-1",
            type_line="Creature — Giant",
        )

        h = HellishRebukeChoiceHandler()
        ctx = SimpleNamespace(actor="A", query=SimpleNamespace(state=engine.state, db=db))
        prep = h.prepare(
            {"op": HELLISH_REBUKE_OP, "p2_b4_14_version": 1, "_actor": "A", "_source_ref": "stack:hr:1"},
            ctx,
        )
        assert prep.request is None
        assert len(prep.preparation_intents) == 1
        _, payload = execute_creation_intent(engine, prep.preparation_intents[0])
        assert opp_perm_before.object_id in payload["affected_object_ids"]
        assert own_perm.object_id not in payload["affected_object_ids"]
        assert any(e.code == HELLISH_REBUKE_EVENT for e in engine.state.events)

        # Permanent entering AFTER Hellish Rebuke resolves must NOT gain the trigger (CR 611.2c).
        opp_perm_after = _put_card_in_zone(
            engine,
            "C",
            "battlefield",
            name="Goblin Piker",
            oracle_id="50608184-90d3-43d2-a221-deb186c78323",
            ref="perm:c:1",
            object_id="obj-c-1",
            type_line="Creature — Goblin Warrior",
        )
        assert active_hellish_rebuke_grants_for(engine.state, opp_perm_after.object_id, "A") == []
        # Damage to a different player (not caster "A") must NOT trigger.
        assert enqueue_hellish_rebuke_triggers_for_damage(engine, opp_perm_before.object_id, "C", 3) == []
        # Zero damage must NOT trigger.
        assert enqueue_hellish_rebuke_triggers_for_damage(engine, opp_perm_before.object_id, "A", 0) == []

        # Real damage from opp_perm_before to caster "A" enqueues a triggered ability on stack.
        stack_before = len(engine.state.stack)
        created = enqueue_hellish_rebuke_triggers_for_damage(
            engine, opp_perm_before.object_id, "A", 3, combat=True
        )
        assert len(created) == 1
        assert len(engine.state.stack) == stack_before + 1
        trig_item = engine.state.stack.pop()
        assert trig_item.kind == "triggered"
        assert trig_item.controller == "B"
        assert trig_item.card_object_id is None

        life_b_before = engine.state.players["B"].life
        th = HellishRebukeTriggerChoiceHandler()
        tprep = th.prepare(trig_item.context["effects"][0], SimpleNamespace(actor="B", query=ctx.query))
        assert tprep.request is None
        _, tpayload = execute_creation_intent(engine, tprep.preparation_intents[0])
        assert tpayload["sacrificed"] is True
        assert tpayload["life_lost"] == 2
        assert engine.state.cards[opp_perm_before.object_id].zone == "graveyard"
        assert engine.state.players["B"].life == life_b_before - 2
        assert any(e.code == HELLISH_REBUKE_TRIGGER_EVENT for e in engine.state.events)

        # Trigger resolving after the permanent already left the battlefield still loses 2 life.
        life_b_before_2 = engine.state.players["B"].life
        ghost_intent = HellishRebukeTriggerIntent(
            actor="B",
            caster="A",
            permanent_object_id=opp_perm_before.object_id,
            permanent_ref=opp_perm_before.ref,
            source_ref="stack:hr:1",
        )
        _, tpayload2 = execute_creation_intent(engine, ghost_intent)
        assert tpayload2["sacrificed"] is False
        assert engine.state.players["B"].life == life_b_before_2 - 2

        # Grants expire when turn_sequence advances.
        assert len(engine.state.players["A"].stats.get(HELLISH_REBUKE_STATS_KEY, ())) >= 1
        engine.state.turn_sequence += 1
        removed = clear_expired_hellish_rebuke_grants(engine.state)
        assert removed >= 1
        assert active_hellish_rebuke_grants_for(engine.state, opp_perm_before.object_id, "A") == []

    def test_stack_effect_binder_p2_sb_134(self) -> None:
        item = StackItem(ref="stack:test:1", stack_id="1", label="Test", kind="spell", controller="A")
        bound = bind_p2_b4_14_effect(None, item, {"op": GRAVE_ENDEAVOR_OP, "p2_b4_14_version": 1})
        assert bound is not None
        assert bound["_actor"] == "A"
        assert bound["_source_ref"] == "stack:test:1"
        assert bind_p2_b4_14_effect(None, item, {"op": "unrelated_op"}) is None

        with self.assertRaises(Exception):
            bind_p2_b4_14_effect(None, item, {"op": HELLISH_REBUKE_OP, "p2_b4_14_version": 99})

        with self.assertRaises(SemanticChoiceError):
            GraveEndeavorChoiceHandler().prepare(
                {"op": GRAVE_ENDEAVOR_OP, "p2_b4_14_version": 2, "_actor": "A"},
                SimpleNamespace(actor="A"),
            )
