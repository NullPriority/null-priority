"""Stage B tests for P2 Batch 4 ``p2-sb-172`` (``p2-b4-52``):
- Marath, Will of the Wild
- Mayael the Anima
"""

from __future__ import annotations

import json
import pathlib
import unittest
from types import SimpleNamespace

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_tokens_counters_07_runtime import (
    MARATH_ACT_OP,
    MARATH_ETB_OP,
    MARATH_NAME,
    MARATH_ORACLE_ID,
    MAYAEL_NAME,
    MAYAEL_OP,
    MAYAEL_ORACLE_ID,
    P2_B4_52_OPS,
    bind_p2_b4_52_effect,
)

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_52.json"

BEARS_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
DREADMAW_ORACLE_ID = "08c7db90-c0cf-4482-b7ee-bb033e5996d2"
FOREST_ORACLE_ID = "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6"
MOUNTAIN_ORACLE_ID = "a3fb7228-e76b-4e96-a40e-20b5fed75685"
PLAINS_ORACLE_ID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"


def _make_engine() -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="DeckA",
        entries=(
            DeckEntry(name=MARATH_NAME, quantity=1, board="commander"),
            DeckEntry(name="Forest", quantity=33, board="mainboard"),
            DeckEntry(name="Mountain", quantity=33, board="mainboard"),
            DeckEntry(name="Plains", quantity=33, board="mainboard"),
        ),
        commanders=(MARATH_NAME,),
    )
    deck_b = DeckDefinition(
        name="DeckB",
        entries=(
            DeckEntry(name=MAYAEL_NAME, quantity=1, board="commander"),
            DeckEntry(name="Forest", quantity=33, board="mainboard"),
            DeckEntry(name="Mountain", quantity=33, board="mainboard"),
            DeckEntry(name="Plains", quantity=33, board="mainboard"),
        ),
        commanders=(MAYAEL_NAME,),
    )
    return CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b},
        first_player="p1",
        config=GameConfig(seed=172),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=controller or owner,
    )
    engine.state.cards[object_id] = card
    zlist = engine.state.players[owner].zones.setdefault(zone, [])
    if object_id not in zlist:
        zlist.append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(
        state=engine.state,
        card_db=engine.card_db,
        actor=actor,
    )


