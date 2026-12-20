"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-139`` (``p2-b4-19``).

Covers 2 cards:
1. Wild Endeavor (``2c4ee0df-e720-475b-aa04-e6394f3d708f``)
   - ``Roll two d4 and choose one result. Create a number of 3/3 green Beast
     creature tokens equal to that result. Then search your library for a
     number of basic land cards equal to the other result, put them onto the
     battlefield tapped, then shuffle.``
2. Geometric Nexus (``935bcf49-ec8b-4ad6-b12d-77dc7cccf1d4``)
   - ``Whenever a player casts an instant or sorcery spell, put a number of
     charge counters on this artifact equal to that spell's mana value.``
   - ``{6}, {T}, Remove all charge counters from this artifact: Create a 0/0
     green and blue Fractal creature token. Put X +1/+1 counters on it, where
     X is the number of charge counters removed this way.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_tokens_counters_13_runtime import (
    BEAST_TOKEN_NAME,
    FRACTAL_TOKEN_NAME,
    GEOMETRIC_NEXUS_CHARGE_CAPABILITY,
    GEOMETRIC_NEXUS_CHARGE_EVENT,
    GEOMETRIC_NEXUS_CHARGE_OP,
    GEOMETRIC_NEXUS_FRACTAL_CAPABILITY,
    GEOMETRIC_NEXUS_FRACTAL_EVENT,
    GEOMETRIC_NEXUS_FRACTAL_OP,
    GEOMETRIC_NEXUS_NAME,
    GEOMETRIC_NEXUS_ORACLE_ID,
    P2_B4_19_INTENT_TYPES,
    P2_B4_19_OPS,
    WILD_ENDEAVOR_CAPABILITY,
    WILD_ENDEAVOR_DIE_ROLLED_EVENT,
    WILD_ENDEAVOR_DIE_ROLL_ANNOTATION,
    WILD_ENDEAVOR_EVENT,
    WILD_ENDEAVOR_NAME,
    WILD_ENDEAVOR_OP,
    WILD_ENDEAVOR_ORACLE_ID,
    GeometricNexusChargeTriggerIntent,
    GeometricNexusFractalIntent,
    WildEndeavorIntent,
    activate_geometric_nexus_cost,
    bind_p2_b4_19_effect,
    legal_basic_land_library_refs,
    roll_wild_endeavor_two_d4,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_19.json"


def _make_engine(seed: int = 139) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="Alpha",
        entries=[
            DeckEntry("Wild Endeavor", 1, "mainboard"),
            DeckEntry("Geometric Nexus", 1, "mainboard"),
            DeckEntry("Forest", 10, "mainboard"),
            DeckEntry("Mountain", 4, "mainboard"),
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
        ],
        commanders=["Isamaru, Hound of Konda"],
    )
    deck_b = DeckDefinition(
        name="Beta",
        entries=[
            DeckEntry("Plains", 15, "mainboard"),
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
        ],
        commanders=["Isamaru, Hound of Konda"],
    )
    engine = CommanderEngine.create(
        db,
        {"P1": deck_a, "P2": deck_b},
        first_player="P1",
        config=GameConfig(seed=seed),
    )
    return db, engine


def _place_on_battlefield(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    owner: str,
    card_name: str,
    ref: str,
    object_id: str,
) -> CardInstance:
    rec = db.lookup(card_name)
    assert rec is not None, f"Missing card in pinned DB: {card_name}"
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        marked_damage=0,
        annotations={},
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[owner].zones["battlefield"].append(card.object_id)
    return card


def _add_basic_lands_to_library(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    owner: str,
    land_name: str,
    count: int,
    prefix: str,
) -> list[CardInstance]:
    rec = db.lookup(land_name)
    assert rec is not None
    added: list[CardInstance] = []
    for idx in range(count):
        oid = f"{prefix}-{idx}"
        ref = f"{prefix}-ref-{idx}"
        card = CardInstance(
            object_id=oid,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            owner=owner,
            controller=owner,
            zone="library",
            marked_damage=0,
            annotations={"type_line": rec.type_line},
        )
        engine.state.cards[oid] = card
        engine.state.players[owner].zones["library"].append(oid)
        added.append(card)
    return added


