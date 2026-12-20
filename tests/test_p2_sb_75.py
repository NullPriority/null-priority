"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-sb-75`` (``p2-b3-15``).

Covers 2 cards:
1. Gilraen, Dúnedain Protector (``27e83bae-0ffe-4cc7-a6c0-cbca25f2ba4e``, LTC)
   - ``{2}, {T}: Exile another target creature you control. You may return that
     card to the battlefield under its owner's control. If you don't, at the
     beginning of the next end step, return that card to the battlefield under
     its owner's control with a vigilance counter and a lifelink counter on it.``
2. Hithlain Rope (``76dfa5c2-1ea6-4f89-9903-26998636845e``, LTC)
   - ``This artifact can't be sacrificed.``
   - ``{1}, {T}: Search your library for a basic land card, put it onto the
     battlefield tapped, then shuffle. The player to your right gains control of
     this artifact.``
   - ``{2}, {T}: Draw a card. The player to your right gains control of this
     artifact.``
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.sacrifice_prohibition_model import sacrifice_is_prohibited
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError, SemanticChoiceRequest
from quorune.semantic_runtime.p2_b3_15_runtime import (
    GILRAEN_BLINK_OP,
    GILRAEN_CAPABILITY,
    GILRAEN_DELAYED_RETURN_OP,
    GILRAEN_NAME,
    GILRAEN_ORACLE_ID,
    HITHLAIN_ROPE_DRAW_CAPABILITY,
    HITHLAIN_ROPE_DRAW_OP,
    HITHLAIN_ROPE_NAME,
    HITHLAIN_ROPE_ORACLE_ID,
    HITHLAIN_ROPE_RAMP_CAPABILITY,
    HITHLAIN_ROPE_RAMP_OP,
    HITHLAIN_ROPE_STATIC_CAPABILITY,
    P2_B3_15_OPS,
    bind_p2_b3_15_effect,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.zone_trigger_events import ZoneTransitionKind
from quorune.zone_transition_model import sacrifice_transition_is_prohibited

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_15.json"
_TARGET_ORACLE_IDS = (GILRAEN_ORACLE_ID, HITHLAIN_ROPE_ORACLE_ID)


def _cloned_registry_with_sb75_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        GILRAEN_CAPABILITY,
        HITHLAIN_ROPE_STATIC_CAPABILITY,
        HITHLAIN_ROPE_RAMP_CAPABILITY,
        HITHLAIN_ROPE_DRAW_CAPABILITY,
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


def _is_sb75_program(prog: SemanticProgram) -> bool:
    return any(hasattr(e, "get") and e.get("op") in P2_B3_15_OPS for e in (prog.effects or ()))


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    seed: int = 7501,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB75 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb75_trusted()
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
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb75_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
        semantics=sem,
    )


def _put_card_on_battlefield(
    engine: CommanderEngine,
    *,
    object_id: str,
    oracle_id: str,
    name: str,
    owner: str,
    controller: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        is_token=is_token,
        is_card_object=not is_token,
        known_to=list(engine.state.turn_order),
        revealed_to=list(engine.state.turn_order),
    )
    engine.state.cards[object_id] = card
    engine.state.players[ctrl].zones["battlefield"].append(object_id)
    return card


def _put_card_in_library(
    engine: CommanderEngine,
    *,
    object_id: str,
    oracle_id: str,
    name: str,
    owner: str,
    top: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone="library",
        is_token=False,
        is_card_object=True,
        known_to=[],
        revealed_to=[],
    )
    engine.state.cards[object_id] = card
    lib = engine.state.players[owner].zones["library"]
    if top:
        lib.insert(0, object_id)
    else:
        lib.append(object_id)
    return card


