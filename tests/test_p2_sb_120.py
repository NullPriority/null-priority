"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-120`` (``p2-b3-60``).

Covers 2 cards:
1. Kaima, the Fractured Calm (``3d8f9b58-d011-4ed2-99ae-c626243fab26``, NEC)
   - ``At the beginning of your end step, goad each creature your opponents
     control that's enchanted by an Aura you control. Put a +1/+1 counter on
     Kaima for each creature goaded this way.``
2. Kosei, Penitent Warlord (``41f7e725-bdb8-4c3a-adc7-a8184ec7c394``, NEC)
   - ``As long as Kosei is enchanted, equipped, and has a counter on it,
     Kosei has "Whenever Kosei deals combat damage to an opponent, you draw
     that many cards and Kosei deals that much damage to each other
     opponent."``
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
from quorune.model import CardInstance, GameConfig
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_runtime.p2_static_control_07_runtime import (
    KAIMA_CAPABILITY,
    KAIMA_EVENT,
    KAIMA_NAME,
    KAIMA_OP,
    KAIMA_ORACLE_ID,
    KOSEI_CAPABILITY,
    KOSEI_COMBAT_DAMAGE_OP,
    KOSEI_EVENT,
    KOSEI_NAME,
    KOSEI_ORACLE_ID,
    KOSEI_STATIC_OP,
    KaimaEndStepGoadIntent,
    KoseiCombatDamageIntent,
    P2_B3_60_OPS,
    bind_p2_b3_60_effect,
    execute_p2_b3_60_intent,
    find_aura_enchanted_opponent_creatures,
    kosei_condition_met,
    kosei_condition_status,
)
from quorune.semantics import SemanticRegistry

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_60.json"
_TARGET_ORACLE_IDS = (KAIMA_ORACLE_ID, KOSEI_ORACLE_ID)


def _cloned_registry_with_sb120_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (KAIMA_CAPABILITY, KOSEI_CAPABILITY):
        if any(c["id"] == cap_id for c in raw["capabilities"]):
            continue
        entry = copy.deepcopy(tmpl)
        entry.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(entry)
    return CapabilityRegistry(raw)


