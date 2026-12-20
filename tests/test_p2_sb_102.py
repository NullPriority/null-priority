"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-102`` (``p2-b3-42``).

Covers 2 cards:
1. Bess, Soul Nourisher (``df72b5d6-6f9e-4d6b-acf6-7dec4ff35468``, NCC)
   - ``Whenever one or more other creatures you control with base power and
     toughness 1/1 enter, put a +1/+1 counter on Bess.``
   - ``Whenever Bess attacks, each other creature you control with base power
     and toughness 1/1 gets +X/+X until end of turn, where X is the number of
     +1/+1 counters on Bess.``
2. Change of Plans (``b2f43df5-ec64-4375-b67f-b198732ab0b1``, NCC)
   - ``Each of X target creatures you control connive. You may have any number
     of them phase out.``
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
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_runtime.p2_tokens_counters_11_runtime import (
    BESS_ATTACK_CAPABILITY,
    BESS_ATTACK_EVENT,
    BESS_ATTACK_OP,
    BESS_ETB_CAPABILITY,
    BESS_ETB_EVENT,
    BESS_ETB_OP,
    BESS_NAME,
    BESS_ORACLE_ID,
    CHANGE_OF_PLANS_CAPABILITY,
    CHANGE_OF_PLANS_CONNIVE_EVENT,
    CHANGE_OF_PLANS_EVENT,
    CHANGE_OF_PLANS_NAME,
    CHANGE_OF_PLANS_OP,
    CHANGE_OF_PLANS_ORACLE_ID,
    P2_B3_42_OPS,
    bind_p2_b3_42_effect,
    execute_p2_b3_42_intent,
    is_base_1_1_creature,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_42.json"
_TARGET_ORACLE_IDS = (BESS_ORACLE_ID, CHANGE_OF_PLANS_ORACLE_ID)


def _cloned_registry_with_sb102_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        BESS_ETB_CAPABILITY,
        BESS_ATTACK_CAPABILITY,
        CHANGE_OF_PLANS_CAPABILITY,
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
    seed: int = 10201,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB102 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb102_trusted()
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


def _add_card(
    engine: CommanderEngine,
    *,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    oid = f"obj_{ref}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        counters=dict(counters or {}),
        annotations=dict(annotations or {}),
    )
    engine.state.cards[oid] = card
    if zone == "battlefield":
        engine.state.players[ctrl].zones["battlefield"].append(oid)
    else:
        engine.state.players[owner].zones[zone].append(oid)
    return card


def _add_token_creature(
    engine: CommanderEngine,
    *,
    ref: str,
    owner: str,
    power: int,
    toughness: int,
    name: str = "Citizen",
    controller: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    ctrl = controller or owner
    base_name = "Llanowar Elves" if (power, toughness) == (1, 1) else "Grizzly Bears"
    base_oid = engine.card_db.lookup(base_name).oracle_id
    return _add_card(
        engine,
        ref=ref,
        oracle_id=base_oid,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        counters=counters,
        annotations={
            "type_line": "Token Creature — Citizen",
            "power": str(power),
            "toughness": str(toughness),
            "is_token": True,
        },
    )


class _SimpleQuery:
    def __init__(self, engine: CommanderEngine) -> None:
        self._engine = engine

    def objects(self, *, zones=None, controller=None):
        rows = []
        allowed_zones = set(zones) if zones is not None else None
        for card in self._engine.state.cards.values():
            if allowed_zones is not None and card.zone not in allowed_zones:
                continue
            if controller is not None and card.controller != controller:
                continue
            tl = ""
            if card.annotations.get("type_line"):
                tl = str(card.annotations["type_line"])
            elif card.oracle_id:
                rec = self._engine.card_db.by_oracle_id(card.oracle_id)
                if rec is not None and rec.type_line:
                    tl = str(rec.type_line)
            types = tuple(t.casefold() for t in tl.split("—")[0].split())
            rows.append(
                SimpleNamespace(
                    ref=card.ref,
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    owner=card.owner,
                    controller=card.controller,
                    zone=card.zone,
                    phased_out=card.phased_out,
                    type_line=tl,
                    types=types,
                )
            )
        return rows


def _make_context(engine: CommanderEngine, actor: str) -> SimpleNamespace:
    return SimpleNamespace(actor=actor, query=_SimpleQuery(engine))


def _make_continuation(effect) -> SimpleNamespace:
    return SimpleNamespace(effect=effect)


def _run_effects_queue(
    engine: CommanderEngine,
    registry,
    item: StackItem,
    raw_effect: dict,
    responses: list[dict] | None = None,
) -> tuple[list[SemanticChoiceRequest], list[dict]]:
    """Drive a choice handler through auto-continues and scripted responses."""
    queue = [raw_effect]
    resp_iter = iter(responses or [])
    requests: list[SemanticChoiceRequest] = []
    results: list[dict] = []
    while queue:
        current = queue.pop(0)
        handler = registry.handler_for_operation(current["op"])
        assert handler is not None, f"No handler for {current['op']}"
        _, bound = item, bind_p2_b3_42_effect(engine, item, current)
        assert bound is not None
        prep = handler.prepare(bound, _make_context(engine, item.controller))
        for intent in prep.preparation_intents:
            _, detail = execute_p2_b3_42_intent(engine, intent)
            if isinstance(detail, dict):
                results.append(detail)
        if prep.request is None:
            assert isinstance(prep.auto_continue, AutoContinue)
            if prep.auto_continue.prepend_effects:
                queue = [dict(e) for e in prep.auto_continue.prepend_effects] + queue
            continue
        requests.append(prep.request)
        reply = next(resp_iter)
        comp = handler.complete(
            _make_continuation(prep.continuation_effect),
            reply,
            _make_context(engine, item.controller).query,
        )
        for intent in comp.intents:
            _, detail = execute_p2_b3_42_intent(engine, intent)
            if isinstance(detail, dict):
                results.append(detail)
        if comp.prepend_effects:
            queue = [dict(e) for e in comp.prepend_effects] + queue
    return requests, results


class TestP2Sb102(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = default_semantic_choice_registry()

    def test_wire_spec_and_handlers_registered_p2_sb_102(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("(", node["match"].get("exact_material", ""))

        loaded = load_p2_wire_spec_handlers()
        loaded_names = {name for h in loaded for name in h.face_names}
        self.assertIn("Bess, Soul Nourisher", loaded_names)
        self.assertIn("Change of Plans", loaded_names)

        for op in P2_B3_42_OPS:
            self.assertIsNotNone(self.registry.handler_for_operation(op))

    def test_bess_etb_single_and_batch_dedup_p2_sb_102(self) -> None:
        engine = _build_engine(self.db)
        bess = _add_card(
            engine,
            ref="bess",
            oracle_id=BESS_ORACLE_ID,
            printed_name=BESS_NAME,
            owner="A",
        )
        t1 = _add_token_creature(engine, ref="c1", owner="A", power=1, toughness=1)
        t2 = _add_token_creature(
            engine,
            ref="c2",
            owner="A",
            power=1,
            toughness=1,
            counters={"+1/+1": 1},  # effective 2/2, base still 1/1!
        )
        big = _add_token_creature(engine, ref="big", owner="A", power=2, toughness=2)
        opp = _add_token_creature(engine, ref="opp", owner="B", power=1, toughness=1)

        self.assertTrue(is_base_1_1_creature(engine, t1))
        self.assertTrue(is_base_1_1_creature(engine, t2))
        self.assertFalse(is_base_1_1_creature(engine, big))

        # Simultaneous batch of two base 1/1 creatures -> ONE counter
        item_batch = StackItem(
            stack_id="s1",
            ref="S1",
            kind="triggered_ability",
            controller="A",
            label="Bess ETB",
            source_object_id=bess.object_id,
            context={
                "source_logical_object_id": bess.logical_object_id,
                "event_context": {"cards": [t1.ref, t2.ref], "batch_key": "batch-1"},
            },
        )
        _run_effects_queue(
            engine,
            self.registry,
            item_batch,
            {"op": BESS_ETB_OP, "p2_b3_42_version": 1, "player": "$controller"},
        )
        self.assertEqual(bess.counters.get("+1/+1", 0), 1)

        # Duplicate batch_key -> NO extra counter
        _run_effects_queue(
            engine,
            self.registry,
            item_batch,
            {"op": BESS_ETB_OP, "p2_b3_42_version": 1, "player": "$controller"},
        )
        self.assertEqual(bess.counters.get("+1/+1", 0), 1)

        # Self, 2/2, and opponent 1/1 do NOT trigger Bess
        for ref, bk in ((bess.ref, "b-self"), (big.ref, "b-big"), (opp.ref, "b-opp")):
            item = StackItem(
                stack_id=f"s-{bk}",
                ref=f"S-{bk}",
                kind="triggered_ability",
                controller="A",
                label="Bess ETB",
                source_object_id=bess.object_id,
                context={
                    "source_logical_object_id": bess.logical_object_id,
                    "event_context": {"card": ref, "batch_key": bk},
                },
            )
            _run_effects_queue(
                engine,
                self.registry,
                item,
                {"op": BESS_ETB_OP, "p2_b3_42_version": 1, "player": "$controller"},
            )
        self.assertEqual(bess.counters.get("+1/+1", 0), 1)

        # Check event logged
        self.assertTrue(any(e.code == BESS_ETB_EVENT for e in engine.state.events))

    def test_bess_attack_pumps_other_base_1_1_only_p2_sb_102(self) -> None:
        engine = _build_engine(self.db)
        bess = _add_card(
            engine,
            ref="bess",
            oracle_id=BESS_ORACLE_ID,
            printed_name=BESS_NAME,
            owner="A",
            counters={"+1/+1": 3},
        )
        c1 = _add_token_creature(engine, ref="c1", owner="A", power=1, toughness=1)
        c2 = _add_token_creature(
            engine,
            ref="c2",
            owner="A",
            power=1,
            toughness=1,
            counters={"+1/+1": 1},
        )
        big = _add_token_creature(engine, ref="big", owner="A", power=2, toughness=2)
        opp = _add_token_creature(engine, ref="opp", owner="B", power=1, toughness=1)

        item = StackItem(
            stack_id="s-atk",
            ref="S-atk",
            kind="triggered_ability",
            controller="A",
            label="Bess attacks",
            source_object_id=bess.object_id,
            context={"source_logical_object_id": bess.logical_object_id},
        )
        _run_effects_queue(
            engine,
            self.registry,
            item,
            {"op": BESS_ATTACK_OP, "p2_b3_42_version": 1, "player": "$controller"},
        )

        self.assertEqual(engine._numeric_stat(c1.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(c1.object_id, "toughness"), 4)
        # c2 had base 1/1 + one +1/+1 counter + +3/+3 = 5/5
        self.assertEqual(engine._numeric_stat(c2.object_id, "power"), 5)
        self.assertEqual(engine._numeric_stat(c2.object_id, "toughness"), 5)
        # Bess herself only has her 3 counters -> 4/4 (not 7/7)
        self.assertEqual(engine._numeric_stat(bess.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bess.object_id, "toughness"), 4)
        # Big (base 2/2) and opponent 1/1 unaffected
        self.assertEqual(engine._numeric_stat(big.object_id, "power"), 2)
        self.assertEqual(engine._numeric_stat(opp.object_id, "power"), 1)
        self.assertTrue(any(e.code == BESS_ATTACK_EVENT for e in engine.state.events))

    def test_change_of_plans_connive_and_partial_phase_out_p2_sb_102(self) -> None:
        engine = _build_engine(self.db)
        c1 = _add_token_creature(engine, ref="c1", owner="A", power=1, toughness=1)
        c2 = _add_token_creature(engine, ref="c2", owner="A", power=2, toughness=2)

        plains_rec = self.db.lookup("Plains")
        isamaru_rec = self.db.lookup("Isamaru, Hound of Konda")
        nonland_hand = _add_card(
            engine,
            ref="h_spell",
            oracle_id=isamaru_rec.oracle_id,
            printed_name=isamaru_rec.name,
            owner="A",
            zone="hand",
        )
        land_hand = _add_card(
            engine,
            ref="h_land",
            oracle_id=plains_rec.oracle_id,
            printed_name=plains_rec.name,
            owner="A",
            zone="hand",
        )
        # Put two known cards on top of A's library
        lib_before = len(engine.state.players["A"].zones["library"])

        item = StackItem(
            stack_id="s-cop",
            ref="S-cop",
            kind="spell_ability",
            controller="A",
            label=CHANGE_OF_PLANS_NAME,
            targets=[c1.ref, c2.ref],
            context={"x_value": 2},
        )
        requests, results = _run_effects_queue(
            engine,
            self.registry,
            item,
            {"op": CHANGE_OF_PLANS_OP, "p2_b3_42_version": 1, "player": "$controller"},
            responses=[
                {"discard": [nonland_hand.ref]},  # c1 discards nonland -> +1/+1 counter
                {"discard": [land_hand.ref]},     # c2 discards land -> no counter
                {"phase_out": [c1.ref]},          # phase out only c1
            ],
        )

        # 2 private discard prompts + 1 phase_out prompt
        self.assertEqual(len(requests), 3)
        self.assertEqual(requests[0].choice.visibility, "actor_private")
        self.assertEqual(requests[1].choice.visibility, "actor_private")
        self.assertEqual(requests[2].choice.field_name, "phase_out")
        self.assertEqual(requests[2].choice.minimum, 0)
        self.assertEqual(requests[2].choice.maximum, 2)
        self.assertTrue(requests[2].choice.optional)

        # 2 cards drawn
        self.assertEqual(len(engine.state.players["A"].zones["library"]), lib_before - 2)
        # Discarded cards in graveyard
        self.assertEqual(nonland_hand.zone, "graveyard")
        self.assertEqual(land_hand.zone, "graveyard")
        # Counters: c1 got +1/+1, c2 did not
        self.assertEqual(c1.counters.get("+1/+1", 0), 1)
        self.assertEqual(c2.counters.get("+1/+1", 0), 0)
        # Phasing: c1 phased out with return_seat A, c2 still phased in
        self.assertTrue(c1.phased_out)
        self.assertIsNotNone(c1.phasing_record)
        self.assertEqual(c1.phasing_record.return_seat, "A")
        self.assertFalse(c2.phased_out)
        # Events logged
        self.assertTrue(any(e.code == CHANGE_OF_PLANS_CONNIVE_EVENT for e in engine.state.events))
        self.assertTrue(any(e.code == CHANGE_OF_PLANS_EVENT for e in engine.state.events))

    def test_change_of_plans_x_zero_and_illegal_target_p2_sb_102(self) -> None:
        engine = _build_engine(self.db)
        # X = 0 -> auto-continue with no prompts
        item_zero = StackItem(
            stack_id="s-cop-0",
            ref="S-cop-0",
            kind="spell_ability",
            controller="A",
            label=CHANGE_OF_PLANS_NAME,
            targets=[],
            context={"x_value": 0},
        )
        requests, _ = _run_effects_queue(
            engine,
            self.registry,
            item_zero,
            {"op": CHANGE_OF_PLANS_OP, "p2_b3_42_version": 1, "player": "$controller"},
        )
        self.assertEqual(requests, [])

        # Invalid phase_out selection raises SemanticChoiceError
        handler = self.registry.handler_for_operation(CHANGE_OF_PLANS_OP)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _make_continuation(
                    {
                        "op": CHANGE_OF_PLANS_OP,
                        "p2_b3_42_version": 1,
                        "_actor": "A",
                        "_phase": "phase_out",
                        "_phase_out_candidates": ("c1",),
                        "_legal_refs": ("c1",),
                    }
                ),
                {"phase_out": ["not_a_target"]},
                _make_context(engine, "A").query,
            )


if __name__ == "__main__":
    unittest.main()