class TestP2Sb172(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_172(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handlers = spec["handlers"]
        self.assertEqual(len(handlers), 2)
        names = {h["card_name"] for h in handlers}
        self.assertEqual(names, {MARATH_NAME, MAYAEL_NAME})
        for h in handlers:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            for node in h["nodes"]:
                self.assertTrue(node["lowerable"])
                self.assertNotIn("oracle_id", node)

        registry = default_semantic_choice_registry()
        for op in P2_B4_52_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

    def test_marath_etb_counters_mana_spent_p2_sb_172(self) -> None:
        engine = _make_engine()
        marath = _add_card(
            engine,
            object_id="marath_1",
            ref="ref_marath_1",
            oracle_id=MARATH_ORACLE_ID,
            name=MARATH_NAME,
            zone="battlefield",
            owner="p1",
            annotations={"mana_spent_to_cast": 5},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MARATH_ETB_OP)
        item = StackItem(
            ref="stack_marath_etb",
            stack_id="stack_1",
            label=MARATH_NAME,
            kind="static_ability",
            controller="p1",
            source_object_id=marath.object_id,
            context={"effects": []},
        )
        bound = bind_p2_b4_52_effect(
            engine,
            item,
            {"op": MARATH_ETB_OP, "p2_b4_52_version": 1},
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, _ctx(engine, "p1"))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["counters_added"], 5)
        self.assertEqual(marath.counters["+1/+1"], 5)

    def test_marath_activated_counters_and_x_zero_rejected_p2_sb_172(self) -> None:
        engine = _make_engine()
        marath = _add_card(
            engine,
            object_id="marath_2",
            ref="ref_marath_2",
            oracle_id=MARATH_ORACLE_ID,
            name=MARATH_NAME,
            zone="battlefield",
            owner="p1",
        )
        marath.counters = {"+1/+1": 3}
        bears = _add_card(
            engine,
            object_id="bears_1",
            ref="ref_bears_1",
            oracle_id=BEARS_ORACLE_ID,
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
        )
        engine.state.players["p1"].mana_pool = {"C": 2}
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MARATH_ACT_OP)

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(
                {
                    "op": MARATH_ACT_OP,
                    "p2_b4_52_version": 1,
                    "_actor": "p1",
                    "_source_ref": marath.ref,
                    "mode": "counters",
                    "x_value": 0,
                },
                _ctx(engine, "p1"),
            )

        prep = handler.prepare(
            {
                "op": MARATH_ACT_OP,
                "p2_b4_52_version": 1,
                "_actor": "p1",
                "_source_ref": marath.ref,
                "mode": "counters",
                "x_value": 2,
            },
            _ctx(engine, "p1"),
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_ref": bears.ref}, _ctx(engine, "p1"))
        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertEqual(marath.counters["+1/+1"], 1)
        self.assertEqual(bears.counters["+1/+1"], 2)
        self.assertEqual(engine.state.players["p1"].mana_pool.get("C", 0), 0)

    def test_marath_activated_damage_and_token_p2_sb_172(self) -> None:
        engine = _make_engine()
        marath = _add_card(
            engine,
            object_id="marath_3",
            ref="ref_marath_3",
            oracle_id=MARATH_ORACLE_ID,
            name=MARATH_NAME,
            zone="battlefield",
            owner="p1",
        )
        marath.counters = {"+1/+1": 5}
        engine.state.players["p1"].mana_pool = {"C": 5}
        p2_life_before = engine.state.players["p2"].life
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MARATH_ACT_OP)

        # Damage mode targeting player
        prep_dmg = handler.prepare(
            {
                "op": MARATH_ACT_OP,
                "p2_b4_52_version": 1,
                "_actor": "p1",
                "_source_ref": marath.ref,
                "mode": "damage",
                "x_value": 2,
                "target_ref": "p2",
            },
            _ctx(engine, "p1"),
        )
        execute_creation_intent(engine, prep_dmg.preparation_intents[0])
        self.assertEqual(engine.state.players["p2"].life, p2_life_before - 2)
        self.assertEqual(marath.counters["+1/+1"], 3)

        # Token mode creates 3/3 green Elemental
        prep_tok = handler.prepare(
            {
                "op": MARATH_ACT_OP,
                "p2_b4_52_version": 1,
                "_actor": "p1",
                "_source_ref": marath.ref,
                "mode": "token",
                "x_value": 3,
            },
            _ctx(engine, "p1"),
        )
        _, tok_details = execute_creation_intent(engine, prep_tok.preparation_intents[0])
        self.assertTrue(tok_details["resolved"])
        self.assertEqual(marath.counters["+1/+1"], 0)
        tok_card = engine.state.cards[tok_details["token"]["object_id"]]
        self.assertEqual(tok_card.zone, "battlefield")
        self.assertEqual(tok_card.annotations["power"], 3)
        self.assertEqual(tok_card.annotations["toughness"], 3)
        self.assertEqual(tok_card.annotations["colors"], ["G"])
        self.assertIn("Elemental", tok_card.annotations["subtypes"])

    def test_mayael_top_five_put_creature_and_bottom_order_p2_sb_172(self) -> None:
        engine = _make_engine()
        mayael = _add_card(
            engine,
            object_id="mayael_1",
            ref="ref_mayael_1",
            oracle_id=MAYAEL_ORACLE_ID,
            name=MAYAEL_NAME,
            zone="battlefield",
            owner="p2",
        )
        lib = engine.state.players["p2"].zones["library"]
        lib.clear()

        base_land = _add_card(
            engine,
            object_id="lib_base",
            ref="ref_lib_base",
            oracle_id=FOREST_ORACLE_ID,
            name="Forest",
            zone="library",
            owner="p2",
        )
        bear = _add_card(
            engine,
            object_id="lib_bear",
            ref="ref_lib_bear",
            oracle_id=BEARS_ORACLE_ID,
            name="Grizzly Bears",
            zone="library",
            owner="p2",
        )
        f1 = _add_card(
            engine,
            object_id="lib_f1",
            ref="ref_lib_f1",
            oracle_id=FOREST_ORACLE_ID,
            name="Forest",
            zone="library",
            owner="p2",
        )
        m1 = _add_card(
            engine,
            object_id="lib_m1",
            ref="ref_lib_m1",
            oracle_id=MOUNTAIN_ORACLE_ID,
            name="Mountain",
            zone="library",
            owner="p2",
        )
        dread = _add_card(
            engine,
            object_id="lib_dread",
            ref="ref_lib_dread",
            oracle_id=DREADMAW_ORACLE_ID,
            name="Colossal Dreadmaw",
            zone="library",
            owner="p2",
        )
        p1 = _add_card(
            engine,
            object_id="lib_p1",
            ref="ref_lib_p1",
            oracle_id=PLAINS_ORACLE_ID,
            name="Plains",
            zone="library",
            owner="p2",
        )
        # Ensure exact library order: bottom -> top
        lib[:] = [base_land.object_id, bear.object_id, f1.object_id, m1.object_id, dread.object_id, p1.object_id]
        engine.state.players["p2"].mana_pool = {"C": 3, "R": 1, "G": 1, "W": 1}

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MAYAEL_OP)
        prep = handler.prepare(
            {
                "op": MAYAEL_OP,
                "p2_b4_52_version": 1,
                "_actor": "p2",
                "_source_ref": mayael.ref,
            },
            _ctx(engine, "p2"),
        )
        self.assertIsNotNone(prep.request)
        # Only Colossal Dreadmaw (power 6) is eligible; Grizzly Bears (power 2) is not.
        self.assertEqual(prep.request.choice.legal_refs, (dread.ref,))

        bottom_order = (p1.ref, m1.ref, f1.ref, bear.ref)
        comp = handler.complete(
            prep.continuation_effect,
            {"chosen_ref": dread.ref, "bottom_order": list(bottom_order)},
            _ctx(engine, "p2"),
        )
        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["resolved"])
        self.assertTrue(mayael.tapped)
        self.assertEqual(dread.zone, "battlefield")
        self.assertEqual(dread.controller, "p2")
        self.assertEqual(details["bottom_refs"], list(bottom_order))
        # Library bottom-to-top: bear, f1, m1, p1, base_land
        self.assertEqual(
            lib,
            [bear.object_id, f1.object_id, m1.object_id, p1.object_id, base_land.object_id],
        )


if __name__ == "__main__":
    unittest.main()
