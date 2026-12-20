"""Unit tests for P2 Stage B batch ``p2-sb-202`` (bundle ``p2-b5-22``).

Cards covered:
1. Marvel Boy, Noh-Varr (``7a315db3-e66c-4648-b7a0-5aef2ce9b580``)
2. Panther Pounce (``ead0820e-fc6b-4ab2-9110-048d6d53985d``)
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.continuous_effects import ContinuousEffectDuration, Layer
from quorune.carddb import CardDatabase
from tests.common import resolve_pinned_card_db
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, GameConfig
from quorune.model import CardInstance, Event, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_static_control_04_runtime import (
    MARVEL_BOY_EVENT,
    MARVEL_BOY_NAME,
    MARVEL_BOY_OP,
    MARVEL_BOY_ORACLE_ID,
    PANTHER_POUNCE_EVENT,
    PANTHER_POUNCE_NAME,
    PANTHER_POUNCE_OP,
    PANTHER_POUNCE_ORACLE_ID,
    PLUS_ONE_COUNTER_KEY,
    MarvelBoyCounterIntent,
    PantherPounceIntent,
    bind_p2_b5_22_effect,
    marvel_boy_trigger_matches,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_22.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_202.json"

_REMINDER_RE = re.compile(r"\s*\([^)]*\)")


def _strip_reminder(text: str) -> str:
    return _REMINDER_RE.sub("", text).strip()


def _make_engine(seed: int = 202) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="Deck A",
        entries=[
            DeckEntry(MARVEL_BOY_NAME, 1, "commander"),
            DeckEntry(PANTHER_POUNCE_NAME, 1, "mainboard"),
            DeckEntry("Plains", 10, "mainboard"),
            DeckEntry("Mountain", 10, "mainboard"),
        ],
        commanders=[MARVEL_BOY_NAME],
    )
    deck_b = DeckDefinition(
        name="Deck B",
        entries=[
            DeckEntry("Plains", 20, "mainboard"),
        ],
        commanders=[],
    )
    engine = CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b},
        first_player="p1",
        config=GameConfig(seed=seed),
    )
    return db, engine


def _place_battlefield_card(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
) -> CardInstance:
    data = db.lookup(name)
    oracle_id = data["oracle_id"] if isinstance(data, dict) else data.oracle_id
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations={},
        zone="battlefield",
        owner=owner,
        controller=controller or owner,
        tapped=tapped,
    )
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[card.controller].zones["battlefield"]
    if object_id not in zone_list:
        zone_list.append(object_id)
    return card


class TestP2Sb202(unittest.TestCase):
    def test_wire_spec_and_fragment_schema_p2_sb_202(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertIn(MARVEL_BOY_NAME, by_name)
        self.assertIn(PANTHER_POUNCE_NAME, by_name)

        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            card_data = db.lookup(handler["card_name"])
            oracle_text = card_data["oracle_text"] if isinstance(card_data, dict) else card_data.oracle_text
            expected_text = _strip_reminder(oracle_text)
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], expected_text)

        if FRAGMENT_PATH.exists():
            frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(frag["schema_version"], 1)
            self.assertEqual(frag["batch_id"], "p2-sb-202")
            self.assertNotIn("test_modules", frag)
            frag_ids = {c["name"]: c["oracle_id"] for c in frag["cards"]}
            self.assertEqual(frag_ids[MARVEL_BOY_NAME], MARVEL_BOY_ORACLE_ID)
            self.assertEqual(frag_ids[PANTHER_POUNCE_NAME], PANTHER_POUNCE_ORACLE_ID)

    def test_registry_and_stack_binding_p2_sb_202(self) -> None:
        registry = default_semantic_choice_registry()
        self.assertIn(MARVEL_BOY_OP, registry.operations)
        self.assertIn(PANTHER_POUNCE_OP, registry.operations)
        self.assertIsNotNone(registry.handler_for_operation(MARVEL_BOY_OP))
        self.assertIsNotNone(registry.handler_for_operation(PANTHER_POUNCE_OP))
        self.assertIn(MarvelBoyCounterIntent, CREATION_INTENT_TYPES)
        self.assertIn(PantherPounceIntent, CREATION_INTENT_TYPES)

        db, engine = _make_engine()
        marvel = _place_battlefield_card(
            engine,
            db,
            object_id="obj_mb_1",
            ref="ref_mb_1",
            name=MARVEL_BOY_NAME,
            owner="p1",
        )
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=MARVEL_BOY_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=marvel.object_id,
            card_object_id=None,
            context={"effects": [{"op": MARVEL_BOY_OP, "p2_b5_22_version": 1}]},
        )
        bound = bind_p2_b5_22_effect(
            engine,
            item,
            {"op": MARVEL_BOY_OP, "p2_b5_22_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], marvel.ref)
        self.assertEqual(bound["expected_logical_object_id"], marvel.logical_object_id)

    def test_marvel_boy_trigger_and_counter_placement_p2_sb_202(self) -> None:
        db, engine = _make_engine()
        marvel = _place_battlefield_card(
            engine,
            db,
            object_id="obj_mb_1",
            ref="ref_mb_1",
            name=MARVEL_BOY_NAME,
            owner="p1",
        )
        ally = _place_battlefield_card(
            engine,
            db,
            object_id="obj_ally_1",
            ref="ref_ally_1",
            name="Savannah Lions",
            owner="p1",
        )
        enemy = _place_battlefield_card(
            engine,
            db,
            object_id="obj_enemy_1",
            ref="ref_enemy_1",
            name="Savannah Lions",
            owner="p2",
        )

        # Matches another creature you control entering, not self or opponent's creature
        self.assertTrue(marvel_boy_trigger_matches(engine, marvel, entering_card=ally))
        self.assertFalse(marvel_boy_trigger_matches(engine, marvel, entering_card=marvel))
        self.assertFalse(marvel_boy_trigger_matches(engine, marvel, entering_card=enemy))

        # Matches controller activating power-up, not opponent
        self.assertTrue(
            marvel_boy_trigger_matches(
                engine, marvel, power_up_actor="p1", is_power_up=True
            )
        )
        self.assertFalse(
            marvel_boy_trigger_matches(
                engine, marvel, power_up_actor="p2", is_power_up=True
            )
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MARVEL_BOY_OP)
        prep = handler.prepare(
            {
                "op": MARVEL_BOY_OP,
                "p2_b5_22_version": 1,
                "_actor": "p1",
                "_source_ref": marvel.ref,
                "trigger_kind": "creature_enters",
                "trigger_ref": ally.ref,
            },
            SimpleNamespace(state=engine.state, actor="p1", card_db=db),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res1 = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertTrue(res1["counter_placed"])
        self.assertEqual(marvel.counters[PLUS_ONE_COUNTER_KEY], 1)

        # Power-up trigger adds second counter
        power_intent = MarvelBoyCounterIntent(
            actor="p1",
            source_ref=marvel.ref,
            expected_logical_object_id=marvel.logical_object_id,
            trigger_kind="power_up",
        )
        res2 = execute_creation_intent(engine, power_intent)
        self.assertTrue(res2["counter_placed"])
        self.assertEqual(marvel.counters[PLUS_ONE_COUNTER_KEY], 2)

        # Emitted Event dataclasses
        mb_events = [
            e for e in engine.state.events
            if isinstance(e, Event) and e.code == MARVEL_BOY_EVENT
        ]
        self.assertEqual(len(mb_events), 2)

        # CR 400.7 mismatch does not place counter
        stale_intent = MarvelBoyCounterIntent(
            actor="p1",
            source_ref=marvel.ref,
            expected_logical_object_id="stale-logical-id",
            trigger_kind="power_up",
        )
        res3 = execute_creation_intent(engine, stale_intent)
        self.assertFalse(res3["counter_placed"])
        self.assertEqual(marvel.counters[PLUS_ONE_COUNTER_KEY], 2)

    def test_panther_pounce_full_resolution_and_choice_p2_sb_202(self) -> None:
        db, engine = _make_engine()
        creature = _place_battlefield_card(
            engine,
            db,
            object_id="obj_cat_1",
            ref="ref_cat_1",
            name="Savannah Lions",
            owner="p1",
            tapped=True,
        )
        ctx = SimpleNamespace(state=engine.state, actor="p1", card_db=db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(PANTHER_POUNCE_OP)

        # Prompts for creature target when omitted
        prep_prompt = handler.prepare(
            {
                "op": PANTHER_POUNCE_OP,
                "p2_b5_22_version": 1,
                "_actor": "p1",
                "_source_ref": "stk_pp_1",
            },
            ctx,
        )
        self.assertIsNotNone(prep_prompt.request)
        self.assertIsInstance(prep_prompt.request.choice, ObjectChoice)
        self.assertIn(creature.ref, prep_prompt.request.choice.legal_refs)

        completion = handler.complete(
            prep_prompt.continuation_effect,
            {"target_player": "p2", "target_creature_ref": creature.ref},
            ctx,
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, PantherPounceIntent)

        before_effects = len(engine.state.continuous_effects)
        result = execute_creation_intent(engine, intent)
        self.assertFalse(result["fizzled"])
        self.assertTrue(result["investigated"])
        self.assertEqual(result["target_player"], "p2")
        self.assertEqual(len(result["clues_created"]), 1)
        self.assertTrue(result["pumped"])
        self.assertTrue(result["granted_flying"])
        self.assertTrue(result["untapped"])
        self.assertFalse(creature.tapped)

        # Clue token exists under p2's control
        clue_card = next(
            c for c in engine.state.cards.values() if c.ref == result["clues_created"][0]
        )
        self.assertEqual(clue_card.controller, "p2")
        self.assertEqual(clue_card.zone, "battlefield")
        self.assertIn(clue_card.printed_name, ("Clue", "Clue Token"))

        # Continuous effects committed: Layer 7c (+1/+0) and Layer 6 (Flying), UNTIL_END_OF_TURN
        added = engine.state.continuous_effects[before_effects:]
        self.assertEqual(len(added), 2)
        pt_fx = next(fx for fx in added if fx.layer == Layer.POWER_TOUGHNESS)
        ab_fx = next(fx for fx in added if fx.layer == Layer.ABILITY)
        self.assertEqual(pt_fx.sublayer, "7c")
        self.assertEqual(pt_fx.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(pt_fx.operations[0].op, "modify_power_toughness")
        self.assertEqual(tuple(pt_fx.operations[0].value), (1, 0))
        self.assertEqual(ab_fx.sublayer, "6")
        self.assertEqual(ab_fx.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(ab_fx.operations[0].op, "add_ability")
        self.assertEqual(ab_fx.operations[0].value, "Flying")

        pp_events = [
            e for e in engine.state.events
            if isinstance(e, Event) and e.code == PANTHER_POUNCE_EVENT
        ]
        self.assertEqual(len(pp_events), 1)

    def test_panther_pounce_partial_and_full_fizzle_p2_sb_202(self) -> None:
        db, engine = _make_engine()
        creature = _place_battlefield_card(
            engine,
            db,
            object_id="obj_cat_2",
            ref="ref_cat_2",
            name="Savannah Lions",
            owner="p1",
            tapped=True,
        )

        # Partial fizzle: creature logical_object_id changed, player still legal -> investigates only
        partial_intent = PantherPounceIntent(
            actor="p1",
            source_ref="stk_pp_2",
            target_player="p1",
            target_creature_ref=creature.ref,
            expected_creature_logical_object_id="old-id",
        )
        res_partial = execute_creation_intent(engine, partial_intent)
        self.assertFalse(res_partial["fizzled"])
        self.assertTrue(res_partial["investigated"])
        self.assertEqual(len(res_partial["clues_created"]), 1)
        self.assertFalse(res_partial["pumped"])
        self.assertFalse(res_partial["granted_flying"])
        self.assertFalse(res_partial["untapped"])
        self.assertTrue(creature.tapped)

        # Full fizzle: both targets illegal
        fizzle_intent = PantherPounceIntent(
            actor="p1",
            source_ref="stk_pp_3",
            target_player="nonexistent_seat",
            target_creature_ref="missing_ref",
        )
        res_fizzle = execute_creation_intent(engine, fizzle_intent)
        self.assertTrue(res_fizzle["fizzled"])
        self.assertFalse(res_fizzle["investigated"])
        self.assertEqual(res_fizzle["clues_created"], ())


if __name__ == "__main__":
    unittest.main()
