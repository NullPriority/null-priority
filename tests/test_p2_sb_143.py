"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-143`` (``p2-b4-23``).

Covers 2 cards:
1. Spectral Searchlight (``511b1174-8ef7-4d17-93de-01b9b81bda6a``)
   - ``{T}: Choose a player. That player adds one mana of any color they choose.``
2. Willowdusk, Essence Seer (``94723d61-3e29-4180-91bc-df37c4086a66``)
   - ``{1}, {T}: Choose another target creature. Put a number of +1/+1 counters
     on it equal to the amount of life you gained this turn or the amount of
     life you lost this turn, whichever is greater. Activate only as a sorcery.``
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
from quorune.model import (
    CardInstance,
    GameConfig,
    StackItem,
    TurnHistory,
    TurnHistoryEvent,
)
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
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.p2_draw_library_08_runtime import (
    MANA_COLORS,
    P2_B4_23_INTENT_TYPES,
    P2_B4_23_OPS,
    SPECTRAL_SEARCHLIGHT_CAPABILITY,
    SPECTRAL_SEARCHLIGHT_EVENT,
    SPECTRAL_SEARCHLIGHT_NAME,
    SPECTRAL_SEARCHLIGHT_OP,
    SPECTRAL_SEARCHLIGHT_ORACLE_ID,
    WILLOWDUSK_CAPABILITY,
    WILLOWDUSK_EVENT,
    WILLOWDUSK_NAME,
    WILLOWDUSK_OP,
    WILLOWDUSK_ORACLE_ID,
    SpectralSearchlightIntent,
    WillowduskCountersIntent,
    bind_p2_b4_23_effect,
    can_activate_willowdusk_sorcery_speed,
    execute_p2_b4_23_intent,
    legal_other_battlefield_creatures,
    legal_players_in_game,
    player_life_gained_this_turn,
    player_life_lost_this_turn,
    willowdusk_counter_amount,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_23.json"
_TARGET_ORACLE_IDS = (SPECTRAL_SEARCHLIGHT_ORACLE_ID, WILLOWDUSK_ORACLE_ID)


def _cloned_registry_with_sb143_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (
        SPECTRAL_SEARCHLIGHT_CAPABILITY,
        WILLOWDUSK_CAPABILITY,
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


def _make_engine(seed: int = 143) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB143 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {"P1": deck, "P2": deck}
    return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))


def _place_permanent_on_battlefield(
    engine: CommanderEngine,
    seat: str,
    oid: str,
    ref: str,
    name: str,
    type_line: str,
    oracle_id: str,
) -> CardInstance:
    card = CardInstance(
        object_id=oid,
        ref=ref,
        owner=seat,
        controller=seat,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone="battlefield",
    )
    engine.state.cards[oid] = card
    bf = engine.state.players[seat].zones.setdefault("battlefield", [])
    if oid not in bf:
        bf.append(oid)
    return card


def _record_life_event(
    engine: CommanderEngine,
    seat: str,
    kind: str,
    amount: int,
) -> None:
    history = engine.state.turn_history
    if history is None:
        history = TurnHistory(schema_version=1, turn_sequence=engine.state.turn_sequence)
        engine.state.turn_history = history
    history.events.append(
        TurnHistoryEvent(
            kind=kind,
            actor=seat,
            target=seat,
            amount=amount,
        )
    )


