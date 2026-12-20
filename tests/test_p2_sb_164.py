"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-164`` (``p2-b4-44``).

Covers 2 cards:
1. Awaken the Sky Tyrant (``0607b289-74a6-4f3a-b15c-a639244873b6``)
   - ``When a source an opponent controls deals damage to you, sacrifice this
     enchantment. If you do, create a 5/5 red Dragon creature token with
     flying.``
2. Biomantic Mastery (``c302d64b-8026-401a-a8dd-52cf01160046``)
   - ``Draw a card for each creature target player controls, then draw a card
     for each creature another target player controls.``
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
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.p2_damage_removal_17_choices import (
    AwakenSkyTyrantChoiceHandler,
    BiomanticMasteryChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_03_runtime import (
    AWAKEN_SKY_TYRANT_CAPABILITY,
    AWAKEN_SKY_TYRANT_EVENT,
    AWAKEN_SKY_TYRANT_HANDLER_ID,
    AWAKEN_SKY_TYRANT_NAME,
    AWAKEN_SKY_TYRANT_NO_SAC_EVENT,
    AWAKEN_SKY_TYRANT_OP,
    AWAKEN_SKY_TYRANT_ORACLE_ID,
    AWAKEN_SKY_TYRANT_STATS_KEY,
    AWAKEN_SKY_TYRANT_TEMPLATE_ID,
    BIOMANTIC_MASTERY_CAPABILITY,
    BIOMANTIC_MASTERY_EVENT,
    BIOMANTIC_MASTERY_FIZZLE_EVENT,
    BIOMANTIC_MASTERY_HANDLER_ID,
    BIOMANTIC_MASTERY_NAME,
    BIOMANTIC_MASTERY_OP,
    BIOMANTIC_MASTERY_ORACLE_ID,
    BIOMANTIC_MASTERY_STATS_KEY,
    BIOMANTIC_MASTERY_TEMPLATE_ID,
    P2_B4_44_INTENT_TYPES,
    P2_B4_44_OPS,
    AwakenSkyTyrantIntent,
    BiomanticMasteryIntent,
    bind_p2_b4_44_effect,
    count_creatures_controlled_by,
    legal_biomantic_mastery_players,
    should_trigger_awaken_sky_tyrant,
)


def _make_deck(
    name: str,
    commander: str,
    fillers: list[tuple[str, int]],
) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb164(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Krenko, Mob Boss",
            [
                ("Mountain", 97),
                (AWAKEN_SKY_TYRANT_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [
                ("Island", 97),
                ("Llanowar Elves", 1),
                ("Elvish Mystic", 1),
            ],
        )
        d3 = _make_deck(
            "P3",
            "Meren of Clan Nel Toth",
            [
                ("Forest", 98),
                ("Runeboggle", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2, "p3": d3},
            first_player="p1",
            config=GameConfig(seed=164),
        )

    def _place_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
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
        )
        engine.state.cards[object_id] = card
        target_player = ctrl if zone == "battlefield" else owner
        zlist = engine.state.players[target_player].zones.setdefault(zone, [])
        if object_id not in zlist:
            zlist.append(object_id)
        return card

    def test_wire_spec_and_compilation_p2_sb_164(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_44.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        sources = {getattr(h, "source", "") for h in loaded}
        self.assertIn(
            "p2_wire_specs.p2_b4_44:p2-b4-44-awaken-the-sky-tyrant",
            sources,
        )
        self.assertIn(
            "p2_wire_specs.p2_b4_44:p2-b4-44-biomantic-mastery",
            sources,
        )

        awaken_rec = self.db.lookup(AWAKEN_SKY_TYRANT_NAME)
        self.assertEqual(awaken_rec.oracle_id, AWAKEN_SKY_TYRANT_ORACLE_ID)
        awaken_ir = compile_oracle_card(awaken_rec)
        awaken_node = awaken_ir.faces[0].nodes[0]
        self.assertTrue(awaken_node.lowerable)
        self.assertEqual(awaken_node.template_id, AWAKEN_SKY_TYRANT_TEMPLATE_ID)
        self.assertEqual(awaken_node.effects[0]["op"], AWAKEN_SKY_TYRANT_OP)
        self.assertIn(AWAKEN_SKY_TYRANT_CAPABILITY, awaken_node.capability_dependencies)

        bio_rec = self.db.lookup(BIOMANTIC_MASTERY_NAME)
        self.assertEqual(bio_rec.oracle_id, BIOMANTIC_MASTERY_ORACLE_ID)
        bio_ir = compile_oracle_card(bio_rec)
        bio_node = bio_ir.faces[0].nodes[0]
        self.assertTrue(bio_node.lowerable)
        self.assertEqual(bio_node.template_id, BIOMANTIC_MASTERY_TEMPLATE_ID)
        self.assertEqual(bio_node.effects[0]["op"], BIOMANTIC_MASTERY_OP)
        self.assertIn(BIOMANTIC_MASTERY_CAPABILITY, bio_node.capability_dependencies)

    def test_registry_and_creation_wiring_p2_sb_164(self) -> None:
        registry = default_semantic_choice_registry()
        for op, handler_id in (
            (AWAKEN_SKY_TYRANT_OP, AWAKEN_SKY_TYRANT_HANDLER_ID),
            (BIOMANTIC_MASTERY_OP, BIOMANTIC_MASTERY_HANDLER_ID),
        ):
            self.assertIn(op, P2_B4_44_OPS)
            handler = registry.handler_for_operation(op)
            self.assertEqual(handler.handler_id, handler_id)
        for cls in P2_B4_44_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

    def test_awaken_sky_tyrant_trigger_and_resolution_p2_sb_164(self) -> None:
        engine = self._create_engine()
        awaken = self._place_card(
            engine,
            object_id="awaken_1",
            ref="obj:awaken_1",
            oracle_id=AWAKEN_SKY_TYRANT_ORACLE_ID,
            printed_name=AWAKEN_SKY_TYRANT_NAME,
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Enchantment"},
        )

        # Trigger predicates
        self.assertTrue(
            should_trigger_awaken_sky_tyrant(
                engine,
                enchantment_ref_or_id=awaken.ref,
                damage_source_controller="p2",
                damaged_player="p1",
                amount=3,
            )
        )
        self.assertFalse(
            should_trigger_awaken_sky_tyrant(
                engine,
                enchantment_ref_or_id=awaken.ref,
                damage_source_controller="p1",
                damaged_player="p1",
                amount=2,
            )
        )
        self.assertFalse(
            should_trigger_awaken_sky_tyrant(
                engine,
                enchantment_ref_or_id=awaken.ref,
                damage_source_controller="p2",
                damaged_player="p3",
                amount=2,
            )
        )
        self.assertFalse(
            should_trigger_awaken_sky_tyrant(
                engine,
                enchantment_ref_or_id=awaken.ref,
                damage_source_controller="p2",
                damaged_player="p1",
                amount=0,
            )
        )

        # Stack effect binding for triggered ability (card_object_id=None)
        item = StackItem(
            stack_id="stk_1",
            ref="stk:1",
            kind="trigger",
            controller="p1",
            label=AWAKEN_SKY_TYRANT_NAME,
            card_object_id=None,
            source_object_id=awaken.object_id,
            context={
                "effects": [
                    {
                        "op": AWAKEN_SKY_TYRANT_OP,
                        "p2_b4_44_version": 1,
                        "player": "$controller",
                    }
                ],
                "damage_source_ref": "obj:bolt_1",
                "damage_source_controller": "p2",
                "damage_amount": 3,
            },
        )
        bound = bind_p2_b4_44_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], awaken.ref)
        self.assertEqual(bound["_source_object_id"], awaken.object_id)

        prep = AwakenSkyTyrantChoiceHandler().prepare(bound, engine)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        intent = prep.preparation_intents[0]
        self.assertIsInstance(intent, AwakenSkyTyrantIntent)

        actor, record = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(record["sacrificed"])
        self.assertTrue(record["token_created"])
        self.assertEqual(awaken.zone, "graveyard")

        token = engine.state.cards[record["token_object_id"]]
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.controller, "p1")
        self.assertEqual(token.printed_name, "Dragon")
        self.assertTrue(token.annotations.get("is_token"))
        self.assertEqual(token.annotations.get("power"), 5)
        self.assertEqual(token.annotations.get("toughness"), 5)
        self.assertEqual(token.annotations.get("colors"), ["R"])
        self.assertIn("flying", token.annotations.get("keywords", ()))
        self.assertTrue(
            any(e.code == AWAKEN_SKY_TYRANT_EVENT for e in engine.state.events)
        )
        self.assertEqual(
            len(engine.state.players["p1"].stats[AWAKEN_SKY_TYRANT_STATS_KEY]),
            1,
        )

    def test_awaken_sky_tyrant_cr400_7_no_sacrifice_p2_sb_164(self) -> None:
        engine = self._create_engine()
        self._place_card(
            engine,
            object_id="awaken_new",
            ref="obj:awaken_old",
            oracle_id=AWAKEN_SKY_TYRANT_ORACLE_ID,
            printed_name=AWAKEN_SKY_TYRANT_NAME,
            owner="p1",
            zone="battlefield",
            annotations={"type_line": "Enchantment"},
        )
        # Intent references stale object_id before a blink (CR 400.7)
        intent = AwakenSkyTyrantIntent(
            actor="p1",
            source_ref="obj:awaken_old",
            source_object_id="awaken_old",
            damage_source_ref="obj:bolt_1",
            damage_source_controller="p2",
            damage_amount=2,
            turn_sequence=1,
        )
        _, record = execute_creation_intent(engine, intent)
        self.assertFalse(record["sacrificed"])
        self.assertFalse(record["token_created"])
        self.assertEqual(engine.state.cards["awaken_new"].zone, "battlefield")
        self.assertTrue(
            any(e.code == AWAKEN_SKY_TYRANT_NO_SAC_EVENT for e in engine.state.events)
        )

    def test_biomantic_mastery_choice_and_draw_p2_sb_164(self) -> None:
        engine = self._create_engine()
        bears = self.db.lookup("Grizzly Bears")
        elves = self.db.lookup("Llanowar Elves")
        self._place_card(
            engine,
            object_id="p1_c1",
            ref="obj:p1_c1",
            oracle_id=bears.oracle_id,
            printed_name=bears.name,
            owner="p1",
            zone="battlefield",
            annotations={"type_line": bears.type_line},
        )
        self._place_card(
            engine,
            object_id="p2_c1",
            ref="obj:p2_c1",
            oracle_id=elves.oracle_id,
            printed_name=elves.name,
            owner="p2",
            zone="battlefield",
            annotations={"type_line": elves.type_line},
        )
        self._place_card(
            engine,
            object_id="p2_c2",
            ref="obj:p2_c2",
            oracle_id=elves.oracle_id,
            printed_name=elves.name,
            owner="p2",
            zone="battlefield",
            annotations={"type_line": elves.type_line},
        )

        self.assertEqual(count_creatures_controlled_by(engine, "p1"), 1)
        self.assertEqual(count_creatures_controlled_by(engine, "p2"), 2)
        self.assertEqual(count_creatures_controlled_by(engine, "p3"), 0)

        handler = BiomanticMasteryChoiceHandler()
        effect = {
            "op": BIOMANTIC_MASTERY_OP,
            "p2_b4_44_version": 1,
            "_actor": "p1",
            "_source_ref": "obj:bio_1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 2)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertTrue(prep.request.choice.distinct)
        self.assertEqual(
            prep.request.choice.legal_refs,
            legal_biomantic_mastery_players(engine, active_seat="p1"),
        )

        # Reject duplicate targets
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, ["p1", "p1"], engine)

        # Reject eliminated target
        engine.state.players["p3"].in_game = False
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, ["p1", "p3"], engine)
        engine.state.players["p3"].in_game = True

        completion = handler.complete(effect, ["p1", "p2"], engine)
        intent = completion.intents[0]
        self.assertIsInstance(intent, BiomanticMasteryIntent)

        hand_before = len(engine.state.players["p1"].zones["hand"])
        lib_before = len(engine.state.players["p1"].zones["library"])
        _, record = execute_creation_intent(engine, intent)
        self.assertEqual(record["first_creature_count"], 1)
        self.assertEqual(record["second_creature_count"], 2)
        self.assertEqual(record["first_drawn_count"], 1)
        self.assertEqual(record["second_drawn_count"], 2)
        self.assertEqual(record["total_drawn"], 3)
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), hand_before + 3)
        self.assertEqual(len(engine.state.players["p1"].zones["library"]), lib_before - 3)
        self.assertTrue(
            any(e.code == BIOMANTIC_MASTERY_EVENT for e in engine.state.events)
        )
        self.assertEqual(
            len(engine.state.players["p1"].stats[BIOMANTIC_MASTERY_STATS_KEY]),
            1,
        )

    def test_biomantic_mastery_fizzle_and_partial_and_empty_lib_p2_sb_164(self) -> None:
        engine = self._create_engine()
        bears = self.db.lookup("Grizzly Bears")
        self._place_card(
            engine,
            object_id="p2_c1",
            ref="obj:p2_c1",
            oracle_id=bears.oracle_id,
            printed_name=bears.name,
            owner="p2",
            zone="battlefield",
            annotations={"type_line": bears.type_line},
        )
        # CR 608.2b: first target eliminated before resolution, second still legal
        engine.state.players["p3"].in_game = False
        intent_partial = BiomanticMasteryIntent(
            actor="p1",
            source_ref="obj:bio_1",
            first_target_player="p3",
            second_target_player="p2",
            turn_sequence=1,
        )
        _, rec_partial = execute_creation_intent(engine, intent_partial)
        self.assertFalse(rec_partial["first_legal"])
        self.assertTrue(rec_partial["second_legal"])
        self.assertEqual(rec_partial["total_drawn"], 1)

        # Both targets illegal -> fizzles
        engine.state.players["p2"].in_game = False
        intent_fizzle = BiomanticMasteryIntent(
            actor="p1",
            source_ref="obj:bio_1",
            first_target_player="p3",
            second_target_player="p2",
            turn_sequence=1,
        )
        _, rec_fizzle = execute_creation_intent(engine, intent_fizzle)
        self.assertTrue(rec_fizzle["fizzled"])
        self.assertEqual(rec_fizzle["total_drawn"], 0)
        self.assertTrue(
            any(e.code == BIOMANTIC_MASTERY_FIZZLE_EVENT for e in engine.state.events)
        )

        # Empty library handling
        engine.state.players["p2"].in_game = True
        engine.state.players["p1"].zones["library"].clear()
        intent_empty = BiomanticMasteryIntent(
            actor="p1",
            source_ref="obj:bio_2",
            first_target_player="p2",
            second_target_player="p1",
            turn_sequence=2,
        )
        _, rec_empty = execute_creation_intent(engine, intent_empty)
        self.assertEqual(rec_empty["total_drawn"], 0)
        self.assertTrue(
            engine.state.players["p1"].stats.get("empty_library_draw_attempted")
        )


if __name__ == "__main__":
    unittest.main()
