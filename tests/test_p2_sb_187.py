"""Unit tests for P2 Stage B batch ``p2-sb-187`` (``p2-b5-07``).

Cards covered:
1. Dominion Saboteur (``af03149b-9307-443c-aefa-69bda52607ba``)
2. First Contact (``81229e0a-8413-40cf-8087-9d580cbb21c3``)
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.static_control_dominion_first_choices import (
    DominionSaboteurChoiceHandler,
    FirstContactChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_dominion_first_runtime import (
    DOMINION_SABOTEUR_EVENT,
    DOMINION_SABOTEUR_NAME,
    DOMINION_SABOTEUR_OP,
    DOMINION_SABOTEUR_ORACLE_ID,
    DOMINION_SABOTEUR_STATS_KEY,
    FIRST_CONTACT_EVENT,
    FIRST_CONTACT_NAME,
    FIRST_CONTACT_OP,
    FIRST_CONTACT_ORACLE_ID,
    FIRST_CONTACT_STATS_KEY,
    DominionSaboteurIntent,
    FirstContactIntent,
    bind_p2_b5_07_effect,
    legal_dominion_saboteur_copy_targets,
    top_library_refs,
)


def _make_engine(seed: int = 187) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        name="Test Deck",
        entries=(
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 99, "mainboard"),
        ),
        commanders=("Isamaru, Hound of Konda",),
    )
    return CommanderEngine.create(
        db,
        {
            "p1": deck,
            "p2": deck,
        },
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations or {}),
        zone=zone,
        owner=owner,
        controller=ctrl,
        tapped=tapped,
        counters=dict(counters or {}),
    )
    engine.state.cards[object_id] = card
    zone_list = engine.state.players[owner].zones.get(zone)
    if isinstance(zone_list, list) and object_id not in zone_list:
        zone_list.append(object_id)
    return card


def _make_context(engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
    return SimpleNamespace(
        state=engine.state,
        actor=actor,
        card_db=engine.card_db,
        host=engine,
    )


class TestP2Sb187(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_187(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_07.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["handlers"]), 2)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)
                self.assertTrue(node["lowerable"])

        db = CardDatabase(resolve_pinned_card_db())
        ds_rec = db.lookup(DOMINION_SABOTEUR_NAME)
        fc_rec = db.lookup(FIRST_CONTACT_NAME)
        self.assertEqual(ds_rec.oracle_id, DOMINION_SABOTEUR_ORACLE_ID)
        self.assertEqual(fc_rec.oracle_id, FIRST_CONTACT_ORACLE_ID)

        registry = default_semantic_choice_registry()
        self.assertIn(DOMINION_SABOTEUR_OP, registry.operations)
        self.assertIn(FIRST_CONTACT_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(DOMINION_SABOTEUR_OP),
            DominionSaboteurChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(FIRST_CONTACT_OP),
            FirstContactChoiceHandler,
        )
        for intent_type in (DominionSaboteurIntent, FirstContactIntent):
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        engine = _make_engine()
        _add_card(
            engine,
            object_id="9001",
            ref="obj_ds_src",
            oracle_id=DOMINION_SABOTEUR_ORACLE_ID,
            printed_name=DOMINION_SABOTEUR_NAME,
            zone="battlefield",
            owner="p1",
        )
        item = StackItem(
            ref="stk_1",
            stack_id="1",
            label=DOMINION_SABOTEUR_NAME,
            kind="spell",
            controller="p1",
            source_object_id="9001",
            context={"effects": [{"op": DOMINION_SABOTEUR_OP, "p2_b5_07_version": 1}]},
        )
        bound = bind_p2_b5_07_effect(
            engine,
            item,
            {"op": DOMINION_SABOTEUR_OP, "p2_b5_07_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "obj_ds_src")

    def test_dominion_saboteur_copy_nonlegendary_and_counters_p2_sb_187(self) -> None:
        engine = _make_engine()
        ds_card = _add_card(
            engine,
            object_id="9101",
            ref="obj_ds",
            oracle_id=DOMINION_SABOTEUR_ORACLE_ID,
            printed_name=DOMINION_SABOTEUR_NAME,
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 1},
            annotations={"type_line": "Creature — Shapeshifter"},
        )
        # Legendary artifact creature with hexproof & shroud (must still be selectable!)
        _add_card(
            engine,
            object_id="9102",
            ref="obj_target_leg_art",
            oracle_id="037e7fc9-3aa6-484c-a2c8-43009e45f1d8",
            printed_name="Sharuum the Hegemon",
            zone="battlefield",
            owner="p2",
            tapped=True,
            counters={"+1/+1": 2, "charge": 3},
            annotations={
                "type_line": "Legendary Artifact Creature — Sphinx",
                "keywords": ["hexproof", "shroud"],
                "power": "5",
                "toughness": "5",
            },
        )
        # Non-artifact, non-creature land (must NOT be selectable)
        _add_card(
            engine,
            object_id="9103",
            ref="obj_land",
            oracle_id="bc71ebf6-2056-41f7-be35-b2e5c34afa99",
            printed_name="Plains",
            zone="battlefield",
            owner="p2",
            annotations={"type_line": "Basic Land — Plains"},
        )

        ctx = _make_context(engine, "p1")
        legal = legal_dominion_saboteur_copy_targets(ctx, "obj_ds")
        self.assertEqual(legal, ("obj_target_leg_art",))

        handler = DominionSaboteurChoiceHandler()
        effect = {
            "op": DOMINION_SABOTEUR_OP,
            "p2_b5_07_version": 1,
            "_actor": "p1",
            "_source_ref": "obj_ds",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_target_leg_art",))

        completion = handler.complete(
            prep.continuation_effect,
            {"copy_ref": "obj_target_leg_art"},
            ctx,
        )
        self.assertEqual(len(completion.intents), 1)
        code, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(code, DOMINION_SABOTEUR_EVENT)
        self.assertFalse(details["declined"])
        self.assertFalse(details["is_legendary"])
        self.assertEqual(details["type_line"], "Artifact Creature — Sphinx")
        self.assertEqual(details["copied_counters"], {"+1/+1": 2, "charge": 3})

        # Verify card state: non-legendary overlay, untap NOT copied from tapped target, counters summed
        self.assertFalse(ds_card.tapped)
        self.assertEqual(ds_card.annotations["is_legendary"], False)
        self.assertEqual(ds_card.annotations["type_line"], "Artifact Creature — Sphinx")
        self.assertEqual(ds_card.counters, {"+1/+1": 3, "charge": 3})
        self.assertEqual(len(engine.state.players["p1"].stats[DOMINION_SABOTEUR_STATS_KEY]), 1)

    def test_dominion_saboteur_decline_and_chained_copy_p2_sb_187(self) -> None:
        engine = _make_engine()
        ds_empty = _add_card(
            engine,
            object_id="9201",
            ref="obj_ds_empty",
            oracle_id=DOMINION_SABOTEUR_ORACLE_ID,
            printed_name=DOMINION_SABOTEUR_NAME,
            zone="battlefield",
            owner="p1",
            annotations={"type_line": "Creature — Shapeshifter"},
        )
        ctx = _make_context(engine, "p1")
        handler = DominionSaboteurChoiceHandler()
        effect = {
            "op": DOMINION_SABOTEUR_OP,
            "p2_b5_07_version": 1,
            "_actor": "p1",
            "_source_ref": "obj_ds_empty",
        }
        # Empty battlefield auto-continues
        prep_empty = handler.prepare(effect, ctx)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        code, details = execute_creation_intent(engine, prep_empty.preparation_intents[0])
        self.assertEqual(code, DOMINION_SABOTEUR_EVENT)
        self.assertTrue(details["declined"])
        self.assertNotIn("copy_overlay", ds_empty.annotations)

        # Add a permanent that is itself copying a legendary creature
        _add_card(
            engine,
            object_id="9202",
            ref="obj_clone",
            oracle_id="42226b87-0746-4ebf-9fd0-108d508462af",
            printed_name="Clone",
            zone="battlefield",
            owner="p2",
            counters={"shield": 1},
            annotations={
                "type_line": "Legendary Creature — Dragon",
                "copy_overlay": {
                    "name": "Apex Dragon",
                    "mana_cost": "{4}{R}{R}",
                    "type_line": "Legendary Creature — Dragon",
                    "oracle_text": "Flying",
                    "power": "6",
                    "toughness": "6",
                    "colors": ["R"],
                    "keywords": ["flying"],
                },
            },
        )
        prep_choice = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep_choice.request)

        # Illegal choice raises SemanticChoiceError
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep_choice.continuation_effect, {"copy_ref": "obj_missing"}, ctx)

        # Explicit decline succeeds without copying
        declined_comp = handler.complete(prep_choice.continuation_effect, {"decline": True}, ctx)
        _, declined_details = execute_creation_intent(engine, declined_comp.intents[0])
        self.assertTrue(declined_details["declined"])

        # Chained copy copies underlying overlay (Apex Dragon) without Legendary
        chain_comp = handler.complete(prep_choice.continuation_effect, {"copy_ref": "obj_clone"}, ctx)
        _, chain_details = execute_creation_intent(engine, chain_comp.intents[0])
        self.assertTrue(chain_details["chained_copy"])
        self.assertEqual(chain_details["copied_name"], "Apex Dragon")
        self.assertEqual(chain_details["type_line"], "Creature — Dragon")
        self.assertFalse(chain_details["is_legendary"])
        self.assertEqual(ds_empty.counters, {"shield": 1})

    def test_first_contact_mill_return_and_first_spell_life_p2_sb_187(self) -> None:
        engine = _make_engine()
        p1 = engine.state.players["p1"]
        initial_life = p1.life
        # Clear library for deterministic mill test
        p1.zones["library"].clear()
        p1.zones["graveyard"].clear()
        p1.zones["hand"].clear()

        fc_card = _add_card(
            engine,
            object_id="9300",
            ref="obj_fc",
            oracle_id=FIRST_CONTACT_ORACLE_ID,
            printed_name=FIRST_CONTACT_NAME,
            zone="stack",
            owner="p1",
        )
        # Put 4 cards on top of library (end of list is top of library)
        _add_card(
            engine,
            object_id="9301",
            ref="obj_lib_instant",
            oracle_id="713332c1-5bd8-400f-bfff-c1ca0697a043",
            printed_name="Opt",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant"},
        )
        _add_card(
            engine,
            object_id="9302",
            ref="obj_lib_creature",
            oracle_id="14c8f55d-d177-4c25-a931-ebeb9e6062a0",
            printed_name="Bear Cub",
            zone="library",
            owner="p1",
            annotations={"type_line": "Creature — Bear"},
        )
        _add_card(
            engine,
            object_id="9303",
            ref="obj_lib_sorcery",
            oracle_id="273b339c-964b-4a18-8eb5-ceb8abcdfd9e",
            printed_name="Divination",
            zone="library",
            owner="p1",
            annotations={"type_line": "Sorcery"},
        )
        _add_card(
            engine,
            object_id="9304",
            ref="obj_lib_land",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            printed_name="Forest",
            zone="library",
            owner="p1",
            annotations={"type_line": "Basic Land — Forest"},
        )

        ctx = _make_context(engine, "p1")
        self.assertEqual(
            top_library_refs(ctx, "p1", 4),
            ("obj_lib_land", "obj_lib_sorcery", "obj_lib_creature", "obj_lib_instant"),
        )
        handler = FirstContactChoiceHandler()
        effect = {
            "op": FIRST_CONTACT_OP,
            "p2_b5_07_version": 1,
            "_actor": "p1",
            "_source_ref": fc_card.ref,
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        # Only permanent cards (land & creature) should be legal to return
        self.assertEqual(
            set(prep.request.choice.legal_refs),
            {"obj_lib_land", "obj_lib_creature"},
        )
        # Non-permanent card must be rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"return_ref": "obj_lib_instant"}, ctx)

        completion = handler.complete(
            prep.continuation_effect,
            {"return_ref": "obj_lib_creature"},
            ctx,
        )
        code, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(code, FIRST_CONTACT_EVENT)
        self.assertEqual(len(details["milled_refs"]), 4)
        self.assertEqual(details["returned_ref"], "obj_lib_creature")
        self.assertTrue(details["first_spell_this_game"])
        self.assertEqual(details["life_gained"], 2)
        self.assertEqual(p1.life, initial_life + 2)
        self.assertEqual(len(p1.zones["library"]), 0)
        self.assertIn("9302", p1.zones["hand"])
        self.assertEqual(len(p1.zones["graveyard"]), 3)
        self.assertEqual(len(p1.stats[FIRST_CONTACT_STATS_KEY]), 1)

    def test_first_contact_decline_no_permanents_and_later_spell_p2_sb_187(self) -> None:
        engine = _make_engine()
        p1 = engine.state.players["p1"]
        initial_life = p1.life
        p1.zones["library"].clear()
        p1.zones["graveyard"].clear()
        p1.zones["hand"].clear()
        # Simulate player already having cast 2 spells this game
        p1.stats["spells_cast_game"] = 2

        _add_card(
            engine,
            object_id="9401",
            ref="obj_fc_2",
            oracle_id=FIRST_CONTACT_ORACLE_ID,
            printed_name=FIRST_CONTACT_NAME,
            zone="stack",
            owner="p1",
        )
        # Short library with only 2 non-permanent cards
        _add_card(
            engine,
            object_id="9402",
            ref="obj_np_1",
            oracle_id="713332c1-5bd8-400f-bfff-c1ca0697a043",
            printed_name="Instant One",
            zone="library",
            owner="p1",
            annotations={"type_line": "Instant"},
        )
        _add_card(
            engine,
            object_id="9403",
            ref="obj_np_2",
            oracle_id="273b339c-964b-4a18-8eb5-ceb8abcdfd9e",
            printed_name="Sorcery Two",
            zone="library",
            owner="p1",
            annotations={"type_line": "Sorcery"},
        )

        ctx = _make_context(engine, "p1")
        handler = FirstContactChoiceHandler()
        effect = {
            "op": FIRST_CONTACT_OP,
            "p2_b5_07_version": 1,
            "_actor": "p1",
            "_source_ref": "obj_fc_2",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        code, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(code, FIRST_CONTACT_EVENT)
        self.assertEqual(len(details["milled_refs"]), 2)
        self.assertEqual(details["returned_ref"], "")
        self.assertFalse(details["first_spell_this_game"])
        self.assertEqual(details["life_gained"], 0)
        self.assertEqual(p1.life, initial_life)
        self.assertEqual(len(p1.zones["graveyard"]), 2)
        self.assertEqual(len(p1.zones["hand"]), 0)


if __name__ == "__main__":
    unittest.main()