class TestP2Sb143WiringAndRegistry(unittest.TestCase):
    def test_wire_spec_has_no_oracle_ids_or_hashes_p2_sb_143(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertIn(node["effects"][0]["op"], P2_B4_23_OPS)

    def test_wire_spec_loads_and_registers_programs_p2_sb_143(self) -> None:
        loaded = load_p2_wire_spec_handlers()
        loaded_faces = set().union(*(h.face_names for h in loaded))
        self.assertIn(SPECTRAL_SEARCHLIGHT_NAME, loaded_faces)
        self.assertIn(WILLOWDUSK_NAME, loaded_faces)
        db = CardDatabase(resolve_pinned_card_db())
        sem_reg = SemanticRegistry()
        cap_reg = _cloned_registry_with_sb143_trusted()
        records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            db,
            sem_reg,
            records,
            trust_level="provisional",
            capability_registry=cap_reg,
            capability_profile="commander_review",
        )
        for oid in _TARGET_ORACLE_IDS:
            self.assertTrue(
                sem_reg.programs_for_oracle(oid), f"No programs registered for {oid}"
            )

    def test_choice_handlers_and_intents_registered_p2_sb_143(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B4_23_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")
        for intent_cls in P2_B4_23_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_stack_effect_binding_p2_sb_143(self) -> None:
        engine = _make_engine()
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-ss-1",
            "ref-ss-1",
            SPECTRAL_SEARCHLIGHT_NAME,
            "Artifact",
            SPECTRAL_SEARCHLIGHT_ORACLE_ID,
        )
        item = StackItem(
            ref="stack-ss-1",
            stack_id="1",
            label=SPECTRAL_SEARCHLIGHT_NAME,
            kind="activated_ability",
            controller="P1",
            source_object_id="obj-ss-1",
            card_object_id="obj-ss-1",
            context={"effects": []},
        )
        raw = {"op": SPECTRAL_SEARCHLIGHT_OP, "p2_b4_23_version": 1, "player": "$controller"}
        bound = bind_p2_b4_23_effect(engine, item, raw)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], "ref-ss-1")
        self.assertIsNone(bind_p2_b4_23_effect(engine, item, {"op": "other_op"}))


class TestP2Sb143SpectralSearchlight(unittest.TestCase):
    def test_choose_opponent_then_opponent_chooses_color_p2_sb_143(self) -> None:
        engine = _make_engine()
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-ss-1",
            "ref-ss-1",
            SPECTRAL_SEARCHLIGHT_NAME,
            "Artifact",
            SPECTRAL_SEARCHLIGHT_ORACLE_ID,
        )
        handler = default_semantic_choice_registry().handler_for_operation(
            SPECTRAL_SEARCHLIGHT_OP
        )
        effect = {
            "op": SPECTRAL_SEARCHLIGHT_OP,
            "p2_b4_23_version": 1,
            "_actor": "P1",
            "_source_ref": "ref-ss-1",
        }

        # Step 1: P1 chooses a player
        prep1 = handler.prepare(effect, engine)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertEqual(prep1.request.choice.field_name, "chosen_player")
        self.assertEqual(prep1.request.choice.legal_values, ("P1", "P2"))

        comp1 = handler.complete(prep1.continuation_effect, engine, {"chosen_player": "P2"})
        self.assertEqual(len(comp1.prepend_effects), 1)
        step2_effect = dict(comp1.prepend_effects[0])
        self.assertEqual(step2_effect["_actor"], "P2")
        self.assertEqual(step2_effect["_controller"], "P1")
        self.assertEqual(step2_effect["_chosen_player"], "P2")

        # Step 2: P2 chooses a color
        prep2 = handler.prepare(step2_effect, engine)
        self.assertIsInstance(prep2.request.choice, ScalarChoice)
        self.assertEqual(prep2.request.choice.field_name, "chosen_color")
        self.assertEqual(prep2.request.choice.legal_values, MANA_COLORS)

        comp2 = handler.complete(prep2.continuation_effect, engine, {"chosen_color": "U"})
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, SpectralSearchlightIntent)
        self.assertEqual(intent.actor, "P1")
        self.assertEqual(intent.chosen_player, "P2")
        self.assertEqual(intent.chosen_color, "U")

        before_p1 = dict(engine.state.players["P1"].mana_pool)
        before_p2_u = int(engine.state.players["P2"].mana_pool.get("U", 0))
        actor, details = execute_p2_b4_23_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["outcome"], "mana_added")
        self.assertTrue(details["is_mana_ability"])
        self.assertEqual(engine.state.players["P2"].mana_pool["U"], before_p2_u + 1)
        self.assertEqual(dict(engine.state.players["P1"].mana_pool), before_p1)
        self.assertTrue(
            any(ev.code == SPECTRAL_SEARCHLIGHT_EVENT for ev in engine.state.events)
        )

    def test_choose_self_adds_mana_and_rejects_invalid_p2_sb_143(self) -> None:
        engine = _make_engine()
        handler = default_semantic_choice_registry().handler_for_operation(
            SPECTRAL_SEARCHLIGHT_OP
        )
        effect = {
            "op": SPECTRAL_SEARCHLIGHT_OP,
            "p2_b4_23_version": 1,
            "_actor": "P1",
            "_source_ref": "ref-ss-1",
        }
        # Reject player not in game
        engine.state.players["P2"].in_game = False
        self.assertEqual(legal_players_in_game(engine), ("P1",))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, engine, {"chosen_player": "P2"})

        # Choose self and add G
        comp1 = handler.complete(effect, engine, {"chosen_player": "P1"})
        step2_effect = dict(comp1.prepend_effects[0])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(step2_effect, engine, {"chosen_color": "C"})

        comp2 = handler.complete(step2_effect, engine, {"chosen_color": "G"})
        before_g = int(engine.state.players["P1"].mana_pool.get("G", 0))
        execute_p2_b4_23_intent(engine, comp2.intents[0])
        self.assertEqual(engine.state.players["P1"].mana_pool["G"], before_g + 1)

        # No players in game -> auto-continue
        engine.state.players["P1"].in_game = False
        prep_empty = handler.prepare(effect, engine)
        self.assertIsNone(prep_empty.request)
        self.assertIsInstance(prep_empty.auto_continue, AutoContinue)


