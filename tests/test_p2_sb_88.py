"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-28`` (``p2-sb-88``).

Covers 2 single-card bundles:
1. Laboratory Drudge (``1c6a0d19-c7dd-4353-95ad-dfdef2d5d2d9``, ``{3}{U}``)
   - At the beginning of each end step, draw a card if you've cast a spell from
     a graveyard or activated an ability of a card in a graveyard this turn.
   - Intervening-if (CR 603.4): skipped when the controller hasn't cast from a
     graveyard or activated a graveyard card's ability this turn.
   - Works on both own end step and opponents' end steps.
   - Ignores spells cast from hand, opponents' actions, and prior turns.
2. Provoke the Trolls (``ac844303-487b-49e9-9170-02892153ca6a``, ``{3}{R}``)
   - Deals 3 damage to any target.
   - If a creature is dealt damage this way, it gets +5/+0 until end of turn.
   - If a player is targeted, deals 3 damage and creates no +5/+0 effect.
   - If damage to a creature is prevented (``dealt_amount == 0``), no +5/+0 effect.
   - Temporary +5/+0 expires at end-of-turn cleanup.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, Event, GameConfig, StackItem, TurnHistoryEvent
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.draw_library_01_runtime import (
    LABORATORY_DRUDGE_CAPABILITY,
    LABORATORY_DRUDGE_NAME,
    LABORATORY_DRUDGE_OP,
    LABORATORY_DRUDGE_ORACLE_ID,
    P2_B3_28_INTENT_TYPES,
    P2_B3_28_OPS,
    PROVOKE_THE_TROLLS_CAPABILITY,
    PROVOKE_THE_TROLLS_NAME,
    PROVOKE_THE_TROLLS_OP,
    PROVOKE_THE_TROLLS_ORACLE_ID,
    LaboratoryDrudgeDrawIntent,
    ProvokeTheTrollsIntent,
    bind_p2_b3_28_effect,
    controller_cast_or_activated_from_graveyard_this_turn,
    execute_p2_b3_28_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_28.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_88.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Island"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Mountain"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Forest"),
    }
    config = GameConfig(seed=88)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _put_permanent(
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    tapped: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        tapped=tapped,
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones["battlefield"].append(oid)
    return card


def _put_graveyard_card(engine: CommanderEngine, owner: str, name: str) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="graveyard",
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones["graveyard"].append(oid)
    return card


def _make_stack_item(
    engine: CommanderEngine,
    controller: str,
    label: str,
    *,
    kind: str,
    targets: tuple[str, ...] = (),
    source_object_id: str | None = None,
    card_object_id: str | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        label=label,
        kind=kind,
        controller=controller,
        targets=targets,
        source_object_id=source_object_id,
        card_object_id=card_object_id,
    )


def _append_event(
    engine: CommanderEngine,
    *,
    actor: str,
    code: str,
    summary: str,
    details: dict,
    turn_sequence: int | None = None,
) -> Event:
    state = engine.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    ev = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(state.turn_sequence if turn_sequence is None else turn_sequence),
        active_player=state.active_player,
        phase=str(state.phase),
        step=str(state.step),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        visibility=list(engine.seats) + ["spectator"],
        importance=1,
        changed_objects=[],
        changed_players=[actor],
    )
    state.events.append(ev)
    return ev


class P2Sb88WireAndRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_oracle_ids_and_registry_p2_sb_88(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {LABORATORY_DRUDGE_NAME, PROVOKE_THE_TROLLS_NAME})

        drudge_rec = self.card_db.lookup(LABORATORY_DRUDGE_NAME)
        provoke_rec = self.card_db.lookup(PROVOKE_THE_TROLLS_NAME)
        self.assertEqual(drudge_rec.oracle_id, LABORATORY_DRUDGE_ORACLE_ID)
        self.assertEqual(provoke_rec.oracle_id, PROVOKE_THE_TROLLS_ORACLE_ID)

        for intent_cls in P2_B3_28_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        self.assertIn(LABORATORY_DRUDGE_OP, P2_B3_28_OPS)
        self.assertIn(PROVOKE_THE_TROLLS_OP, P2_B3_28_OPS)

        handlers = discover_p2_face_handlers()
        registered_faces = {name.casefold() for h in handlers for name in h.face_names}
        self.assertIn(LABORATORY_DRUDGE_NAME.casefold(), registered_faces)
        self.assertIn(PROVOKE_THE_TROLLS_NAME.casefold(), registered_faces)

        drudge_compiled = compile_oracle_card(drudge_rec)
        provoke_compiled = compile_oracle_card(provoke_rec)
        self.assertEqual(len(drudge_compiled.faces), 1)
        self.assertEqual(len(provoke_compiled.faces), 1)
        d_node = drudge_compiled.faces[0].nodes[0]
        p_node = provoke_compiled.faces[0].nodes[0]
        self.assertFalse(d_node.lowerable)
        self.assertIn("requires_effect_lowering", d_node.runtime_coverage)
        self.assertFalse(p_node.lowerable)
        self.assertIn("requires_effect_lowering", p_node.runtime_coverage)
        self.assertIn(LABORATORY_DRUDGE_CAPABILITY, d_node.capability_dependencies)
        self.assertIn(PROVOKE_THE_TROLLS_CAPABILITY, p_node.capability_dependencies)

        if _FRAGMENT_PATH.exists():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)


