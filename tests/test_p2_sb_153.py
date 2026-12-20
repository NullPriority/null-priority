"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-153`` (``p2-b4-33``).

Covers 2 cards:
1. Prismatic Strands (``8e414ad6-ba19-44a1-a291-2e420734a6dd``)
   - ``Prevent all damage that sources of the color of your choice would deal
     this turn.``
   - ``Flashback—Tap an untapped white creature you control.``
2. Rayami, First of the Fallen (``f196ae91-be5c-461b-a69f-aecb538923b4``)
   - ``If a nontoken creature would die, exile that card with a blood counter
     on it instead.``
   - ``As long as an exiled creature card with a blood counter on it has
     flying, Rayami has flying. The same is true for first strike, double
     strike, deathtouch, haste, hexproof, indestructible, lifelink, menace,
     protection, reach, trample, and vigilance.``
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
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.static_control_10_choices import (
    PrismaticStrandsFlashbackChoiceHandler,
    PrismaticStrandsPreventChoiceHandler,
    RayamiDeathReplacementChoiceHandler,
    RayamiKeywordShareChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_prismatic_rayami_runtime import (
    LEGAL_COLORS,
    P2_B4_33_INTENT_TYPES,
    P2_B4_33_OPS,
    PRISMATIC_STRANDS_FLASHBACK_CAPABILITY,
    PRISMATIC_STRANDS_FLASHBACK_EXILE_EVENT,
    PRISMATIC_STRANDS_FLASHBACK_EVENT,
    PRISMATIC_STRANDS_FLASHBACK_HANDLER_ID,
    PRISMATIC_STRANDS_FLASHBACK_OP,
    PRISMATIC_STRANDS_FLASHBACK_STATS_KEY,
    PRISMATIC_STRANDS_FLASHBACK_TEMPLATE_ID,
    PRISMATIC_STRANDS_NAME,
    PRISMATIC_STRANDS_ORACLE_ID,
    PRISMATIC_STRANDS_PREVENT_CAPABILITY,
    PRISMATIC_STRANDS_PREVENT_EVENT,
    PRISMATIC_STRANDS_PREVENT_HANDLER_ID,
    PRISMATIC_STRANDS_PREVENT_OP,
    PRISMATIC_STRANDS_PREVENT_TEMPLATE_ID,
    PRISMATIC_STRANDS_SHIELD_STATS_KEY,
    RAYAMI_BLOOD_COUNTER,
    RAYAMI_KEYWORD_CAPABILITY,
    RAYAMI_KEYWORD_EVENT,
    RAYAMI_KEYWORD_HANDLER_ID,
    RAYAMI_KEYWORD_OP,
    RAYAMI_KEYWORD_TEMPLATE_ID,
    RAYAMI_NAME,
    RAYAMI_ORACLE_ID,
    RAYAMI_REPLACE_CAPABILITY,
    RAYAMI_REPLACE_EVENT,
    RAYAMI_REPLACE_HANDLER_ID,
    RAYAMI_REPLACE_OP,
    RAYAMI_REPLACE_TEMPLATE_ID,
    RAYAMI_TRACKED_KEYWORDS,
    PrismaticStrandsFlashbackIntent,
    PrismaticStrandsPreventIntent,
    RayamiDeathReplacementIntent,
    RayamiKeywordShareIntent,
    active_prismatic_strands_colors,
    bind_p2_b4_33_effect,
    can_cast_prismatic_strands_flashback,
    clear_expired_prismatic_strands_shields,
    exile_prismatic_strands_after_flashback,
    exiled_creature_cards_with_blood_counters,
    legal_flashback_white_creatures,
    prevent_damage_with_prismatic_strands,
    rayami_granted_keywords,
    rayami_has_keyword,
    rayami_should_replace_death,
    should_prevent_damage_from_source,
)


_RED_CREATURE_OID = "30997b43-fc13-41d3-8064-1ccc2cb6fd2b"      # Raging Goblin
_GREEN_CREATURE_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"    # Grizzly Bears
_WHITE_CREATURE_OID = "60ba93eb-39e6-4af2-9c66-cd38f72daff2"    # Savannah Lions
_ARTIFACT_OID = "6ad8011d-3471-4369-9d68-b264cc027487"          # Sol Ring
_ANGEL_OID = "4b7ac066-e5c7-43e6-9e7e-2739b24a905d"             # Serra Angel


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb153(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        deck_a = _make_deck(
            "DeckA",
            RAYAMI_NAME,
            [("Plains", 50), ("Swamp", 49)],
        )
        deck_b = _make_deck(
            "DeckB",
            RAYAMI_NAME,
            [("Mountain", 50), ("Forest", 49)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": deck_a, "p2": deck_b},
            first_player="p1",
            config=GameConfig(seed=153),
        )

    def _add_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        zone: str,
        owner: str,
        controller: str,
        type_line: str,
        colors: list[str] | None = None,
        keywords: list[str] | None = None,
        tapped: bool = False,
        counters: dict[str, int] | None = None,
        is_token: bool = False,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "colors": list(colors or ()),
                "keywords": list(keywords or ()),
                "is_token": is_token,
            },
            zone=zone,
            owner=owner,
            controller=controller,
        )
        card.tapped = tapped
        if counters:
            card.counters = dict(counters)
        engine.state.cards[object_id] = card
        zone_list = engine.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            zone_list.append(object_id)
        return card

    def test_wire_spec_and_registry_p2_sb_153(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_33.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        by_name = {h["card_name"]: h for h in raw["handlers"]}
        self.assertIn(PRISMATIC_STRANDS_NAME, by_name)
        self.assertIn(RAYAMI_NAME, by_name)
        self.assertTrue(handlers)

        registry = default_semantic_choice_registry()
        for op, handler_id in (
            (PRISMATIC_STRANDS_PREVENT_OP, PRISMATIC_STRANDS_PREVENT_HANDLER_ID),
            (PRISMATIC_STRANDS_FLASHBACK_OP, PRISMATIC_STRANDS_FLASHBACK_HANDLER_ID),
            (RAYAMI_REPLACE_OP, RAYAMI_REPLACE_HANDLER_ID),
            (RAYAMI_KEYWORD_OP, RAYAMI_KEYWORD_HANDLER_ID),
        ):
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")
            self.assertEqual(handler.handler_id, handler_id)

        for intent_type in P2_B4_33_INTENT_TYPES:
            self.assertIn(intent_type, CREATION_INTENT_TYPES)

        ps_rec = self.db.lookup(PRISMATIC_STRANDS_NAME)
        self.assertEqual(ps_rec.oracle_id, PRISMATIC_STRANDS_ORACLE_ID)
        ps_ir = compile_oracle_card(ps_rec)
        self.assertEqual(len(ps_ir.faces[0].nodes), 2)

        ry_rec = self.db.lookup(RAYAMI_NAME)
        self.assertEqual(ry_rec.oracle_id, RAYAMI_ORACLE_ID)
        ry_ir = compile_oracle_card(ry_rec)
        self.assertEqual(len(ry_ir.faces[0].nodes), 2)

        item = SimpleNamespace(
            controller="p1",
            source_object_id="obj_ps_1",
            ref="ref_ps_1",
            context={"color": "red"},
        )
        bound = bind_p2_b4_33_effect(
            SimpleNamespace(),
            item,
            {"op": PRISMATIC_STRANDS_PREVENT_OP, "p2_b4_33_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["color"], "red")
        self.assertEqual(bound["_actor"], "p1")

        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_33_effect(
                SimpleNamespace(),
                item,
                {"op": PRISMATIC_STRANDS_PREVENT_OP, "p2_b4_33_version": 99},
            )

    def test_prismatic_strands_prevent_color_shield_p2_sb_153(self) -> None:
        engine = self._create_engine()
        engine.state.turn_sequence = 3
        self._add_card(
            engine,
            object_id="obj_red_src",
            ref="ref_red_src",
            oracle_id=_RED_CREATURE_OID,
            printed_name="Raging Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Goblin Berserker",
            colors=["R"],
        )
        self._add_card(
            engine,
            object_id="obj_green_src",
            ref="ref_green_src",
            oracle_id=_GREEN_CREATURE_OID,
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            colors=["G"],
        )

        handler = PrismaticStrandsPreventChoiceHandler()
        effect = {
            "op": PRISMATIC_STRANDS_PREVENT_OP,
            "p2_b4_33_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_ps_spell",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(tuple(prep.request.choice.legal_values), LEGAL_COLORS)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"color": "purple"}, engine)

        comp = handler.complete(prep.continuation_effect, {"color": "red"}, engine)
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(engine, comp.intents[0])

        self.assertEqual(active_prismatic_strands_colors(engine), ("red",))
        self.assertTrue(should_prevent_damage_from_source(engine, source_ref="ref_red_src"))
        self.assertFalse(should_prevent_damage_from_source(engine, source_ref="ref_green_src"))
        self.assertEqual(
            prevent_damage_with_prismatic_strands(
                engine, source_ref="ref_red_src", damage_amount=5
            ),
            0,
        )
        self.assertEqual(
            prevent_damage_with_prismatic_strands(
                engine, source_ref="ref_green_src", damage_amount=5
            ),
            5,
        )
        self.assertTrue(
            any(ev.code == PRISMATIC_STRANDS_PREVENT_EVENT for ev in engine.state.events)
        )

        removed = clear_expired_prismatic_strands_shields(
            engine.state, current_turn_sequence=4
        )
        self.assertEqual(removed, 1)
        self.assertEqual(
            active_prismatic_strands_colors(engine, turn_sequence=4), ()
        )

    def test_prismatic_strands_flashback_tap_and_exile_p2_sb_153(self) -> None:
        engine = self._create_engine()
        engine.state.turn_sequence = 2
        self._add_card(
            engine,
            object_id="obj_ps_gy",
            ref="ref_ps_gy",
            oracle_id=PRISMATIC_STRANDS_ORACLE_ID,
            printed_name=PRISMATIC_STRANDS_NAME,
            zone="graveyard",
            owner="p1",
            controller="p1",
            type_line="Instant",
            colors=["W"],
        )
        self.assertFalse(
            can_cast_prismatic_strands_flashback(engine, "ref_ps_gy", "p1")
        )

        self._add_card(
            engine,
            object_id="obj_red_cr",
            ref="ref_red_cr",
            oracle_id=_RED_CREATURE_OID,
            printed_name="Raging Goblin",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Creature — Goblin Berserker",
            colors=["R"],
        )
        self.assertFalse(
            can_cast_prismatic_strands_flashback(engine, "ref_ps_gy", "p1")
        )

        white_tapped = self._add_card(
            engine,
            object_id="obj_white_tap",
            ref="ref_white_tap",
            oracle_id=_WHITE_CREATURE_OID,
            printed_name="Savannah Lions",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Creature — Cat",
            colors=["W"],
            tapped=True,
        )
        self.assertTrue(white_tapped.tapped)
        self.assertFalse(
            can_cast_prismatic_strands_flashback(engine, "ref_ps_gy", "p1")
        )

        white_ok = self._add_card(
            engine,
            object_id="obj_white_ok",
            ref="ref_white_ok",
            oracle_id=_WHITE_CREATURE_OID,
            printed_name="Savannah Lions",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Creature — Cat",
            colors=["W"],
            tapped=False,
        )
        self.assertTrue(
            can_cast_prismatic_strands_flashback(engine, "ref_ps_gy", "p1")
        )
        self.assertEqual(
            [c.ref for c in legal_flashback_white_creatures(engine, "p1")],
            ["ref_white_ok"],
        )

        handler = PrismaticStrandsFlashbackChoiceHandler()
        effect = {
            "op": PRISMATIC_STRANDS_FLASHBACK_OP,
            "p2_b4_33_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_ps_gy",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_white_ok",))

        comp = handler.complete(
            prep.continuation_effect, {"creature_ref": "ref_white_ok"}, engine
        )
        execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(white_ok.tapped)
        self.assertTrue(
            any(ev.code == PRISMATIC_STRANDS_FLASHBACK_EVENT for ev in engine.state.events)
        )
        riders = engine.state.players["p1"].stats[PRISMATIC_STRANDS_FLASHBACK_STATS_KEY]
        self.assertTrue(riders[0]["exile_on_leave_stack"])

        exiled = exile_prismatic_strands_after_flashback(engine, "ref_ps_gy", "p1")
        self.assertTrue(exiled)
        self.assertEqual(engine.state.cards["obj_ps_gy"].zone, "exile")
        self.assertTrue(
            any(
                ev.code == PRISMATIC_STRANDS_FLASHBACK_EXILE_EVENT
                for ev in engine.state.events
            )
        )

    def test_rayami_death_replacement_and_token_skip_p2_sb_153(self) -> None:
        engine = self._create_engine()
        self._add_card(
            engine,
            object_id="obj_rayami",
            ref="ref_rayami",
            oracle_id=RAYAMI_ORACLE_ID,
            printed_name=RAYAMI_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Legendary Creature — Vampire",
            colors=["B", "G", "U"],
        )
        dying_nontoken = self._add_card(
            engine,
            object_id="obj_dying_nt",
            ref="ref_dying_nt",
            oracle_id=_ANGEL_OID,
            printed_name="Serra Angel",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Angel",
            colors=["W"],
            keywords=["flying", "vigilance"],
        )
        self._add_card(
            engine,
            object_id="obj_dying_tok",
            ref="ref_dying_tok",
            oracle_id=_RED_CREATURE_OID,
            printed_name="Token Goblin",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Goblin",
            colors=["R"],
            keywords=["haste"],
            is_token=True,
        )

        self.assertTrue(
            rayami_should_replace_death(engine, "ref_rayami", "ref_dying_nt")
        )
        self.assertFalse(
            rayami_should_replace_death(engine, "ref_rayami", "ref_dying_tok")
        )

        rep_handler = RayamiDeathReplacementChoiceHandler()
        prep = rep_handler.prepare(
            {
                "op": RAYAMI_REPLACE_OP,
                "p2_b4_33_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_rayami",
                "dying_card_ref": "ref_dying_nt",
            },
            engine,
        )
        self.assertIsNone(prep.request)
        execute_creation_intent(engine, prep.preparation_intents[0])

        self.assertEqual(dying_nontoken.zone, "exile")
        self.assertEqual(dying_nontoken.counters.get(RAYAMI_BLOOD_COUNTER), 1)
        self.assertTrue(
            any(ev.code == RAYAMI_REPLACE_EVENT for ev in engine.state.events)
        )

    def test_rayami_keyword_share_blood_counter_gate_p2_sb_153(self) -> None:
        engine = self._create_engine()
        self._add_card(
            engine,
            object_id="obj_rayami_k",
            ref="ref_rayami_k",
            oracle_id=RAYAMI_ORACLE_ID,
            printed_name=RAYAMI_NAME,
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Legendary Creature — Vampire",
            colors=["B", "G", "U"],
        )
        # Exiled WITHOUT blood counter -> ignored
        self._add_card(
            engine,
            object_id="obj_ex_no_blood",
            ref="ref_ex_no_blood",
            oracle_id=_ANGEL_OID,
            printed_name="Serra Angel",
            zone="exile",
            owner="p2",
            controller="p2",
            type_line="Creature — Angel",
            keywords=["flying", "vigilance"],
            counters={},
        )
        # Exiled WITH blood counter -> grants tracked keywords
        self._add_card(
            engine,
            object_id="obj_ex_blood_1",
            ref="ref_ex_blood_1",
            oracle_id=_GREEN_CREATURE_OID,
            printed_name="Grizzly Bears",
            zone="exile",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
            keywords=["deathtouch", "lifelink", "protection from red", "flash"],
            counters={RAYAMI_BLOOD_COUNTER: 1},
        )
        # Noncreature exiled WITH blood counter -> ignored
        self._add_card(
            engine,
            object_id="obj_ex_noncreature",
            ref="ref_ex_noncreature",
            oracle_id=_ARTIFACT_OID,
            printed_name="Sol Ring",
            zone="exile",
            owner="p1",
            controller="p1",
            type_line="Artifact",
            keywords=["indestructible"],
            counters={RAYAMI_BLOOD_COUNTER: 1},
        )

        self.assertEqual(
            [c.ref for c in exiled_creature_cards_with_blood_counters(engine)],
            ["ref_ex_blood_1"],
        )
        granted = rayami_granted_keywords(engine, "ref_rayami_k")
        self.assertEqual(granted, ("deathtouch", "lifelink", "protection"))
        self.assertTrue(rayami_has_keyword(engine, "ref_rayami_k", "deathtouch"))
        self.assertTrue(rayami_has_keyword(engine, "ref_rayami_k", "protection"))
        self.assertFalse(rayami_has_keyword(engine, "ref_rayami_k", "flying"))
        self.assertFalse(rayami_has_keyword(engine, "ref_rayami_k", "indestructible"))
        self.assertFalse(rayami_has_keyword(engine, "ref_rayami_k", "flash"))
        self.assertEqual(len(RAYAMI_TRACKED_KEYWORDS), 13)

        kw_handler = RayamiKeywordShareChoiceHandler()
        prep = kw_handler.prepare(
            {
                "op": RAYAMI_KEYWORD_OP,
                "p2_b4_33_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_rayami_k",
            },
            engine,
        )
        self.assertIsNone(prep.request)
        execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertTrue(
            any(ev.code == RAYAMI_KEYWORD_EVENT for ev in engine.state.events)
        )


if __name__ == "__main__":
    unittest.main()