def _run_choice_op(
    engine: CommanderEngine,
    *,
    item: StackItem,
    raw_effect: dict,
    response: dict | None = None,
):
    from types import SimpleNamespace

    bound = bind_p2_b3_15_effect(engine, item, raw_effect)
    assert bound is not None
    reg = default_semantic_choice_registry()
    handler = reg.handler_for_operation(str(bound["op"]))
    assert handler is not None
    query = engine._semantic_choice_query(item.controller)
    ctx = SimpleNamespace(actor=item.controller, query=query, stack_ref=item.ref)
    prep = handler.prepare(bound, ctx)
    if prep.auto_continue is not None:
        intents = prep.preparation_intents
    else:
        assert prep.request is not None
        cont = SimpleNamespace(effect=prep.continuation_effect, stack_ref=item.ref)
        completion = handler.complete(cont, response or {}, query)
        intents = (*prep.preparation_intents, *completion.intents)
    results = []
    for intent in intents:
        results.append(engine.execute_semantic_intent(intent))
    return prep, results


class P2Sb75WireAndFragmentTests(unittest.TestCase):
    def test_wire_spec_and_registry_registration_p2_sb_75(self) -> None:
        spec = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        names = {h["card_name"] for h in spec["handlers"]}
        self.assertEqual(names, {GILRAEN_NAME, HITHLAIN_ROPE_NAME})
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        reg = default_semantic_choice_registry()
        for op in P2_B3_15_OPS:
            self.assertIsNotNone(reg.handler_for_operation(op))
            self.assertIsNotNone(reg.describe(op))


class P2Sb75GilraenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_gilraen_return_now_clears_counters_and_returns_under_owner_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7511)
        gilraen = _put_card_on_battlefield(
            engine,
            object_id="obj-gilraen",
            oracle_id=GILRAEN_ORACLE_ID,
            name=GILRAEN_NAME,
            owner="A",
        )
        ally_rec = self.db.by_name("Isamaru, Hound of Konda")
        ally = _put_card_on_battlefield(
            engine,
            object_id="obj-ally",
            oracle_id=ally_rec.oracle_id,
            name=ally_rec.name,
            owner="A",
        )
        ally.counters["+1/+1"] = 2
        old_logical = ally.logical_object_id

        item = StackItem(
            stack_id="stk-gilraen-now",
            ref="stk-gilraen-now",
            kind="activated_ability",
            controller="A",
            label=GILRAEN_NAME,
            source_object_id=gilraen.object_id,
            targets=[ally.ref],
        )
        prep, _ = _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": GILRAEN_BLINK_OP, "p2_b3_15_version": 1},
            response={"choice": "return_now"},
        )
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        after = engine.state.cards[ally.object_id]
        self.assertEqual(after.zone, "battlefield")
        self.assertEqual(after.controller, "A")
        self.assertNotEqual(after.logical_object_id, old_logical)
        self.assertEqual(after.counters.get("+1/+1", 0), 0)
        self.assertEqual(after.counters.get("vigilance", 0), 0)
        self.assertEqual(after.counters.get("lifelink", 0), 0)
        self.assertEqual(len(engine.state.delayed_triggers), 0)

    def test_gilraen_delayed_return_adds_vigilance_and_lifelink_counters_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7512)
        gilraen = _put_card_on_battlefield(
            engine,
            object_id="obj-gilraen",
            oracle_id=GILRAEN_ORACLE_ID,
            name=GILRAEN_NAME,
            owner="A",
        )
        ally_rec = self.db.by_name("Isamaru, Hound of Konda")
        ally = _put_card_on_battlefield(
            engine,
            object_id="obj-ally",
            oracle_id=ally_rec.oracle_id,
            name=ally_rec.name,
            owner="A",
        )
        item = StackItem(
            stack_id="stk-gilraen-delay",
            ref="stk-gilraen-delay",
            kind="activated_ability",
            controller="A",
            label=GILRAEN_NAME,
            source_object_id=gilraen.object_id,
            targets=[ally.ref],
        )
        _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": GILRAEN_BLINK_OP, "p2_b3_15_version": 1},
            response={"choice": "return_at_end_step"},
        )
        self.assertEqual(engine.state.cards[ally.object_id].zone, "exile")
        self.assertEqual(len(engine.state.delayed_triggers), 1)
        trig = engine.state.delayed_triggers[0]
        self.assertEqual(trig.event_kind, "step.begin")
        self.assertEqual(trig.condition.get("step"), "end_step")
        self.assertTrue(trig.once)

        dyn_effect = trig.stack_template["context"]["dynamic_effects"][0]
        self.assertEqual(dyn_effect["op"], GILRAEN_DELAYED_RETURN_OP)
        trig_item = StackItem(
            stack_id="stk-gilraen-trig",
            ref="stk-gilraen-trig",
            kind="triggered_ability",
            controller="A",
            label="Gilraen delayed return",
            source_object_id=gilraen.object_id,
            card_object_id=None,
        )
        _run_choice_op(engine, item=trig_item, raw_effect=dict(dyn_effect))

        returned = engine.state.cards[ally.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertEqual(returned.counters.get("vigilance"), 1)
        self.assertEqual(returned.counters.get("lifelink"), 1)

    def test_gilraen_exiling_token_ceases_to_exist_no_return_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7513)
        gilraen = _put_card_on_battlefield(
            engine,
            object_id="obj-gilraen",
            oracle_id=GILRAEN_ORACLE_ID,
            name=GILRAEN_NAME,
            owner="A",
        )
        ally_rec = self.db.by_name("Isamaru, Hound of Konda")
        tok = _put_card_on_battlefield(
            engine,
            object_id="obj-token",
            oracle_id=ally_rec.oracle_id,
            name="Soldier Token",
            owner="A",
            is_token=True,
        )
        item = StackItem(
            stack_id="stk-gilraen-tok",
            ref="stk-gilraen-tok",
            kind="activated_ability",
            controller="A",
            label=GILRAEN_NAME,
            source_object_id=gilraen.object_id,
            targets=[tok.ref],
        )
        prep, _ = _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": GILRAEN_BLINK_OP, "p2_b3_15_version": 1},
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertNotIn(tok.object_id, engine.state.players["A"].zones["battlefield"])
        self.assertEqual(len(engine.state.delayed_triggers), 0)

    def test_gilraen_returns_borrowed_creature_under_owners_control_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7514)
        gilraen = _put_card_on_battlefield(
            engine,
            object_id="obj-gilraen",
            oracle_id=GILRAEN_ORACLE_ID,
            name=GILRAEN_NAME,
            owner="A",
        )
        ally_rec = self.db.by_name("Isamaru, Hound of Konda")
        borrowed = _put_card_on_battlefield(
            engine,
            object_id="obj-borrowed",
            oracle_id=ally_rec.oracle_id,
            name=ally_rec.name,
            owner="B",
            controller="A",
        )
        item = StackItem(
            stack_id="stk-gilraen-owner",
            ref="stk-gilraen-owner",
            kind="activated_ability",
            controller="A",
            label=GILRAEN_NAME,
            source_object_id=gilraen.object_id,
            targets=[borrowed.ref],
        )
        _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": GILRAEN_BLINK_OP, "p2_b3_15_version": 1},
            response={"choice": "return_now"},
        )
        after = engine.state.cards[borrowed.object_id]
        self.assertEqual(after.zone, "battlefield")
        self.assertEqual(after.controller, "B")