class P2Sb88LaboratoryDrudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_intervening_if_skips_when_no_graveyard_action_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        drudge = _put_permanent(engine, "A", LABORATORY_DRUDGE_NAME)
        hand_before = len(engine.state.players["A"].zones["hand"])

        # Cast from hand does not satisfy Laboratory Drudge.
        _append_event(
            engine,
            actor="A",
            code="stack.cast",
            summary="A cast a spell from hand.",
            details={"controller": "A", "origin": "hand"},
        )
        self.assertFalse(controller_cast_or_activated_from_graveyard_this_turn(engine.state, "A"))

        item = _make_stack_item(
            engine, "A", LABORATORY_DRUDGE_NAME, kind="triggered_ability", source_object_id=drudge.object_id
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": LABORATORY_DRUDGE_OP})
        self.assertIsInstance(intent, LaboratoryDrudgeDrawIntent)
        result = execute_creation_intent(engine, intent)
        self.assertFalse(result["drawn"])
        self.assertEqual(result["skipped"], "no_graveyard_cast_or_activation")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)

    def test_draws_when_cast_from_graveyard_in_turn_history_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        drudge = _put_permanent(engine, "A", LABORATORY_DRUDGE_NAME)
        hand_before = len(engine.state.players["A"].zones["hand"])
        lib_before = len(engine.state.players["A"].zones["library"])

        history = engine.state.turn_history
        self.assertIsNotNone(history)
        history.events.append(
            TurnHistoryEvent(
                kind="spell_cast",
                actor="A",
                origin="graveyard",
                types=("instant",),
            )
        )
        self.assertTrue(controller_cast_or_activated_from_graveyard_this_turn(engine.state, "A"))
        # Opponent B does not benefit from A's graveyard cast.
        self.assertFalse(controller_cast_or_activated_from_graveyard_this_turn(engine.state, "B"))

        item = _make_stack_item(
            engine, "A", LABORATORY_DRUDGE_NAME, kind="triggered_ability", source_object_id=drudge.object_id
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": LABORATORY_DRUDGE_OP})
        result = execute_p2_b3_28_intent(engine, intent)
        self.assertTrue(result["drawn"])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(len(engine.state.players["A"].zones["library"]), lib_before - 1)
        drawn_oid = engine.state.players["A"].zones["hand"][-1]
        drawn_card = engine.state.cards[drawn_oid]
        self.assertIn("A", drawn_card.known_to)
        self.assertNotIn("B", drawn_card.known_to)

    def test_draws_on_opponent_end_step_after_graveyard_activation_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        drudge = _put_permanent(engine, "A", LABORATORY_DRUDGE_NAME)
        gy_card = _put_graveyard_card(engine, "A", "Island")
        engine.state.active_player = "B"
        hand_before = len(engine.state.players["A"].zones["hand"])

        _append_event(
            engine,
            actor="A",
            code="stack.activate",
            summary="A activated an ability of a card in graveyard.",
            details={"controller": "A", "source_object_id": gy_card.object_id, "source_zone": "graveyard"},
        )
        self.assertTrue(controller_cast_or_activated_from_graveyard_this_turn(engine.state, "A"))

        item = _make_stack_item(
            engine, "A", LABORATORY_DRUDGE_NAME, kind="triggered_ability", source_object_id=drudge.object_id
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": LABORATORY_DRUDGE_OP})
        result = execute_p2_b3_28_intent(engine, intent)
        self.assertTrue(result["drawn"])
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

    def test_ignores_prior_turn_and_opponent_graveyard_events_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        engine.state.turn_sequence = 2
        _append_event(
            engine,
            actor="A",
            code="stack.cast",
            summary="A cast from graveyard on a prior turn.",
            details={"controller": "A", "origin": "graveyard"},
            turn_sequence=1,
        )
        _append_event(
            engine,
            actor="B",
            code="stack.activate",
            summary="B activated from graveyard this turn.",
            details={"controller": "B", "source_zone": "graveyard"},
            turn_sequence=engine.state.turn_sequence,
        )
        self.assertFalse(controller_cast_or_activated_from_graveyard_this_turn(engine.state, "A"))


class P2Sb88ProvokeTheTrollsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_creature_target_deals_3_and_grants_plus_5_0_until_eot_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        # Laboratory Drudge is a 3/4 so it survives 3 damage!
        target_creature = _put_permanent(engine, "B", LABORATORY_DRUDGE_NAME)
        spell_card = _put_graveyard_card(engine, "A", PROVOKE_THE_TROLLS_NAME)

        item = _make_stack_item(
            engine,
            "A",
            PROVOKE_THE_TROLLS_NAME,
            kind="spell",
            targets=(target_creature.ref,),
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": PROVOKE_THE_TROLLS_OP})
        self.assertIsInstance(intent, ProvokeTheTrollsIntent)
        result = execute_creation_intent(engine, intent)
        self.assertEqual(result["damage_dealt"], 3)
        self.assertEqual(result["boosted"], (target_creature.ref,))
        self.assertEqual(target_creature.marked_damage, 3)

        # Effective P/T should be (3+5)/4 = 8/4 until end of turn.
        eff_before = engine._public_object_query_result(target_creature, _maximum_layer=None)
        self.assertEqual(eff_before.effective_power, 8)
        self.assertEqual(eff_before.effective_toughness, 4)

        # Deepcopy/replay sanity check before cleanup.
        cloned = copy.deepcopy(engine.state)
        self.assertEqual(len(cloned.continuous_effects), len(engine.state.continuous_effects))

        # Expire end-of-turn effects -> back to 3/4.
        expire_end_of_turn_continuous_effects(engine.state)
        eff_after = engine._public_object_query_result(target_creature, _maximum_layer=None)
        self.assertEqual(eff_after.effective_power, 3)
        self.assertEqual(eff_after.effective_toughness, 4)

    def test_player_target_deals_3_without_power_boost_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        life_before = engine.state.players["B"].life
        effects_before = len(engine.state.continuous_effects)
        spell_card = _put_graveyard_card(engine, "A", PROVOKE_THE_TROLLS_NAME)

        item = _make_stack_item(
            engine,
            "A",
            PROVOKE_THE_TROLLS_NAME,
            kind="spell",
            targets=("B",),
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": PROVOKE_THE_TROLLS_OP})
        result = execute_p2_b3_28_intent(engine, intent)
        self.assertEqual(result["damage_dealt"], 3)
        self.assertEqual(result["boosted"], ())
        self.assertEqual(engine.state.players["B"].life, life_before - 3)
        self.assertEqual(len(engine.state.continuous_effects), effects_before)

    def test_prevented_creature_damage_grants_no_boost_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        target_creature = _put_permanent(engine, "B", LABORATORY_DRUDGE_NAME)
        spell_card = _put_graveyard_card(engine, "A", PROVOKE_THE_TROLLS_NAME)

        # Prevent the next 3 damage that would be dealt to the target creature.
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="test-prevent-3",
                source_id="test-prevention",
                controller="B",
                subject=DamageSubject(
                    ref=target_creature.ref,
                    kind="permanent",
                    controller=target_creature.controller,
                    object_id=target_creature.object_id,
                    logical_object_id=target_creature.logical_object_id,
                    owner=target_creature.owner,
                ),
                mode=PreventionMode.AMOUNT,
                remaining=3,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                label="test prevention shield",
            )
        )

        item = _make_stack_item(
            engine,
            "A",
            PROVOKE_THE_TROLLS_NAME,
            kind="spell",
            targets=(target_creature.ref,),
            source_object_id=spell_card.object_id,
            card_object_id=spell_card.object_id,
        )
        intent = bind_p2_b3_28_effect(engine, item, {"op": PROVOKE_THE_TROLLS_OP})
        result = execute_p2_b3_28_intent(engine, intent)
        self.assertEqual(result["damage_dealt"], 0)
        self.assertEqual(result["boosted"], ())
        self.assertEqual(target_creature.marked_damage, 0)
        eff = engine._public_object_query_result(target_creature, _maximum_layer=None)
        self.assertEqual(eff.effective_power, 3)
        self.assertEqual(eff.effective_toughness, 4)

    def test_bind_rejects_missing_target_p2_sb_88(self) -> None:
        engine = _make_3p_engine(self.card_db)
        item = _make_stack_item(engine, "A", PROVOKE_THE_TROLLS_NAME, kind="spell", targets=())
        with self.assertRaises(ValueError):
            bind_p2_b3_28_effect(engine, item, {"op": PROVOKE_THE_TROLLS_OP})


if __name__ == "__main__":
    unittest.main()
