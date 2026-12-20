"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-103`` (``p2-b3-43``).

Covers 2 cards:
1. Contractual Safeguard (``8ac43884-9f03-4945-98ea-c744d0403f32``)
   - ``Addendum — If you cast this spell during your main phase, put a shield
     counter on a creature you control.``
   - ``Choose a kind of counter on a creature you control. Put a counter of
     that kind on each other creature you control.``
2. Cryptic Pursuit (``214cfbc8-369e-4035-9b65-80d0e0024889``)
   - Node 0 (already lowered): ``Whenever you cast an instant or sorcery spell
     from your hand, manifest the top card of your library.``
   - Node 1: ``Whenever a face-down creature you control dies, exile it if
     it's an instant or sorcery card. You may cast that card until the end of
     your next turn.``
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
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_runtime.p2_tokens_counters_16_runtime import (
    CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
    CONTRACTUAL_SAFEGUARD_NAME,
    CONTRACTUAL_SAFEGUARD_ORACLE_ID,
    CONTRACTUAL_SAFEGUARD_SHIELD_EVENT,
    CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_SPREAD_EVENT,
    CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
    CONTRACTUAL_SAFEGUARD_SPREAD_OP,
    CRYPTIC_PURSUIT_DIES_CAPABILITY,
    CRYPTIC_PURSUIT_DIES_OP,
    CRYPTIC_PURSUIT_EXILED_EVENT,
    CRYPTIC_PURSUIT_NAME,
    CRYPTIC_PURSUIT_ORACLE_ID,
    CRYPTIC_PURSUIT_SKIPPED_EVENT,
    ContractualSafeguardShieldIntent,
    ContractualSafeguardSpreadIntent,
    CrypticPursuitExileIntent,
    P2_B3_43_OPS,
    advance_cryptic_pursuit_permissions,
    bind_p2_b3_43_effect,
    execute_p2_b3_43_intent,
    has_cryptic_pursuit_cast_permission,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_43.json"
_TARGET_ORACLE_IDS = (CONTRACTUAL_SAFEGUARD_ORACLE_ID, CRYPTIC_PURSUIT_ORACLE_ID)


def _cloned_registry_with_sb103_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,
        CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,
        CRYPTIC_PURSUIT_DIES_CAPABILITY,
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
    seed: int = 10301,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB103 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb103_trusted()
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
    owner: str,
    zone: str,
    card_name: str,
    *,
    ref_suffix: str,
    counters: dict[str, int] | None = None,
    face_down: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(card_name)
    oid = f"obj_{owner}_{ref_suffix}"
    ref = f"ref_{owner}_{ref_suffix}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone=zone,
        counters=dict(counters or {}),
        face_down=face_down,
    )
    engine.state.cards[oid] = card
    zone_list = engine.state.players[owner].zones.setdefault(zone, [])
    zone_list.append(oid)
    return card


def _make_query(engine: CommanderEngine):
    def _objects(zones=(), controller=None):
        rows = []
        seats = [controller] if controller else list(engine.state.players.keys())
        for seat in seats:
            player = engine.state.players[seat]
            for zone in zones:
                for oid in player.zones.get(zone, ()):
                    card = engine.state.cards.get(oid)
                    if card is None:
                        continue
                    rec = engine.card_db.by_oracle_id(card.oracle_id)
                    rows.append(
                        SimpleNamespace(
                            ref=card.ref,
                            object_id=card.object_id,
                            controller=seat,
                            owner=card.owner,
                            type_line=(rec.type_line if rec else ""),
                            counters=dict(getattr(card, "counters", None) or {}),
                            face_down=bool(getattr(card, "face_down", False)),
                        )
                    )
        return tuple(rows)

    return SimpleNamespace(objects=_objects)


def _make_context(engine: CommanderEngine, actor: str):
    return SimpleNamespace(actor=actor, query=_make_query(engine))