class TestP2Sb143WillowduskEssenceSeer(unittest.TestCase):
    def test_sorcery_speed_timing_helper_p2_sb_143(self) -> None:
        engine = _make_engine()
        engine.state.active_player = "P1"
        engine.state.priority_player = "P1"
        engine.state.phase = "main1"
        engine.state.step = "main"
        engine.state.stack = []
        self.assertTrue(can_activate_willowdusk_sorcery_speed(engine, "P1"))
        self.assertFalse(can_activate_willowdusk_sorcery_speed(engine, "P2"))

        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        self.assertFalse(can_activate_willowdusk_sorcery_speed(engine, "P1"))

        engine.state.phase = "main1"
        engine.state.step = "main"
        engine.state.stack = [SimpleNamespace(ref="dummy")]
        self.assertFalse(can_activate_willowdusk_sorcery_speed(engine, "P1"))

    def test_excludes_self_from_targets_p2_sb_143(self) -> None:
        engine = _make_engine()
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-wd-1",
            "ref-wd-1",
            WILLOWDUSK_NAME,
            "Legendary Creature — Dryad Druid",
            WILLOWDUSK_ORACLE_ID,
        )
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-bear-1",
            "ref-bear-1",
            "Grizzly Bears",
            "Creature — Bear",
            "14c8f55d-d177-4c25-a931-ebeb9e6062a0",
        )
        candidates = legal_other_battlefield_creatures(engine, "ref-wd-1")
        self.assertEqual(candidates, ("ref-bear-1",))

        handler = default_semantic_choice_registry().handler_for_operation(WILLOWDUSK_OP)
        effect = {
            "op": WILLOWDUSK_OP,
            "p2_b4_23_version": 1,
            "_actor": "P1",
            "_source_ref": "ref-wd-1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("ref-bear-1",))

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, engine, {"target_ref": "ref-wd-1"})

        # Defense-in-depth on resolution
        _, details = execute_p2_b4_23_intent(
            engine,
            WillowduskCountersIntent(actor="P1", source_ref="ref-wd-1", target_ref="ref-wd-1"),
        )
        self.assertEqual(details["outcome"], "fizzled")
        self.assertEqual(details["reason"], "cannot_target_self")

    def test_puts_counters_equal_to_greater_of_gain_or_loss_p2_sb_143(self) -> None:
        engine = _make_engine()
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-wd-1",
            "ref-wd-1",
            WILLOWDUSK_NAME,
            "Legendary Creature — Dryad Druid",
            WILLOWDUSK_ORACLE_ID,
        )
        bear = _place_permanent_on_battlefield(
            engine,
            "P2",
            "obj-bear-1",
            "ref-bear-1",
            "Grizzly Bears",
            "Creature — Bear",
            "14c8f55d-d177-4c25-a931-ebeb9e6062a0",
        )
        # Ensure clean current-turn history
        engine.state.turn_history = TurnHistory(
            schema_version=1,
            turn_sequence=engine.state.turn_sequence,
        )

        # Case 1: neither gained nor lost -> 0 counters
        intent = WillowduskCountersIntent(
            actor="P1", source_ref="ref-wd-1", target_ref="ref-bear-1"
        )
        _, details0 = execute_p2_b4_23_intent(engine, intent)
        self.assertEqual(details0["outcome"], "no_life_change")
        self.assertEqual(details0["counters_added"], 0)
        self.assertEqual(int(bear.counters.get("+1/+1", 0)), 0)

        # Case 2: mismatched TurnHistory turn_sequence is ignored -> 0 counters
        engine.state.turn_history = TurnHistory(
            schema_version=1,
            turn_sequence=engine.state.turn_sequence + 1,
            events=[
                TurnHistoryEvent(
                    kind="player_lost_life",
                    actor="P1",
                    target="P1",
                    amount=99,
                )
            ],
        )
        self.assertEqual(willowdusk_counter_amount(engine, "P1"), (0, 0, 0))

        # Case 3: gain 5, lose 2 this turn -> +5 counters
        engine.state.turn_history = TurnHistory(
            schema_version=1,
            turn_sequence=engine.state.turn_sequence,
        )
        _record_life_event(engine, "P1", "player_gained_life", 5)
        _record_life_event(engine, "P1", "player_lost_life", 2)
        self.assertEqual(player_life_gained_this_turn(engine, "P1"), 5)
        self.assertEqual(player_life_lost_this_turn(engine, "P1"), 2)
        self.assertEqual(willowdusk_counter_amount(engine, "P1"), (5, 2, 5))

        _, details1 = execute_p2_b4_23_intent(engine, intent)
        self.assertEqual(details1["outcome"], "counters_placed")
        self.assertEqual(details1["counters_added"], 5)
        self.assertEqual(int(bear.counters.get("+1/+1", 0)), 5)

        # Case 3: lose 5 more (total lost 7 > gained 5) -> +7 more counters (12 total)
        _record_life_event(engine, "P1", "player_lost_life", 5)
        self.assertEqual(willowdusk_counter_amount(engine, "P1"), (5, 7, 7))
        _, details2 = execute_p2_b4_23_intent(engine, intent)
        self.assertEqual(details2["outcome"], "counters_placed")
        self.assertEqual(details2["counters_added"], 7)
        self.assertEqual(int(bear.counters.get("+1/+1", 0)), 12)
        self.assertTrue(any(ev.code == WILLOWDUSK_EVENT for ev in engine.state.events))

    def test_fizzles_when_target_missing_or_not_creature_p2_sb_143(self) -> None:
        engine = _make_engine()
        _place_permanent_on_battlefield(
            engine,
            "P1",
            "obj-art-1",
            "ref-art-1",
            SPECTRAL_SEARCHLIGHT_NAME,
            "Artifact",
            SPECTRAL_SEARCHLIGHT_ORACLE_ID,
        )
        _, missing = execute_p2_b4_23_intent(
            engine,
            WillowduskCountersIntent(actor="P1", source_ref="ref-wd-1", target_ref="ref-missing"),
        )
        self.assertEqual(missing["outcome"], "fizzled")
        self.assertEqual(missing["reason"], "target_missing")

        _, not_creature = execute_p2_b4_23_intent(
            engine,
            WillowduskCountersIntent(actor="P1", source_ref="ref-wd-1", target_ref="ref-art-1"),
        )
        self.assertEqual(not_creature["outcome"], "fizzled")
        self.assertEqual(not_creature["reason"], "target_not_creature")


if __name__ == "__main__":
    unittest.main()
