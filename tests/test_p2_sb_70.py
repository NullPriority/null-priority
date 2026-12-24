"""Stage B live CommanderEngine E2E tests for P2 ``p2-sb-70`` (``p2-b3-10``).

Cards covered:
1. Hatchery Sliver (``6227fb65-d7ef-4bc6-a076-9aa10941632c``)
   - Printed ``Replicate {1}{G}`` on a permanent (Sliver creature) spell.
   - Each Hatchery Sliver you control grants replicate to each Sliver spell you cast,
     with replicate cost equal to its mana cost. Copies of permanent spells become tokens.
2. Repeated Reverberation (``9a664735-6e38-407f-9d2f-a6d279cd6309``)
   - Schedules a one-shot end-of-turn ``DelayedTrigger`` in ``engine.state.delayed_triggers``.
   - Triggers on next instant spell cast, sorcery spell cast, or loyalty ability activated
     this turn; copies that spell or ability twice with optional retargeting.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, DelayedTrigger, GameConfig, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.mana_casting_hatchery_repeated_runtime import (
    HATCHERY_SLIVER_GRANT_OP,
    HATCHERY_SLIVER_NAME,
    HATCHERY_SLIVER_ORACLE_ID,
    HATCHERY_SLIVER_REPLICATE_OP,
    P2_B3_10_OPS,
    REPEATED_REVERBERATION_COPY_OP,
    REPEATED_REVERBERATION_DELAYED_EVENT,
    REPEATED_REVERBERATION_NAME,
    REPEATED_REVERBERATION_ORACLE_ID,
    REPEATED_REVERBERATION_SCHEDULE_OP,
    REPEATED_REVERBERATION_SEMANTIC_KEY,
    REPEATED_REVERBERATION_SNAPSHOT_CONTEXT,
    RepeatedReverberationCopyIntent,
    RepeatedReverberationScheduleIntent,
    bind_repeated_reverberation_copy_effect,
    bind_repeated_reverberation_schedule_effect,
    execute_repeated_reverberation_copy_intent,
    execute_repeated_reverberation_schedule_intent,
    hatchery_sliver_granted_replicate_specs,
    hatchery_sliver_printed_replicate_spec,
    hatchery_sliver_replicate_specs,
    repeated_reverberation_cast_trigger_items,
    repeated_reverberation_loyalty_trigger_items,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_10.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_70.json"
_TARGET_ORACLE_IDS = (
    HATCHERY_SLIVER_ORACLE_ID,
    REPEATED_REVERBERATION_ORACLE_ID,
)


def _make_engine_p2_sb_70(card_db: CardDatabase, seed: int = 7001) -> tuple[CommanderEngine, SemanticRegistry]:
    deck = DeckDefinition(
        "P2 SB70 Test",
        [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 40),
        ],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck}
    default_reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [card_db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        card_db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )
    engine = CommanderEngine.create(
        card_db,
        decks,
        first_player="A",
        config=GameConfig(seed=seed),
        semantics=sem,
    )
    return engine, sem


def _add_card_p2_sb_70(
    engine: CommanderEngine,
    *,
    owner: str,
    controller: str | None = None,
    name: str,
    zone: str = "battlefield",
    object_id: str | None = None,
    ref: str | None = None,
) -> CardInstance:
    ctrl = controller or owner
    rec = engine.card_db.lookup(name)
    oid = object_id or f"obj_{engine._next_ref('C')}"
    cref = ref or engine._next_ref("C")
    inst = CardInstance(
        object_id=oid,
        ref=cref,
        oracle_id=rec.oracle_id if rec is not None else name,
        printed_name=name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        known_to=[owner],
        revealed_to=[],
    )
    engine.state.cards[oid] = inst
    if zone in engine.state.players[owner].zones and oid not in engine.state.players[owner].zones[zone]:
        engine.state.players[owner].zones[zone].append(oid)
    return inst


class _FakeCastEvent:
    def __init__(self, controller: str, types: tuple[str, ...]) -> None:
        self.controller = controller
        self.types = types


class _FakeAbility:
    def __init__(self, loyalty_ability: bool) -> None:
        self.loyalty_ability = loyalty_ability


class TestP2Sb70(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_70_wire_spec_and_generated_programs(self) -> None:
        raw_spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        for h in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        handlers = load_p2_wire_spec_handlers()
        by_face = {next(iter(h.face_names)): h for h in handlers}
        self.assertIn(HATCHERY_SLIVER_NAME, by_face)
        self.assertIn(REPEATED_REVERBERATION_NAME, by_face)

        hs_rec = self.card_db.lookup(HATCHERY_SLIVER_NAME)
        rr_rec = self.card_db.lookup(REPEATED_REVERBERATION_NAME)
        self.assertEqual(hs_rec.oracle_id, HATCHERY_SLIVER_ORACLE_ID)
        self.assertEqual(rr_rec.oracle_id, REPEATED_REVERBERATION_ORACLE_ID)

        _, sem = _make_engine_p2_sb_70(self.card_db)
        ops_found = set()
        for oid in _TARGET_ORACLE_IDS:
            progs = list(sem.programs_for_oracle(oid))
            for p in progs:
                for e in (p.effects or ()):
                    if hasattr(e, "get") and e.get("op") in P2_B3_10_OPS:
                        ops_found.add(e.get("op"))
        self.assertIn(HATCHERY_SLIVER_REPLICATE_OP, ops_found)
        self.assertIn(REPEATED_REVERBERATION_SCHEDULE_OP, ops_found)

    def test_p2_sb_70_handlers_and_choice_registry(self) -> None:
        handler_reg = default_semantic_handler_registry()
        for op in (
            HATCHERY_SLIVER_REPLICATE_OP,
            HATCHERY_SLIVER_GRANT_OP,
            REPEATED_REVERBERATION_SCHEDULE_OP,
        ):
            desc = handler_reg.describe(op)
            self.assertIsNotNone(desc)
            self.assertTrue(desc["family"])
            self.assertTrue(desc["handler_id"])
            self.assertTrue(desc["capability_dependencies"])

        choice_reg = default_semantic_choice_registry()
        ch = choice_reg.handler_for_operation(REPEATED_REVERBERATION_COPY_OP)
        self.assertIsNotNone(ch)
        self.assertEqual(ch.operation, REPEATED_REVERBERATION_COPY_OP)

        if _FRAGMENT_PATH.is_file():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(len(frag["capabilities"]), 3)
            cap_reg = load_default_capability_registry()
            for cap in frag["capabilities"]:
                for dep in cap["runtime_deps"]:
                    self.assertIsNotNone(cap_reg.capability(dep), f"Missing dep {dep}")

    def test_p2_sb_70_hatchery_sliver_printed_and_granted_replicate_specs(self) -> None:
        engine, _ = _make_engine_p2_sb_70(self.card_db)

        # Printed Replicate {1}{G} on Hatchery Sliver in hand
        hs_hand = _add_card_p2_sb_70(engine, owner="A", name=HATCHERY_SLIVER_NAME, zone="hand")
        printed = hatchery_sliver_printed_replicate_spec(engine, hs_hand)
        self.assertIsNotNone(printed)
        self.assertEqual(dict(printed.requirements)["GENERIC"], 1)
        self.assertEqual(dict(printed.requirements)["G"], 1)

        # No Hatchery Sliver on battlefield -> no granted replicate
        sliver_in_hand = _add_card_p2_sb_70(engine, owner="A", name="Muscle Sliver", zone="hand")
        if self.card_db.lookup("Muscle Sliver") is None:
            sliver_in_hand = hs_hand
        self.assertEqual(hatchery_sliver_granted_replicate_specs(engine, sliver_in_hand, seat="A"), ())

        # Put one Hatchery Sliver under A's control -> grants 1 instance
        _add_card_p2_sb_70(engine, owner="A", name=HATCHERY_SLIVER_NAME, zone="battlefield")
        granted_1 = hatchery_sliver_granted_replicate_specs(engine, hs_hand, seat="A")
        self.assertEqual(len(granted_1), 1)
        self.assertEqual(dict(granted_1[0].requirements)["GENERIC"], 1)
        self.assertEqual(dict(granted_1[0].requirements)["G"], 1)

        # Put a second Hatchery Sliver under A's control -> grants 2 independent instances
        _add_card_p2_sb_70(engine, owner="A", name=HATCHERY_SLIVER_NAME, zone="battlefield")
        combined = hatchery_sliver_replicate_specs(engine, hs_hand, seat="A")
        self.assertEqual(len(combined), 3)  # 1 printed + 2 granted

        # Opponent B's Hatchery Sliver does NOT grant to A
        _add_card_p2_sb_70(engine, owner="B", name=HATCHERY_SLIVER_NAME, zone="battlefield")
        self.assertEqual(len(hatchery_sliver_granted_replicate_specs(engine, hs_hand, seat="A")), 2)

        # Non-Sliver spell receives NO granted replicate
        non_sliver = _add_card_p2_sb_70(engine, owner="A", name="Lightning Bolt", zone="hand")
        self.assertEqual(hatchery_sliver_granted_replicate_specs(engine, non_sliver, seat="A"), ())

        # Verify StateProjector packet shape sanity
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("players", pkt["state"])
        self.assertIn("A", pkt["state"]["players"])
        self.assertIn("hand_n", pkt["state"]["players"]["B"])

    def test_p2_sb_70_repeated_reverberation_schedule_trigger_and_copy_twice(self) -> None:
        engine, _ = _make_engine_p2_sb_70(self.card_db)

        rr_card = _add_card_p2_sb_70(engine, owner="A", name=REPEATED_REVERBERATION_NAME, zone="stack")
        rr_ref = engine._next_ref("S")
        rr_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", rr_ref),
            ref=rr_ref,
            kind="spell",
            controller="A",
            label=REPEATED_REVERBERATION_NAME,
            card_object_id=rr_card.object_id,
            visibility=list(engine.seats),
            context={"currently_resolving": True},
        )
        engine.state.stack.append(rr_item)

        bound = bind_repeated_reverberation_schedule_effect(
            engine,
            rr_item,
            {"op": REPEATED_REVERBERATION_SCHEDULE_OP, "p2_b3_10_version": 1, "copy_count": 2},
        )
        dt_ref = execute_repeated_reverberation_schedule_intent(
            engine,
            RepeatedReverberationScheduleIntent(
                actor=bound["_actor"],
                stack_ref=bound["_stack_ref"],
                source_object_id=bound["_source_object_id"],
                source_logical_object_id=bound["_source_logical_object_id"],
                copy_count=2,
            ),
        )
        self.assertTrue(dt_ref.startswith("DT"))
        self.assertEqual(len(engine.state.delayed_triggers), 1)
        dt = engine.state.delayed_triggers[0]
        self.assertIsInstance(dt, DelayedTrigger)
        self.assertTrue(dt.active)
        self.assertEqual(dt.event_kind, REPEATED_REVERBERATION_DELAYED_EVENT)
        self.assertEqual(dt.expires_turn_sequence, engine.state.turn_sequence)

        # Creature spell does NOT trigger or consume the delayed trigger
        creature_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_CR"),
            ref="S_CR",
            kind="spell",
            controller="A",
            label="Isamaru, Hound of Konda",
            card_object_id=None,
            visibility=list(engine.seats),
        )
        self.assertEqual(
            repeated_reverberation_cast_trigger_items(engine, _FakeCastEvent("A", ("Creature",)), spell_item=creature_item),
            [],
        )
        self.assertTrue(dt.active)

        # Instant spell cast consumes the delayed trigger and emits a trigger item
        bolt_card = _add_card_p2_sb_70(engine, owner="A", name="Lightning Bolt", zone="stack")
        bolt_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_BOLT"),
            ref="S_BOLT",
            kind="spell",
            controller="A",
            label="Lightning Bolt",
            card_object_id=bolt_card.object_id,
            targets=["B"],
            visibility=list(engine.seats),
        )
        engine.state.stack.append(bolt_item)
        triggers = repeated_reverberation_cast_trigger_items(
            engine, _FakeCastEvent("A", ("Instant",)), spell_item=bolt_item
        )
        self.assertEqual(len(triggers), 1)
        self.assertFalse(dt.active)
        trig = triggers[0]
        self.assertEqual(trig.semantic_key, REPEATED_REVERBERATION_SEMANTIC_KEY)
        self.assertIsNone(trig.card_object_id)

        # Execute the copy trigger -> creates 2 spell copies on the stack
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        copy_bound = bind_repeated_reverberation_copy_effect(
            engine,
            trig,
            {"op": REPEATED_REVERBERATION_COPY_OP, "p2_b3_10_version": 1, "copy_count": 2},
        )
        # Verify multi-step binder short-circuit invariant
        step2_in = dict(copy_bound)
        step2_in["_chosen_retargets"] = [["B"]]
        self.assertEqual(
            bind_repeated_reverberation_copy_effect(engine, trig, step2_in)["_chosen_retargets"],
            [["B"]],
        )

        created = execute_repeated_reverberation_copy_intent(
            engine,
            RepeatedReverberationCopyIntent(
                actor="A",
                stack_ref=trig.ref,
                snapshot=copy_bound["_snapshot"],
                copy_count=2,
            ),
        )
        self.assertEqual(len(created), 2)
        stack_copies = [s for s in engine.state.stack if s.ref in created]
        self.assertEqual(len(stack_copies), 2)
        for s in stack_copies:
            self.assertEqual(s.kind, "spell_copy")
            self.assertEqual(s.controller, "A")

    def test_p2_sb_70_repeated_reverberation_loyalty_and_no_copy_retrigger(self) -> None:
        engine, _ = _make_engine_p2_sb_70(self.card_db)

        execute_repeated_reverberation_schedule_intent(
            engine,
            RepeatedReverberationScheduleIntent(
                actor="A",
                stack_ref="S_RR",
                source_object_id=None,
                source_logical_object_id=None,
                copy_count=2,
            ),
        )
        dt = engine.state.delayed_triggers[0]

        # A spell_copy does NOT trigger Repeated Reverberation (CR 707.10)
        copy_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_COPY"),
            ref="S_COPY",
            kind="spell_copy",
            controller="A",
            label="Bolt copy",
            card_object_id=None,
            visibility=list(engine.seats),
        )
        self.assertEqual(
            repeated_reverberation_cast_trigger_items(engine, _FakeCastEvent("A", ("Instant",)), spell_item=copy_item),
            [],
        )
        self.assertTrue(dt.active)

        # Loyalty ability activation triggers and consumes the delayed trigger
        loy_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S_LOY"),
            ref="S_LOY",
            kind="activated_ability",
            controller="A",
            label="+1 Loyalty",
            card_object_id=None,
            visibility=list(engine.seats),
            context={"loyalty_ability": True},
        )
        triggers = repeated_reverberation_loyalty_trigger_items(engine, loy_item, _FakeAbility(True))
        self.assertEqual(len(triggers), 1)
        self.assertFalse(dt.active)
        self.assertIn(REPEATED_REVERBERATION_SNAPSHOT_CONTEXT, triggers[0].context)

    def test_p2_sb_70_choice_handler_retarget_flow(self) -> None:
        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(REPEATED_REVERBERATION_COPY_OP)

        snap = {
            "stack_ref": "S_BOLT",
            "kind": "spell",
            "label": "Lightning Bolt",
            "controller": "A",
            "card_object_id": None,
            "source_object_id": None,
            "semantic_key": None,
            "targets": ["B"],
            "modes": [],
            "x_value": None,
            "chosen_face": None,
            "notes": None,
            "default_destination": None,
            "referred_object_ids": [],
            "target_groups": {},
            "target_snapshots": {},
            "target_schema": None,
            "copiable_characteristics": {"name": "Lightning Bolt", "type_line": "Instant"},
            "context": {},
        }
        eff = {
            "op": REPEATED_REVERBERATION_COPY_OP,
            "p2_b3_10_version": 1,
            "_actor": "A",
            "_stack_ref": "S_TRIG",
            "_copy_count": 2,
            "_snapshot": snap,
            "_legal_retargets": ["A", "B"],
            "_chosen_retargets": [],
        }
        req1 = handler.prepare(eff, None, None)
        self.assertEqual(req1.public_context["actor"], "A")
        self.assertEqual(req1.choice.field_name, "target")
        comp1 = handler.complete(eff, {"target": "A"}, None, None)
        self.assertEqual(len(comp1.prepend_effects), 1)
        self.assertEqual(comp1.prepend_effects[0]["_chosen_retargets"], (("A",),))

        eff2 = comp1.prepend_effects[0]
        comp2 = handler.complete(eff2, {"target": "B"}, None, None)
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, RepeatedReverberationCopyIntent)
        self.assertEqual(intent.new_targets_list, (("A",), ("B",)))


if __name__ == "__main__":
    unittest.main()