class P2Sb103Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_registration_and_lowering_p2_sb_103(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertNotIn("oracle_id", json.dumps(raw))
        self.assertNotIn("oracle_text_hash", json.dumps(raw))

        handlers = load_p2_wire_spec_handlers()
        handler_by_face = {
            face_name: h
            for h in handlers
            for face_name in h.face_names
        }
        self.assertIn(CONTRACTUAL_SAFEGUARD_NAME, handler_by_face)
        self.assertIn(CRYPTIC_PURSUIT_NAME, handler_by_face)

        registry = default_semantic_choice_registry()
        for op in P2_B3_43_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))

        engine = _build_engine(self.db)
        for oid in _TARGET_ORACLE_IDS:
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertIsNotNone(engine.semantics.card_program_for_oracle(oid))

    def test_contractual_safeguard_addendum_main_phase_and_spread_p2_sb_103(self) -> None:
        engine = _build_engine(self.db)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"

        c1 = _add_card(engine, "A", "battlefield", "Isamaru, Hound of Konda", ref_suffix="c1", counters={"+1/+1": 1})
        c2 = _add_card(engine, "A", "battlefield", "Isamaru, Hound of Konda", ref_suffix="c2")
        opp = _add_card(engine, "B", "battlefield", "Isamaru, Hound of Konda", ref_suffix="opp")

        item = StackItem(
            ref="stk_cs_1",
            stack_id="stk_cs_1",
            label=CONTRACTUAL_SAFEGUARD_NAME,
            kind="spell",
            controller="A",
            context={"cast_active_player": "A", "cast_phase": "precombat_main"},
        )
        bound = bind_p2_b3_43_effect(
            engine,
            item,
            {"op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP, "p2_b3_43_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertTrue(bound["_in_own_main_phase"])

        registry = default_semantic_choice_registry()
        add_handler = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_ADDENDUM_OP)
        ctx = _make_context(engine, "A")
        prep = add_handler.prepare(bound, ctx)
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 1)

        comp = add_handler.complete(prep.continuation_effect, {"creature": c2.ref}, ctx.query)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ContractualSafeguardShieldIntent)
        execute_p2_b3_43_intent(engine, comp.intents[0])
        self.assertEqual(c2.counters.get("shield"), 1)
        self.assertTrue(any(ev.code == CONTRACTUAL_SAFEGUARD_SHIELD_EVENT for ev in engine.state.events))

        # Now spread node sees both c1 (+1/+1) and c2 (shield)
        spread_bound = bind_p2_b3_43_effect(
            engine,
            item,
            {"op": CONTRACTUAL_SAFEGUARD_SPREAD_OP, "p2_b3_43_version": 1, "player": "$controller"},
        )
        spread_handler = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_SPREAD_OP)
        sprep = spread_handler.prepare(spread_bound, ctx)
        self.assertIsInstance(sprep.request, SemanticChoiceRequest)
        self.assertEqual(set(sprep.request.choice.legal_refs), {c1.ref, c2.ref})

        # Choose c2 (which only has "shield") -> spreads shield to c1, NOT c2, NOT opp
        scomp = spread_handler.complete(sprep.continuation_effect, {"creature": c2.ref}, ctx.query)
        self.assertEqual(len(scomp.intents), 1)
        self.assertIsInstance(scomp.intents[0], ContractualSafeguardSpreadIntent)
        execute_p2_b3_43_intent(engine, scomp.intents[0])
        self.assertEqual(c1.counters.get("shield"), 1)
        self.assertEqual(c1.counters.get("+1/+1"), 1)
        self.assertEqual(c2.counters.get("shield"), 1)
        self.assertEqual(opp.counters.get("shield", 0), 0)
        self.assertTrue(any(ev.code == CONTRACTUAL_SAFEGUARD_SPREAD_EVENT for ev in engine.state.events))

    def test_contractual_safeguard_non_main_phase_and_multi_counter_kind_p2_sb_103(self) -> None:
        engine = _build_engine(self.db)
        c1 = _add_card(
            engine,
            "A",
            "battlefield",
            "Isamaru, Hound of Konda",
            ref_suffix="multi",
            counters={"+1/+1": 2, "flying": 1},
        )
        c2 = _add_card(engine, "A", "battlefield", "Isamaru, Hound of Konda", ref_suffix="plain")

        item = StackItem(
            ref="stk_cs_2",
            stack_id="stk_cs_2",
            label=CONTRACTUAL_SAFEGUARD_NAME,
            kind="spell",
            controller="A",
            context={"cast_active_player": "B", "cast_phase": "combat"},
        )
        bound = bind_p2_b3_43_effect(
            engine,
            item,
            {"op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP, "p2_b3_43_version": 1, "player": "$controller"},
        )
        self.assertFalse(bound["_in_own_main_phase"])

        registry = default_semantic_choice_registry()
        ctx = _make_context(engine, "A")
        add_prep = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_ADDENDUM_OP).prepare(bound, ctx)
        self.assertIsInstance(add_prep.auto_continue, AutoContinue)
        self.assertEqual(add_prep.preparation_intents, ())

        # Spread: only c1 has counters, with 2 kinds -> auto-continues to kind picker
        spread_bound = bind_p2_b3_43_effect(
            engine,
            item,
            {"op": CONTRACTUAL_SAFEGUARD_SPREAD_OP, "p2_b3_43_version": 1, "player": "$controller"},
        )
        sprep = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_SPREAD_OP).prepare(spread_bound, ctx)
        self.assertIsInstance(sprep.auto_continue, AutoContinue)
        self.assertEqual(len(sprep.auto_continue.prepend_effects), 1)
        kind_effect = sprep.auto_continue.prepend_effects[0]
        self.assertEqual(kind_effect["op"], CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP)

        kind_handler = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP)
        kprep = kind_handler.prepare(kind_effect, ctx)
        self.assertIsInstance(kprep.request.choice, ScalarChoice)
        self.assertEqual(kprep.request.choice.legal_values, ("+1/+1", "flying"))

        # Fail-closed on invalid counter kind
        with self.assertRaises(SemanticChoiceError):
            kind_handler.complete(kprep.continuation_effect, {"counter_kind": "deathtouch"}, ctx.query)

        kcomp = kind_handler.complete(kprep.continuation_effect, {"counter_kind": "flying"}, ctx.query)
        execute_p2_b3_43_intent(engine, kcomp.intents[0])
        self.assertEqual(c2.counters.get("flying"), 1)
        self.assertEqual(c2.counters.get("+1/+1", 0), 0)
        self.assertEqual(c1.counters.get("flying"), 1)

    def test_contractual_safeguard_zero_and_single_creature_p2_sb_103(self) -> None:
        engine = _build_engine(self.db)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        registry = default_semantic_choice_registry()
        ctx = _make_context(engine, "A")

        item = StackItem(
            ref="stk_cs_3",
            stack_id="stk_cs_3",
            label=CONTRACTUAL_SAFEGUARD_NAME,
            kind="spell",
            controller="A",
            context={"cast_active_player": "A", "cast_phase": "precombat_main"},
        )
        # Zero creatures: both auto-continue cleanly
        add_bound = bind_p2_b3_43_effect(
            engine, item, {"op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP, "p2_b3_43_version": 1},
        )
        add_prep = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_ADDENDUM_OP).prepare(add_bound, ctx)
        self.assertIsInstance(add_prep.auto_continue, AutoContinue)
        self.assertEqual(add_prep.preparation_intents, ())

        # Single creature: auto-continues placing shield counter directly
        solo = _add_card(engine, "A", "battlefield", "Isamaru, Hound of Konda", ref_suffix="solo")
        add_prep_1 = registry.handler_for_operation(CONTRACTUAL_SAFEGUARD_ADDENDUM_OP).prepare(add_bound, ctx)
        self.assertIsInstance(add_prep_1.auto_continue, AutoContinue)
        self.assertEqual(len(add_prep_1.preparation_intents), 1)
        execute_p2_b3_43_intent(engine, add_prep_1.preparation_intents[0])
        self.assertEqual(solo.counters.get("shield"), 1)

    def test_cryptic_pursuit_exiles_instant_and_expires_next_turn_p2_sb_103(self) -> None:
        engine = _build_engine(self.db)
        engine.state.active_player = "A"
        engine.state.turn_sequence = 1

        spell_card = _add_card(engine, "A", "graveyard", CONTRACTUAL_SAFEGUARD_NAME, ref_suffix="died_inst")
        item = StackItem(
            ref="stk_cp_1",
            stack_id="stk_cp_1",
            label=CRYPTIC_PURSUIT_NAME,
            kind="trigger",
            controller="A",
            context={
                "died_card_ref": spell_card.ref,
                "died_card_owner": "A",
                "was_face_down": True,
            },
        )
        bound = bind_p2_b3_43_effect(
            engine, item, {"op": CRYPTIC_PURSUIT_DIES_OP, "p2_b3_43_version": 1},
        )
        handler = default_semantic_choice_registry().handler_for_operation(CRYPTIC_PURSUIT_DIES_OP)
        prep = handler.prepare(bound, _make_context(engine, "A"))
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], CrypticPursuitExileIntent)

        execute_p2_b3_43_intent(engine, prep.preparation_intents[0])
        self.assertIn(spell_card.object_id, engine.state.players["A"].zones["exile"])
        self.assertNotIn(spell_card.object_id, engine.state.players["A"].zones["graveyard"])
        exiled_card = engine.state.cards[spell_card.object_id]
        self.assertTrue(has_cryptic_pursuit_cast_permission(engine.state, "A", exiled_card.ref))
        self.assertTrue(any(ev.code == CRYPTIC_PURSUIT_EXILED_EVENT for ev in engine.state.events))

        # Ending turn 1 (the turn it was granted during A's turn) keeps it active
        expired = advance_cryptic_pursuit_permissions(engine.state, "A")
        self.assertEqual(expired, 0)
        self.assertTrue(has_cryptic_pursuit_cast_permission(engine.state, "A", exiled_card.ref))

        # Ending A's next turn (turn 5) expires it
        engine.state.turn_sequence = 5
        expired = advance_cryptic_pursuit_permissions(engine.state, "A")
        self.assertEqual(expired, 1)
        self.assertFalse(has_cryptic_pursuit_cast_permission(engine.state, "A", exiled_card.ref))

    def test_cryptic_pursuit_skips_non_instant_and_missing_graveyard_p2_sb_103(self) -> None:
        engine = _build_engine(self.db)
        creature_card = _add_card(engine, "A", "graveyard", "Isamaru, Hound of Konda", ref_suffix="died_cre")
        execute_p2_b3_43_intent(
            engine,
            CrypticPursuitExileIntent(
                actor="A",
                died_card_ref=creature_card.ref,
                died_card_owner="A",
                source_ref="stk_cp_2",
            ),
        )
        self.assertIn(creature_card.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertNotIn(creature_card.object_id, engine.state.players["A"].zones.get("exile", []))
        self.assertTrue(any(ev.code == CRYPTIC_PURSUIT_SKIPPED_EVENT for ev in engine.state.events))

        # Instant already removed from graveyard (CR 400.7) -> skipped cleanly
        hand_inst = _add_card(engine, "A", "hand", CONTRACTUAL_SAFEGUARD_NAME, ref_suffix="moved_inst")
        execute_p2_b3_43_intent(
            engine,
            CrypticPursuitExileIntent(
                actor="A",
                died_card_ref=hand_inst.ref,
                died_card_owner="A",
                source_ref="stk_cp_3",
            ),
        )
        self.assertIn(hand_inst.object_id, engine.state.players["A"].zones["hand"])

        # was_face_down=False -> empty intents
        handler = default_semantic_choice_registry().handler_for_operation(CRYPTIC_PURSUIT_DIES_OP)
        prep = handler.prepare(
            {
                "op": CRYPTIC_PURSUIT_DIES_OP,
                "p2_b3_43_version": 1,
                "_actor": "A",
                "_died_card_ref": creature_card.ref,
                "_died_card_owner": "A",
                "_was_face_down": False,
            },
            _make_context(engine, "A"),
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(prep.preparation_intents, ())


if __name__ == "__main__":
    unittest.main()
