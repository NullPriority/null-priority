"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-170`` (``p2-b4-50``).

Covers 2 cards:
1. Fiery Justice (``333809cb-e196-45f2-8a67-31374438e56e``)
   - ``Fiery Justice deals 5 damage divided as you choose among any number of
     targets. Target opponent gains 5 life.``
2. Fireball (``aa7714b0-2bfb-458a-8ebf-37ec2c53383e``)
   - ``This spell costs {1} more to cast for each target beyond the first.``
   - ``Fireball deals X damage divided evenly, rounded down, among any number
     of targets.``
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
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError
from quorune.semantic_choices.damage_removal_15_choices import (
    FieryJusticeChoiceHandler,
    FireballAdditionalCostChoiceHandler,
    FireballDamageChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_fiery_fireball_runtime import (
    FIERY_JUSTICE_CAPABILITY,
    FIERY_JUSTICE_EVENT,
    FIERY_JUSTICE_FIZZLE_EVENT,
    FIERY_JUSTICE_HANDLER_ID,
    FIERY_JUSTICE_NAME,
    FIERY_JUSTICE_OP,
    FIERY_JUSTICE_ORACLE_ID,
    FIERY_JUSTICE_STATS_KEY,
    FIERY_JUSTICE_TEMPLATE_ID,
    FIREBALL_COST_CAPABILITY,
    FIREBALL_COST_EVENT,
    FIREBALL_COST_HANDLER_ID,
    FIREBALL_COST_OP,
    FIREBALL_COST_STATS_KEY,
    FIREBALL_COST_TEMPLATE_ID,
    FIREBALL_DAMAGE_CAPABILITY,
    FIREBALL_DAMAGE_EVENT,
    FIREBALL_DAMAGE_HANDLER_ID,
    FIREBALL_DAMAGE_OP,
    FIREBALL_DAMAGE_TEMPLATE_ID,
    FIREBALL_FIZZLE_EVENT,
    FIREBALL_NAME,
    FIREBALL_ORACLE_ID,
    FIREBALL_STATS_KEY,
    P2_B4_50_INTENT_TYPES,
    P2_B4_50_OPS,
    FieryJusticeResolveIntent,
    FireballAdditionalCostIntent,
    FireballResolveIntent,
    bind_p2_b4_50_effect,
    execute_p2_b4_50_intent,
    fireball_additional_generic_cost,
    fireball_per_target_damage,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=entries, commanders=[commander])


def _build_engine(seed: int = 170) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    d1 = _make_deck("P1", "Grizzly Bears", [("Mountain", 99)])
    d2 = _make_deck("P2", "Hill Giant", [("Plains", 99)])
    engine = CommanderEngine.create(
        db,
        {"p1": d1, "p2": d2},
        first_player="p1",
        config=GameConfig(seed=seed),
    )
    return db, engine


def _place_permanent(
    db: CardDatabase,
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    name: str,
    controller: str,
    zone: str = "battlefield",
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = db.lookup(name)
    inst = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        marked_damage=0,
        annotations={"type_line": rec.type_line},
        zone=zone,
        owner=controller,
        controller=controller,
    )
    if counters:
        inst.counters = dict(counters)
    engine.state.cards[object_id] = inst
    zlist = engine.state.players[controller].zones.setdefault(zone, [])
    if object_id not in zlist:
        zlist.append(object_id)
    return inst


class TestP2SB170(unittest.TestCase):
    def test_wire_spec_registration_and_oracle_ids_p2_sb_170(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        fj_rec = db.lookup(FIERY_JUSTICE_NAME)
        fb_rec = db.lookup(FIREBALL_NAME)
        self.assertEqual(fj_rec.oracle_id, FIERY_JUSTICE_ORACLE_ID)
        self.assertEqual(fb_rec.oracle_id, FIREBALL_ORACLE_ID)

        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_50.json")
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b4_50:p2-b4-50-fiery-justice", sources)
        self.assertIn("p2_wire_specs.p2_b4_50:p2-b4-50-fireball", sources)

        registry = default_semantic_choice_registry()
        for op in P2_B4_50_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_type in P2_B4_50_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        fj_ir = compile_oracle_card(fj_rec)
        self.assertEqual(len(fj_ir.faces[0].nodes), 1)
        self.assertEqual(fj_ir.faces[0].nodes[0].template_id, FIERY_JUSTICE_TEMPLATE_ID)
        self.assertEqual(
            fj_ir.faces[0].nodes[0].effects[0]["op"],
            FIERY_JUSTICE_OP,
        )

        fb_ir = compile_oracle_card(fb_rec)
        self.assertEqual(len(fb_ir.faces[0].nodes), 2)
        self.assertEqual(fb_ir.faces[0].nodes[0].template_id, FIREBALL_COST_TEMPLATE_ID)
        self.assertEqual(fb_ir.faces[0].nodes[1].template_id, FIREBALL_DAMAGE_TEMPLATE_ID)

    def test_stack_effect_binding_p2_sb_170(self) -> None:
        db, engine = _build_engine()
        fj_card = _place_permanent(
            db, engine, object_id="fj-1", ref="ref-fj-1", name=FIERY_JUSTICE_NAME, controller="p1", zone="stack"
        )
        fb_card = _place_permanent(
            db, engine, object_id="fb-1", ref="ref-fb-1", name=FIREBALL_NAME, controller="p1", zone="stack"
        )

        fj_item = SimpleNamespace(
            stack_id="1",
            controller="p1",
            source_object_id=fj_card.object_id,
            card_object_id=fj_card.object_id,
            context={
                "damage_division": {"p2": 3, "ref-bear": 2},
                "life_gain_opponent": "p2",
                "effects": [{"op": FIERY_JUSTICE_OP, "p2_b4_50_version": 1}],
            },
        )
        _, bound_fj = _bind_original_occurrence_result(
            engine, fj_item, {"op": FIERY_JUSTICE_OP, "p2_b4_50_version": 1}
        )
        self.assertEqual(bound_fj["_actor"], "p1")
        self.assertEqual(bound_fj["_source_ref"], "ref-fj-1")
        self.assertEqual(bound_fj["life_gain_opponent"], "p2")

        fb_item = SimpleNamespace(
            stack_id="2",
            controller="p1",
            source_object_id=fb_card.object_id,
            card_object_id=fb_card.object_id,
            context={
                "x_value": 5,
                "target_keys": ("p2", "ref-bear"),
                "target_count": 2,
                "effects": [{"op": FIREBALL_DAMAGE_OP, "p2_b4_50_version": 1}],
            },
        )
        bound_fb = bind_p2_b4_50_effect(
            engine, fb_item, {"op": FIREBALL_DAMAGE_OP, "p2_b4_50_version": 1}
        )
        assert bound_fb is not None
        self.assertEqual(bound_fb["x_value"], 5)
        self.assertEqual(bound_fb["target_keys"], ("p2", "ref-bear"))
        self.assertEqual(bound_fb["target_count"], 2)

    def test_fiery_justice_divided_damage_and_life_gain_p2_sb_170(self) -> None:
        db, engine = _build_engine()
        bear = _place_permanent(
            db, engine, object_id="c-bear", ref="ref-bear", name="Grizzly Bears", controller="p2"
        )
        jace = _place_permanent(
            db,
            engine,
            object_id="pw-jace",
            ref="ref-jace",
            name="Jace Beleren",
            controller="p2",
            counters={"loyalty": 3},
        )
        p2_start = engine.state.players["p2"].life

        handler = FieryJusticeChoiceHandler()
        prep = handler.prepare(
            {
                "op": FIERY_JUSTICE_OP,
                "p2_b4_50_version": 1,
                "_actor": "p1",
                "_source_ref": "ref-fj",
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn("p2", prep.request.choice.legal_refs)

        completion = handler.complete(
            prep.continuation_effect,
            {
                "life_gain_opponent": "p2",
                "damage_division": {"p2": 2, bear.ref: 2, jace.ref: 1},
            },
            engine,
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, FieryJusticeResolveIntent)

        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        # p2 took 2 damage and gained 5 life -> net +3.
        self.assertEqual(engine.state.players["p2"].life, p2_start + 3)
        self.assertEqual(bear.marked_damage, 2)
        self.assertEqual(jace.counters["loyalty"], 2)
        self.assertEqual(len(engine.state.players["p1"].stats[FIERY_JUSTICE_STATS_KEY]), 1)
        self.assertTrue(
            any(getattr(ev, "code", None) == FIERY_JUSTICE_EVENT for ev in engine.state.events)
        )

    def test_fiery_justice_validation_and_partial_fizzle_p2_sb_170(self) -> None:
        db, engine = _build_engine()
        bear = _place_permanent(
            db, engine, object_id="c-bear", ref="ref-bear", name="Grizzly Bears", controller="p2"
        )
        giant = _place_permanent(
            db, engine, object_id="c-giant", ref="ref-giant", name="Hill Giant", controller="p2"
        )
        handler = FieryJusticeChoiceHandler()

        # Sum != 5 rejected.
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": FIERY_JUSTICE_OP,
                    "p2_b4_50_version": 1,
                    "_actor": "p1",
                    "_source_ref": "ref-fj",
                    "damage_division": {bear.ref: 2, giant.ref: 2},
                    "life_gain_opponent": "p2",
                },
                engine,
            )

        # Zero damage to a chosen target rejected (CR 601.2d).
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": FIERY_JUSTICE_OP,
                    "p2_b4_50_version": 1,
                    "_actor": "p1",
                    "_source_ref": "ref-fj",
                    "damage_division": {bear.ref: 5, giant.ref: 0},
                    "life_gain_opponent": "p2",
                },
                engine,
            )

        # Controller cannot be targeted for opponent life gain.
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": FIERY_JUSTICE_OP,
                    "p2_b4_50_version": 1,
                    "_actor": "p1",
                    "_source_ref": "ref-fj",
                    "damage_division": {bear.ref: 5},
                    "life_gain_opponent": "p1",
                },
                engine,
            )

        # Partial illegality (CR 608.2b): giant leaves battlefield before resolution.
        p2_start = engine.state.players["p2"].life
        prep = handler.prepare(
            {
                "op": FIERY_JUSTICE_OP,
                "p2_b4_50_version": 1,
                "_actor": "p1",
                "_source_ref": "ref-fj",
                "damage_division": {bear.ref: 2, giant.ref: 3},
                "life_gain_opponent": "p2",
            },
            engine,
        )
        giant.zone = "graveyard"
        _, details = execute_p2_b4_50_intent(engine, prep.preparation_intents[0])
        self.assertFalse(details["fizzled"])
        # Damage is NOT re-divided: bear still takes only 2.
        self.assertEqual(bear.marked_damage, 2)
        self.assertEqual(giant.marked_damage, 0)
        self.assertEqual(details["illegal_damage_targets"], [giant.ref])
        self.assertEqual(engine.state.players["p2"].life, p2_start + 5)

        # Full fizzle when all targets are illegal.
        bear.zone = "graveyard"
        engine.state.players["p2"].in_game = False
        fizzle_intent = FieryJusticeResolveIntent(
            actor="p1",
            source_ref="ref-fj-2",
            damage_division=((bear.ref, 5),),
            life_gain_opponent="p2",
            turn_sequence=1,
        )
        _, fizzle_details = execute_p2_b4_50_intent(engine, fizzle_intent)
        self.assertTrue(fizzle_details["fizzled"])
        self.assertEqual(fizzle_details["life_gained"], 0)
        self.assertTrue(
            any(getattr(ev, "code", None) == FIERY_JUSTICE_FIZZLE_EVENT for ev in engine.state.events)
        )

    def test_fireball_cost_and_even_rounded_down_damage_p2_sb_170(self) -> None:
        self.assertEqual(fireball_additional_generic_cost(0), 0)
        self.assertEqual(fireball_additional_generic_cost(1), 0)
        self.assertEqual(fireball_additional_generic_cost(2), 1)
        self.assertEqual(fireball_additional_generic_cost(4), 3)

        self.assertEqual(fireball_per_target_damage(5, 0), 0)
        self.assertEqual(fireball_per_target_damage(5, 2), 2)
        self.assertEqual(fireball_per_target_damage(3, 2), 1)
        self.assertEqual(fireball_per_target_damage(7, 3), 2)

        db, engine = _build_engine()
        bear = _place_permanent(
            db, engine, object_id="c-bear", ref="ref-bear", name="Grizzly Bears", controller="p2"
        )
        giant = _place_permanent(
            db, engine, object_id="c-giant", ref="ref-giant", name="Hill Giant", controller="p2"
        )

        # Cost handler (3 targets -> +{2} additional generic).
        cost_handler = FireballAdditionalCostChoiceHandler()
        cost_prep = cost_handler.prepare(
            {
                "op": FIREBALL_COST_OP,
                "p2_b4_50_version": 1,
                "_actor": "p1",
                "_source_ref": "ref-fb",
                "x_value": 5,
                "target_keys": ("p2", bear.ref, giant.ref),
            },
            engine,
        )
        self.assertIsNone(cost_prep.request)
        cost_intent = cost_prep.preparation_intents[0]
        self.assertIsInstance(cost_intent, FireballAdditionalCostIntent)
        self.assertEqual(cost_intent.additional_generic, 2)
        _, cost_details = execute_creation_intent(engine, cost_intent)
        self.assertEqual(cost_details["additional_generic"], 2)
        self.assertEqual(cost_details["total_generic_cost"], 7)
        self.assertEqual(len(engine.state.players["p1"].stats[FIREBALL_COST_STATS_KEY]), 1)
        self.assertTrue(
            any(getattr(ev, "code", None) == FIREBALL_COST_EVENT for ev in engine.state.events)
        )

        # Damage handler: X=5 among 2 targets -> 2 damage each (1 rounded away).
        p2_start = engine.state.players["p2"].life
        dmg_handler = FireballDamageChoiceHandler()
        dmg_prep = dmg_handler.prepare(
            {
                "op": FIREBALL_DAMAGE_OP,
                "p2_b4_50_version": 1,
                "_actor": "p1",
                "_source_ref": "ref-fb",
                "x_value": 5,
            },
            engine,
        )
        self.assertIsNotNone(dmg_prep.request)
        dmg_comp = dmg_handler.complete(
            dmg_prep.continuation_effect,
            {"target_keys": ("p2", bear.ref)},
            engine,
        )
        dmg_intent = dmg_comp.intents[0]
        self.assertIsInstance(dmg_intent, FireballResolveIntent)
        _, dmg_details = execute_creation_intent(engine, dmg_intent)
        self.assertFalse(dmg_details["fizzled"])
        self.assertEqual(dmg_details["per_target_damage"], 2)
        self.assertEqual(engine.state.players["p2"].life, p2_start - 2)
        self.assertEqual(bear.marked_damage, 2)
        self.assertEqual(len(engine.state.players["p1"].stats[FIREBALL_STATS_KEY]), 1)
        self.assertTrue(
            any(getattr(ev, "code", None) == FIREBALL_DAMAGE_EVENT for ev in engine.state.events)
        )

        # Partial illegality: X=6 across 2 targets -> 3 each even if giant leaves before resolution.
        giant.zone = "graveyard"
        partial_intent = FireballResolveIntent(
            actor="p1",
            source_ref="ref-fb-2",
            x_value=6,
            target_keys=(bear.ref, giant.ref),
            turn_sequence=1,
        )
        _, partial_details = execute_p2_b4_50_intent(engine, partial_intent)
        self.assertFalse(partial_details["fizzled"])
        self.assertEqual(partial_details["per_target_damage"], 3)
        self.assertEqual(bear.marked_damage, 5)
        self.assertEqual(giant.marked_damage, 0)
        self.assertEqual(partial_details["illegal_targets"], [giant.ref])

        # 0 targets: resolves cleanly with 0 damage.
        zero_intent = FireballResolveIntent(
            actor="p1",
            source_ref="ref-fb-3",
            x_value=5,
            target_keys=(),
            turn_sequence=1,
        )
        _, zero_details = execute_p2_b4_50_intent(engine, zero_intent)
        self.assertFalse(zero_details["fizzled"])
        self.assertEqual(zero_details["per_target_damage"], 0)

        # Full fizzle when all targets are illegal.
        bear.zone = "graveyard"
        fizzle_intent = FireballResolveIntent(
            actor="p1",
            source_ref="ref-fb-4",
            x_value=5,
            target_keys=(bear.ref, giant.ref),
            turn_sequence=1,
        )
        _, fizzle_details = execute_p2_b4_50_intent(engine, fizzle_intent)
        self.assertTrue(fizzle_details["fizzled"])
        self.assertTrue(
            any(getattr(ev, "code", None) == FIREBALL_FIZZLE_EVENT for ev in engine.state.events)
        )


if __name__ == "__main__":
    unittest.main()