def _make_engine(db: CardDatabase, *, seed: int = 20261220) -> CommanderEngine:
    decks = {
        "p1": DeckDefinition(
            "P2 SB120 P1",
            [
                DeckEntry(KAIMA_NAME, 1, "commander"),
                DeckEntry(KOSEI_NAME, 1, "mainboard"),
                DeckEntry("Forest", 98, "mainboard"),
            ],
            (KAIMA_NAME,),
        ),
        "p2": DeckDefinition(
            "P2 SB120 P2",
            [
                DeckEntry(KOSEI_NAME, 1, "commander"),
                DeckEntry("Forest", 99, "mainboard"),
            ],
            (KOSEI_NAME,),
        ),
        "p3": DeckDefinition(
            "P2 SB120 P3",
            [
                DeckEntry(KAIMA_NAME, 1, "commander"),
                DeckEntry("Forest", 99, "mainboard"),
            ],
            (KAIMA_NAME,),
        ),
    }
    return CommanderEngine.create(
        db,
        decks,
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _spawn_permanent(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    object_id: str,
    ref: str,
    name: str,
    controller: str,
    owner: str | None = None,
    attached_to: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = db.lookup(name)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner or controller,
        controller=controller,
        zone="battlefield",
    )
    if counters:
        card.counters.update(counters)
    if rec.type_line:
        card.annotations.setdefault("type_line", rec.type_line)
    if attached_to is not None:
        card.attached_to = attached_to
    engine.state.cards[object_id] = card
    engine.state.players[controller].zones["battlefield"].append(object_id)
    return card


def _events_with_code(engine: CommanderEngine, code: str) -> list[dict]:
    found: list[dict] = []
    for entry in getattr(engine.state, "annotations", ()):
        if isinstance(entry, dict) and entry.get("code") == code:
            found.append(entry)
    return found


class TestP2Sb120KaimaAndKosei(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_handlers_registered_p2_sb_120(self) -> None:
        raw = json.loads(_WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {
                "p2-b3-60-kaima-the-fractured-calm",
                "p2-b3-60-kosei-penitent-warlord",
            },
        )
        # Ensure no oracle_id or reminder text leaked into spec
        raw_text = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        self.assertNotIn("oracle_id", raw_text)
        self.assertNotIn("oracle_text_hash", raw_text)
        self.assertNotIn("Until your next turn", raw_text)

        loaded = load_p2_wire_spec_handlers()
        loaded_names = {name for h in loaded for name in h.face_names}
        self.assertIn(KAIMA_NAME, loaded_names)
        self.assertIn(KOSEI_NAME, loaded_names)

        cap_reg = _cloned_registry_with_sb120_trusted()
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
        self.assertEqual(len(records), 2)

        choice_reg = default_semantic_choice_registry()
        self.assertIsNotNone(choice_reg.handler_for_operation(KAIMA_OP))
        self.assertIsNotNone(choice_reg.handler_for_operation(KOSEI_COMBAT_DAMAGE_OP))
        self.assertIn(KAIMA_OP, P2_B3_60_OPS)
        self.assertIn(KOSEI_STATIC_OP, P2_B3_60_OPS)
        self.assertIn(KOSEI_COMBAT_DAMAGE_OP, P2_B3_60_OPS)

    def test_kaima_end_step_goads_matching_creatures_and_adds_counters_p2_sb_120(self) -> None:
        engine = _make_engine(self.db)
        kaima = _spawn_permanent(
            engine,
            self.db,
            object_id="kaima-1",
            ref="kaima-ref",
            name=KAIMA_NAME,
            controller="p1",
        )
        # Two opponent creatures enchanted by Auras p1 controls
        opp_c1 = _spawn_permanent(
            engine,
            self.db,
            object_id="opp-c1",
            ref="opp-c1-ref",
            name="Grizzly Bears",
            controller="p2",
        )
        opp_c2 = _spawn_permanent(
            engine,
            self.db,
            object_id="opp-c2",
            ref="opp-c2-ref",
            name="Runeclaw Bear",
            controller="p3",
        )
        # Opponent creature enchanted by p2's own Aura (should NOT be goaded)
        opp_c3 = _spawn_permanent(
            engine,
            self.db,
            object_id="opp-c3",
            ref="opp-c3-ref",
            name="Grizzly Bears",
            controller="p2",
        )
        # Own creature enchanted by p1's Aura (should NOT be goaded)
        own_c = _spawn_permanent(
            engine,
            self.db,
            object_id="own-c",
            ref="own-c-ref",
            name="Grizzly Bears",
            controller="p1",
        )
        # Auras
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-p1-1",
            ref="aura-p1-1-ref",
            name="Rancor",
            controller="p1",
            attached_to=opp_c1.object_id,
        )
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-p1-2",
            ref="aura-p1-2-ref",
            name="Rancor",
            controller="p1",
            attached_to=opp_c2.object_id,
        )
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-p2-1",
            ref="aura-p2-1-ref",
            name="Rancor",
            controller="p2",
            attached_to=opp_c3.object_id,
        )
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-p1-own",
            ref="aura-p1-own-ref",
            name="Rancor",
            controller="p1",
            attached_to=own_c.object_id,
        )

        matched = find_aura_enchanted_opponent_creatures(engine, "p1")
        self.assertEqual([c.ref for c in matched], ["opp-c1-ref", "opp-c2-ref"])

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(KAIMA_OP)
        prep = handler.prepare(
            {
                "op": KAIMA_OP,
                "p2_b3_60_version": 1,
                "_actor": "p1",
                "_source_ref": kaima.ref,
            },
            SimpleNamespace(actor="p1"),
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, result = execute_p2_b3_60_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(result["goaded_refs"], ("opp-c1-ref", "opp-c2-ref"))
        self.assertEqual(result["counters_placed"], 2)
        self.assertEqual(kaima.counters.get("+1/+1"), 2)
        self.assertTrue(any(d.player == "p1" for d in opp_c1.goaded_by))
        self.assertTrue(any(d.player == "p1" for d in opp_c2.goaded_by))
        self.assertEqual(len(opp_c3.goaded_by), 0)
        self.assertEqual(len(own_c.goaded_by), 0)

        # Re-running while already goaded by p1 marks them redundant and adds 0 counters
        _, second = execute_p2_b3_60_intent(
            engine,
            KaimaEndStepGoadIntent(actor="p1", source_ref=kaima.ref),
        )
        self.assertEqual(second["goaded_refs"], ())
        self.assertEqual(second["redundant_refs"], ("opp-c1-ref", "opp-c2-ref"))
        self.assertEqual(second["counters_placed"], 0)
        self.assertEqual(kaima.counters.get("+1/+1"), 2)

    def test_kaima_no_matching_creatures_adds_no_counters_p2_sb_120(self) -> None:
        engine = _make_engine(self.db)
        kaima = _spawn_permanent(
            engine,
            self.db,
            object_id="kaima-1",
            ref="kaima-ref",
            name=KAIMA_NAME,
            controller="p1",
        )
        _, result = execute_p2_b3_60_intent(
            engine,
            KaimaEndStepGoadIntent(actor="p1", source_ref=kaima.ref),
        )
        self.assertEqual(result["goaded_refs"], ())
        self.assertEqual(result["counters_placed"], 0)
        self.assertEqual(kaima.counters.get("+1/+1", 0), 0)

    def test_kosei_condition_requires_all_three_p2_sb_120(self) -> None:
        engine = _make_engine(self.db)
        kosei = _spawn_permanent(
            engine,
            self.db,
            object_id="kosei-1",
            ref="kosei-ref",
            name=KOSEI_NAME,
            controller="p1",
        )
        status0 = kosei_condition_status(engine, kosei)
        self.assertFalse(status0["active"])
        self.assertFalse(kosei_condition_met(engine, kosei))

        # Add Aura only
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-1",
            ref="aura-1-ref",
            name="Rancor",
            controller="p1",
            attached_to=kosei.object_id,
        )
        self.assertFalse(kosei_condition_met(engine, kosei))

        # Add Equipment only (+ Aura, still missing counter)
        _spawn_permanent(
            engine,
            self.db,
            object_id="equip-1",
            ref="equip-1-ref",
            name="Bonesplitter",
            controller="p1",
            attached_to=kosei.object_id,
        )
        self.assertFalse(kosei_condition_met(engine, kosei))

        # Add counter -> now all three conditions are met
        kosei.counters["+1/+1"] = 1
        status = kosei_condition_status(engine, kosei)
        self.assertTrue(status["enchanted"])
        self.assertTrue(status["equipped"])
        self.assertTrue(status["has_counter"])
        self.assertTrue(status["active"])
        self.assertTrue(kosei_condition_met(engine, kosei))

    def test_kosei_combat_damage_draws_and_damages_other_opponents_p2_sb_120(self) -> None:
        engine = _make_engine(self.db)
        kosei = _spawn_permanent(
            engine,
            self.db,
            object_id="kosei-1",
            ref="kosei-ref",
            name=KOSEI_NAME,
            controller="p1",
            counters={"+1/+1": 1},
        )
        _spawn_permanent(
            engine,
            self.db,
            object_id="aura-1",
            ref="aura-1-ref",
            name="Rancor",
            controller="p1",
            attached_to=kosei.object_id,
        )
        _spawn_permanent(
            engine,
            self.db,
            object_id="equip-1",
            ref="equip-1-ref",
            name="Bonesplitter",
            controller="p1",
            attached_to=kosei.object_id,
        )
        p1_hand_before = len(engine.state.players["p1"].zones["hand"])
        p2_life_before = engine.state.players["p2"].life
        p3_life_before = engine.state.players["p3"].life

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(KOSEI_COMBAT_DAMAGE_OP)
        bound = bind_p2_b3_60_effect(
            engine,
            SimpleNamespace(
                controller="p1",
                source_ref=kosei.ref,
                event_details={"damaged_player": "p2", "amount": 3},
            ),
            {"op": KOSEI_COMBAT_DAMAGE_OP, "p2_b3_60_version": 1},
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, SimpleNamespace(actor="p1"))
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        actor, result = execute_p2_b3_60_intent(engine, prep.preparation_intents[0])

        self.assertEqual(actor, "p1")
        self.assertTrue(result["triggered"])
        self.assertEqual(result["cards_drawn"], 3)
        self.assertEqual(result["damage_by_opponent"], {"p3": 3})
        self.assertEqual(
            len(engine.state.players["p1"].zones["hand"]),
            p1_hand_before + 3,
        )
        # Damaged opponent p2 does NOT take the extra trigger damage; p3 does
        self.assertEqual(engine.state.players["p2"].life, p2_life_before)
        self.assertEqual(engine.state.players["p3"].life, p3_life_before - 3)

    def test_kosei_combat_damage_skipped_when_inactive_or_invalid_p2_sb_120(self) -> None:
        engine = _make_engine(self.db)
        kosei = _spawn_permanent(
            engine,
            self.db,
            object_id="kosei-1",
            ref="kosei-ref",
            name=KOSEI_NAME,
            controller="p1",
        )
        p1_hand_before = len(engine.state.players["p1"].zones["hand"])
        p3_life_before = engine.state.players["p3"].life

        _, inactive = execute_p2_b3_60_intent(
            engine,
            KoseiCombatDamageIntent(
                actor="p1",
                source_ref=kosei.ref,
                damaged_player="p2",
                amount=4,
            ),
        )
        self.assertFalse(inactive["triggered"])
        self.assertEqual(inactive["skipped_reason"], "condition_not_met")
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), p1_hand_before)
        self.assertEqual(engine.state.players["p3"].life, p3_life_before)

        _, zero_dmg = execute_p2_b3_60_intent(
            engine,
            KoseiCombatDamageIntent(
                actor="p1",
                source_ref=kosei.ref,
                damaged_player="p2",
                amount=0,
            ),
        )
        self.assertFalse(zero_dmg["triggered"])
        self.assertEqual(zero_dmg["skipped_reason"], "zero_damage")

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(KAIMA_OP)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {"op": KAIMA_OP, "p2_b3_60_version": 99, "_actor": "p1", "_source_ref": "x"},
                SimpleNamespace(actor="p1"),
            )


if __name__ == "__main__":
    unittest.main()