class P2Sb139Tests(unittest.TestCase):
    def test_wire_spec_and_registrations_p2_sb_139(self) -> None:
        raw = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        handlers = raw["handlers"]
        self.assertEqual(len(handlers), 2)
        for handler in handlers:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_names = {name for h in loaded for name in h.face_names}
        self.assertIn(WILD_ENDEAVOR_NAME, loaded_names)
        self.assertIn(GEOMETRIC_NEXUS_NAME, loaded_names)

        registry = default_semantic_choice_registry()
        for op in P2_B4_19_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B4_19_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_wild_endeavor_two_stage_choice_and_resolution_p2_sb_139(self) -> None:
        db, engine = _make_engine(seed=139)
        self.assertEqual(db.lookup(WILD_ENDEAVOR_NAME).oracle_id, WILD_ENDEAVOR_ORACLE_ID)

        added_lands = _add_basic_lands_to_library(
            engine, db, owner="P1", land_name="Forest", count=4, prefix="we-forest"
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(WILD_ENDEAVOR_OP)

        # Verify deterministic two d4 roll
        r_a = roll_wild_endeavor_two_d4(engine, seat="P1", source_ref="we-src-1")
        r_b = roll_wild_endeavor_two_d4(engine, seat="P1", source_ref="we-src-1")
        self.assertEqual(r_a, r_b)
        self.assertEqual(len(r_a), 2)
        for val in r_a:
            self.assertTrue(1 <= val <= 4)

        effect = {
            "op": WILD_ENDEAVOR_OP,
            "p2_b4_19_version": 1,
            "player": "P1",
            "_actor": "P1",
            "_source_ref": "we-src-1",
            "_die_results": [3, 2],
        }
        ctx = SimpleNamespace(state=engine.state, db=db, actor="P1")

        # Stage 1: choose which result creates Beast tokens
        prep1 = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        comp1 = handler.complete(prep1.continuation_effect, ctx, {"chosen_index": 0})
        self.assertEqual(len(comp1.prepend_effects), 1)
        next_effect = comp1.prepend_effects[0]
        self.assertEqual(next_effect["_chosen_index"], 0)

        # Stage 2: search library for up to 2 basic land cards
        prep2 = handler.prepare(next_effect, ctx)
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.maximum, 2)

        chosen_land_refs = tuple(c.ref for c in added_lands[:2])
        comp2 = handler.complete(
            prep2.continuation_effect,
            ctx,
            {"selected_land_refs": list(chosen_land_refs)},
        )
        self.assertEqual(len(comp2.intents), 1)
        intent = comp2.intents[0]
        self.assertIsInstance(intent, WildEndeavorIntent)
        self.assertEqual(intent.beast_count, 3)
        self.assertEqual(intent.land_count_limit, 2)

        # Reject selecting more lands than allowed
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep2.continuation_effect,
                ctx,
                {"selected_land_refs": [c.ref for c in added_lands[:3]]},
            )

        # Execute intent
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["beast_count"], 3)
        self.assertEqual(len(details["created_token_refs"]), 3)
        self.assertEqual(len(details["moved_land_refs"]), 2)
        self.assertTrue(details["shuffled"])

        # Check created 3/3 green Beast tokens
        for tref in details["created_token_refs"]:
            tok = next(c for c in engine.state.cards.values() if c.ref == tref)
            self.assertEqual(tok.zone, "battlefield")
            self.assertEqual(tok.controller, "P1")
            self.assertEqual(tok.printed_name, BEAST_TOKEN_NAME)

        # Check moved basic lands entered tapped
        for lref in details["moved_land_refs"]:
            land = next(c for c in engine.state.cards.values() if c.ref == lref)
            self.assertEqual(land.zone, "battlefield")
            self.assertEqual(land.controller, "P1")
            self.assertTrue(land.tapped)

        # Check annotations and logged events
        die_anns = [
            a for a in engine.state.annotations
            if isinstance(a, dict) and a.get("kind") == WILD_ENDEAVOR_DIE_ROLL_ANNOTATION
        ]
        self.assertEqual(len(die_anns), 2)
        event_codes = [ev.code for ev in engine.state.events]
        self.assertEqual(event_codes.count(WILD_ENDEAVOR_DIE_ROLLED_EVENT), 2)
        self.assertIn(WILD_ENDEAVOR_EVENT, event_codes)

    def test_geometric_nexus_charge_trigger_and_fractal_activation_p2_sb_139(self) -> None:
        db, engine = _make_engine(seed=140)
        self.assertEqual(db.lookup(GEOMETRIC_NEXUS_NAME).oracle_id, GEOMETRIC_NEXUS_ORACLE_ID)

        nexus = _place_on_battlefield(
            engine,
            db,
            owner="P1",
            card_name=GEOMETRIC_NEXUS_NAME,
            ref="gn-ref-1",
            object_id="gn-oid-1",
        )
        registry = default_semantic_choice_registry()
        charge_handler = registry.handler_for_operation(GEOMETRIC_NEXUS_CHARGE_OP)
        fractal_handler = registry.handler_for_operation(GEOMETRIC_NEXUS_FRACTAL_OP)
        ctx = SimpleNamespace(state=engine.state, db=db, actor="P1")

        # Trigger 1: spell of mana value 3 adds 3 charge counters
        charge_effect = bind_p2_b4_19_effect(
            engine,
            SimpleNamespace(
                controller="P1",
                source_object_id=nexus.object_id,
                context={"source_ref": nexus.ref, "spell_ref": "spell-1", "mana_value": 3},
            ),
            {"op": GEOMETRIC_NEXUS_CHARGE_OP, "p2_b4_19_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(charge_effect)
        prep_c = charge_handler.prepare(charge_effect, ctx)
        self.assertIsInstance(prep_c.auto_continue, AutoContinue)
        comp_c = charge_handler.complete(prep_c.continuation_effect, ctx, None)
        self.assertIsInstance(comp_c.intents[0], GeometricNexusChargeTriggerIntent)
        _, det_c1 = execute_creation_intent(engine, comp_c.intents[0])
        self.assertEqual(det_c1["total_charge_counters"], 3)
        self.assertEqual(nexus.counters.get("charge"), 3)

        # Trigger 2: spell of mana value 2 adds 2 more charge counters (total 5)
        intent_c2 = GeometricNexusChargeTriggerIntent(
            actor="P1", source_ref=nexus.ref, mana_value=2, spell_ref="spell-2"
        )
        _, det_c2 = execute_creation_intent(engine, intent_c2)
        self.assertEqual(det_c2["total_charge_counters"], 5)
        self.assertEqual(nexus.counters.get("charge"), 5)

        # Pay activation cost: tap + remove all charge counters (X = 5)
        cost_summary = activate_geometric_nexus_cost(engine, "P1", nexus.ref)
        self.assertTrue(nexus.tapped)
        self.assertEqual(nexus.counters.get("charge"), 0)
        self.assertEqual(cost_summary["removed_charge_counters"], 5)

        # Resolve Fractal creation ability with X = 5
        fractal_effect = bind_p2_b4_19_effect(
            engine,
            SimpleNamespace(
                controller="P1",
                source_object_id=nexus.object_id,
                context={
                    "source_ref": nexus.ref,
                    "removed_charge_counters": cost_summary["removed_charge_counters"],
                },
            ),
            {"op": GEOMETRIC_NEXUS_FRACTAL_OP, "p2_b4_19_version": 1, "player": "$controller"},
        )
        prep_f = fractal_handler.prepare(fractal_effect, ctx)
        self.assertIsInstance(prep_f.auto_continue, AutoContinue)
        comp_f = fractal_handler.complete(prep_f.continuation_effect, ctx, None)
        self.assertIsInstance(comp_f.intents[0], GeometricNexusFractalIntent)
        _, det_f = execute_creation_intent(engine, comp_f.intents[0])
        self.assertEqual(det_f["removed_charge_counters"], 5)
        self.assertEqual(det_f["plus_one_counters"], 5)

        tok = next(c for c in engine.state.cards.values() if c.ref == det_f["token_ref"])
        self.assertEqual(tok.zone, "battlefield")
        self.assertEqual(tok.controller, "P1")
        self.assertEqual(tok.printed_name, FRACTAL_TOKEN_NAME)
        self.assertEqual(tok.counters.get("+1/+1"), 5)

        event_codes = [ev.code for ev in engine.state.events]
        self.assertEqual(event_codes.count(GEOMETRIC_NEXUS_CHARGE_EVENT), 2)
        self.assertIn(GEOMETRIC_NEXUS_FRACTAL_EVENT, event_codes)

    def test_bind_stack_effect_routes_p2_b4_19_ops_p2_sb_139(self) -> None:
        db, engine = _make_engine(seed=141)
        nexus = _place_on_battlefield(
            engine,
            db,
            owner="P1",
            card_name=GEOMETRIC_NEXUS_NAME,
            ref="gn-bind-ref",
            object_id="gn-bind-oid",
        )
        item = SimpleNamespace(
            controller="P1",
            source_object_id=nexus.object_id,
            context={"source_ref": nexus.ref, "mana_value": 4, "spell_ref": "s-4"},
            semantic_key=None,
            original_occurrence=None,
        )
        bound_pair = _bind_original_occurrence_result(
            engine,
            item,
            {"op": GEOMETRIC_NEXUS_CHARGE_OP, "p2_b4_19_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound_pair)
        _scoped_item, bound = bound_pair
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], nexus.ref)
        self.assertEqual(bound["_mana_value"], 4)


if __name__ == "__main__":
    unittest.main()