class P2Sb75HithlainRopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_hithlain_rope_cannot_be_sacrificed_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7521)
        rope = _put_card_on_battlefield(
            engine,
            object_id="obj-rope",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        self.assertTrue(sacrifice_is_prohibited(engine.state, rope))
        self.assertTrue(
            sacrifice_transition_is_prohibited(
                engine.state, rope, ZoneTransitionKind.SACRIFICE
            )
        )
        # Ordinary card is not prohibited.
        other_rec = self.db.by_name("Plains")
        plains = _put_card_on_battlefield(
            engine,
            object_id="obj-plains-bf",
            oracle_id=other_rec.oracle_id,
            name=other_rec.name,
            owner="A",
        )
        self.assertFalse(sacrifice_is_prohibited(engine.state, plains))

    def test_hithlain_rope_sacrifice_allowed_when_phased_or_ability_lost_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7522)
        rope = _put_card_on_battlefield(
            engine,
            object_id="obj-rope",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        rope.phased_out = True
        self.assertFalse(sacrifice_is_prohibited(engine.state, rope))
        rope.phased_out = False
        rope.annotations["loses_all_abilities"] = True
        self.assertFalse(sacrifice_is_prohibited(engine.state, rope))

    def test_hithlain_rope_search_basic_land_tapped_and_passes_right_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7523)
        rope = _put_card_on_battlefield(
            engine,
            object_id="obj-rope",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        plains_rec = self.db.by_name("Plains")
        basic = _put_card_in_library(
            engine,
            object_id="obj-basic-plains",
            oracle_id=plains_rec.oracle_id,
            name=plains_rec.name,
            owner="A",
        )
        item = StackItem(
            stack_id="stk-rope-ramp",
            ref="stk-rope-ramp",
            kind="activated_ability",
            controller="A",
            label=HITHLAIN_ROPE_NAME,
            source_object_id=rope.object_id,
        )
        prep, _ = _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": HITHLAIN_ROPE_RAMP_OP, "p2_b3_15_version": 1},
            response={"cards": [basic.ref]},
        )
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        moved = engine.state.cards[basic.object_id]
        self.assertEqual(moved.zone, "battlefield")
        self.assertTrue(moved.tapped)
        # In 4-player turn order (A, B, C, D), player to A's right is D.
        self.assertEqual(engine.state.cards[rope.object_id].controller, "D")

    def test_hithlain_rope_search_decline_still_shuffles_and_passes_right_p2_sb_75(self) -> None:
        engine = _build_engine(self.db, seed=7524)
        rope = _put_card_on_battlefield(
            engine,
            object_id="obj-rope",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        item = StackItem(
            stack_id="stk-rope-decline",
            ref="stk-rope-decline",
            kind="activated_ability",
            controller="A",
            label=HITHLAIN_ROPE_NAME,
            source_object_id=rope.object_id,
        )
        _run_choice_op(
            engine,
            item=item,
            raw_effect={"op": HITHLAIN_ROPE_RAMP_OP, "p2_b3_15_version": 1},
            response={"cards": []},
        )
        self.assertEqual(engine.state.cards[rope.object_id].controller, "D")

    def test_hithlain_rope_draw_and_passes_right_2p_and_4p_p2_sb_75(self) -> None:
        # 4-player: A -> D
        engine4 = _build_engine(self.db, seats=("A", "B", "C", "D"), seed=7525)
        rope4 = _put_card_on_battlefield(
            engine4,
            object_id="obj-rope-4",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        hand_before = len(engine4.state.players["A"].zones["hand"])
        item4 = StackItem(
            stack_id="stk-rope-draw-4",
            ref="stk-rope-draw-4",
            kind="activated_ability",
            controller="A",
            label=HITHLAIN_ROPE_NAME,
            source_object_id=rope4.object_id,
        )
        _run_choice_op(
            engine4,
            item=item4,
            raw_effect={"op": HITHLAIN_ROPE_DRAW_OP, "p2_b3_15_version": 1},
        )
        self.assertEqual(len(engine4.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(engine4.state.cards[rope4.object_id].controller, "D")
        # Hidden info: opponent B packet exposes hand_n only, not A's hand contents.
        pkt_b = StateProjector(engine4.card_db, engine4.state).packet("pilot:B", ProjectionCursor())
        self.assertEqual(pkt_b["state"]["players"]["A"]["hand_n"], hand_before + 1)

        # 2-player (ruling 37541): A -> B
        engine2 = _build_engine(self.db, seats=("A", "B"), seed=7526)
        rope2 = _put_card_on_battlefield(
            engine2,
            object_id="obj-rope-2",
            oracle_id=HITHLAIN_ROPE_ORACLE_ID,
            name=HITHLAIN_ROPE_NAME,
            owner="A",
        )
        item2 = StackItem(
            stack_id="stk-rope-draw-2",
            ref="stk-rope-draw-2",
            kind="activated_ability",
            controller="A",
            label=HITHLAIN_ROPE_NAME,
            source_object_id=rope2.object_id,
        )
        _run_choice_op(
            engine2,
            item=item2,
            raw_effect={"op": HITHLAIN_ROPE_DRAW_OP, "p2_b3_15_version": 1},
        )
        self.assertEqual(engine2.state.cards[rope2.object_id].controller, "B")
