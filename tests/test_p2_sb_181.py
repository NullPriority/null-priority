"""Stage B real CommanderEngine tests for P2 Batch 5 ``p2-sb-181`` (``p2-b5-01``).

Covers 2 cards:
1. Scattering Stroke (``314a9604-34ec-4529-bd14-7b63be28669f``)
   - ``Counter target spell. Clash with an opponent. If you win, at the
     beginning of your next main phase, you may add an amount of {C} equal
     to that spell's mana value.``
2. Vengeful Rebirth (``522297b1-493a-4c62-a82a-3017c44183e8``)
   - ``Return target card from your graveyard to your hand. If you return a
     nonland card to your hand this way, Vengeful Rebirth deals damage equal
     to that card's mana value to any target.
     Exile Vengeful Rebirth.``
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
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.p2_damage_removal_05_choices import (
    ScatteringStrokeChoiceHandler,
    ScatteringStrokeManaChoiceHandler,
    VengefulRebirthChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_damage_removal_03_runtime import (
    P2_B5_01_INTENT_TYPES,
    P2_B5_01_OPS,
    SCATTERING_STROKE_CAPABILITY,
    SCATTERING_STROKE_EVENT,
    SCATTERING_STROKE_MANA_EVENT,
    SCATTERING_STROKE_MANA_OP,
    SCATTERING_STROKE_NAME,
    SCATTERING_STROKE_OP,
    SCATTERING_STROKE_ORACLE_ID,
    SCATTERING_STROKE_STATS_KEY,
    SCATTERING_STROKE_TEMPLATE_ID,
    VENGEFUL_REBIRTH_CAPABILITY,
    VENGEFUL_REBIRTH_EVENT,
    VENGEFUL_REBIRTH_NAME,
    VENGEFUL_REBIRTH_OP,
    VENGEFUL_REBIRTH_ORACLE_ID,
    VENGEFUL_REBIRTH_TEMPLATE_ID,
    ScatteringStrokeIntent,
    ScatteringStrokeManaIntent,
    VengefulRebirthIntent,
    bind_p2_b5_01_effect,
    check_scattering_stroke_main_phase_triggers,
    cleanup_scattering_stroke_riders,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb181(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Talrand, Sky Summoner",
            [
                ("Island", 48),
                ("Mountain", 47),
                ("Forest", 1),
                (SCATTERING_STROKE_NAME, 1),
                (VENGEFUL_REBIRTH_NAME, 1),
                ("Craw Wurm", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Arahbo, Roar of the World",
            [
                ("Forest", 96),
                ("Plains", 1),
                ("Grizzly Bears", 1),
                ("Savannah Lions", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=181),
        )

    def _put_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        name: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
        annotations: dict | None = None,
        insert_top: bool = False,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        assert rec is not None, f"Card not found in DB: {name}"
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
            owner=owner,
            controller=controller or owner,
        )
        engine.state.cards[object_id] = card
        zone_list = engine.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            if insert_top:
                zone_list.insert(0, object_id)
            else:
                zone_list.append(object_id)
        return card

    def _make_stack_item(
        self,
        *,
        stack_id: str,
        ref: str,
        label: str,
        kind: str = "spell",
        controller: str = "p2",
        card_object_id: str | None = None,
        source_object_id: str | None = None,
        context: dict | None = None,
    ) -> StackItem:
        return StackItem(
            ref=ref,
            stack_id=stack_id,
            label=label,
            kind=kind,
            controller=controller,
            card_object_id=card_object_id,
            source_object_id=source_object_id or card_object_id,
            context=dict(context or {}),
        )

    def test_registrations_and_wire_spec_p2_sb_181(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b5_01.json")
        self.assertTrue(spec_path.is_file())
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec_data["schema_version"], 1)
        for handler in spec_data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in P2_B5_01_OPS:
            self.assertIn(op, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(SCATTERING_STROKE_OP),
            ScatteringStrokeChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(SCATTERING_STROKE_MANA_OP),
            ScatteringStrokeManaChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(VENGEFUL_REBIRTH_OP),
            VengefulRebirthChoiceHandler,
        )
        for intent_cls in P2_B5_01_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn(SCATTERING_STROKE_NAME, face_names)
        self.assertIn(VENGEFUL_REBIRTH_NAME, face_names)

    def test_compile_oracle_cards_p2_sb_181(self) -> None:
        for name, expected_oid, expected_tpl, expected_cap in (
            (
                SCATTERING_STROKE_NAME,
                SCATTERING_STROKE_ORACLE_ID,
                SCATTERING_STROKE_TEMPLATE_ID,
                SCATTERING_STROKE_CAPABILITY,
            ),
            (
                VENGEFUL_REBIRTH_NAME,
                VENGEFUL_REBIRTH_ORACLE_ID,
                VENGEFUL_REBIRTH_TEMPLATE_ID,
                VENGEFUL_REBIRTH_CAPABILITY,
            ),
        ):
            rec = self.db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)
            compiled = compile_oracle_card(rec)
            all_nodes = [n for face in compiled.faces for n in face.nodes]
            templates = {getattr(n, "template_id", None) for n in all_nodes}
            self.assertIn(expected_tpl, templates, f"{name} templates={templates}")
            matched = [n for n in all_nodes if getattr(n, "template_id", None) == expected_tpl]
            self.assertTrue(all(getattr(n, "lowerable", False) for n in matched))
            self.assertEqual(len(matched), 1)

    def test_scattering_stroke_counter_clash_win_and_delayed_mana_p2_sb_181(self) -> None:
        engine = self._create_engine()
        src = self._put_card(
            engine,
            object_id="101",
            ref="obj:ss",
            name=SCATTERING_STROKE_NAME,
            owner="p1",
            zone="stack",
        )
        # Spell to counter: Craw Wurm (MV 6)
        wurm = self._put_card(
            engine,
            object_id="102",
            ref="obj:wurm_spell",
            name="Craw Wurm",
            owner="p2",
            zone="stack",
        )
        stack_item = self._make_stack_item(
            stack_id="stack-102",
            ref="stack:wurm",
            label="Craw Wurm",
            kind="spell",
            controller="p2",
            card_object_id=wurm.object_id,
        )
        engine.state.stack.append(stack_item)

        # Put high-MV card on top of p1's library (Craw Wurm MV 6) and low-MV on p2's (Grizzly Bears MV 2)
        p1_top = self._put_card(
            engine,
            object_id="103",
            ref="obj:p1_top",
            name="Craw Wurm",
            owner="p1",
            zone="library",
            insert_top=True,
        )
        p2_top = self._put_card(
            engine,
            object_id="104",
            ref="obj:p2_top",
            name="Grizzly Bears",
            owner="p2",
            zone="library",
            insert_top=True,
        )

        # Bind effect via stack_effect_binding
        ss_item = self._make_stack_item(
            stack_id="stack-101",
            ref="stack:ss",
            label=SCATTERING_STROKE_NAME,
            kind="spell",
            controller="p1",
            card_object_id=src.object_id,
            source_object_id=src.object_id,
            context={"target_stack_id": "stack-102", "actor_placement": "bottom", "opponent_placement": "top"},
        )
        raw_effect = {"op": SCATTERING_STROKE_OP, "p2_b5_01_version": 1, "player": "$controller"}
        bound_item, bound_eff = _bind_original_occurrence_result(engine, ss_item, raw_effect)
        self.assertIs(bound_item, ss_item)
        self.assertEqual(bound_eff["target_stack_id"], "stack-102")

        handler = ScatteringStrokeChoiceHandler()
        prep = handler.prepare(bound_eff, engine)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["countered"])
        self.assertEqual(details["countered_mana_value"], 6)
        self.assertTrue(details["clash_won"])
        self.assertTrue(details["delayed_mana_armed"])
        self.assertEqual(details["actor_placement"], "bottom")
        self.assertEqual(details["opponent_placement"], "top")

        # Countered spell removed from stack and moved to p2 graveyard
        self.assertNotIn(stack_item, engine.state.stack)
        self.assertEqual(wurm.zone, "graveyard")

        # Placement verified: p1 top moved to bottom; p2 top stayed on top
        self.assertEqual(engine.state.players["p1"].zones["library"][-1], p1_top.object_id)
        self.assertEqual(engine.state.players["p2"].zones["library"][0], p2_top.object_id)

        # Event emitted
        self.assertTrue(any(e.code == SCATTERING_STROKE_EVENT for e in engine.state.events))

        # Trigger delayed mana at beginning of p1's next main phase
        riders = engine.state.players["p1"].stats[SCATTERING_STROKE_STATS_KEY]
        self.assertEqual(len(riders), 1)
        fired = check_scattering_stroke_main_phase_triggers(engine, "p1")
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["op"], SCATTERING_STROKE_MANA_OP)
        self.assertEqual(fired[0]["amount"], 6)

        # Second check does not double-fire
        self.assertEqual(check_scattering_stroke_main_phase_triggers(engine, "p1"), ())

        # Prompt player for optional {C} mana, then accept
        mana_handler = ScatteringStrokeManaChoiceHandler()
        m_prep = mana_handler.prepare(fired[0], engine)
        self.assertIsNotNone(m_prep.request)
        self.assertIsInstance(m_prep.request.choice, ScalarChoice)
        m_comp = mana_handler.complete(m_prep.continuation_effect, {"add_mana": True}, engine)
        _, m_details = execute_creation_intent(engine, m_comp.intents[0])
        self.assertEqual(m_details["mana_added"], 6)
        self.assertEqual(engine.state.players["p1"].mana_pool.get("C"), 6)
        self.assertTrue(any(e.code == SCATTERING_STROKE_MANA_EVENT for e in engine.state.events))

        # Cleanup removes triggered rider
        self.assertEqual(cleanup_scattering_stroke_riders(engine, seat="p1"), 1)
        self.assertEqual(engine.state.players["p1"].stats[SCATTERING_STROKE_STATS_KEY], [])

    def test_scattering_stroke_clash_lose_and_empty_library_p2_sb_181(self) -> None:
        engine = self._create_engine()
        src = self._put_card(
            engine,
            object_id="201",
            ref="obj:ss2",
            name=SCATTERING_STROKE_NAME,
            owner="p1",
            zone="stack",
        )
        bear = self._put_card(
            engine,
            object_id="202",
            ref="obj:bear_spell",
            name="Grizzly Bears",
            owner="p2",
            zone="stack",
        )
        engine.state.stack.append(
            self._make_stack_item(
                stack_id="stack-202",
                ref="stack:bear",
                label="Grizzly Bears",
                kind="spell",
                controller="p2",
                card_object_id=bear.object_id,
            )
        )
        # Tie: both reveal Forest (MV 0) -> controller does NOT win
        self._put_card(
            engine, object_id="203", ref="obj:p1_f", name="Forest", owner="p1", zone="library", insert_top=True
        )
        self._put_card(
            engine, object_id="204", ref="obj:p2_f", name="Forest", owner="p2", zone="library", insert_top=True
        )

        # Prompt without presupplied target
        handler = ScatteringStrokeChoiceHandler()
        prep = handler.prepare(
            {"op": SCATTERING_STROKE_OP, "p2_b5_01_version": 1, "_actor": "p1", "_source_ref": src.ref},
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_stack_id": "nonexistent"}, engine)
        comp = handler.complete(prep.continuation_effect, {"target_stack_id": "stack-202"}, engine)
        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["countered"])
        self.assertFalse(details["clash_won"])
        self.assertFalse(details["delayed_mana_armed"])

        # Decline mana test
        m_handler = ScatteringStrokeManaChoiceHandler()
        m_intent = ScatteringStrokeManaIntent(actor="p1", source_ref=src.ref, amount=4, add_mana=False, turn_sequence=1)
        _, m_details = execute_creation_intent(engine, m_intent)
        self.assertEqual(m_details["mana_added"], 0)
        self.assertEqual(engine.state.players["p1"].mana_pool.get("C", 0), 0)

        # Empty opponent library -> controller wins clash per CR 701.23d
        engine.state.players["p2"].zones["library"] = []
        intent_empty = ScatteringStrokeIntent(
            actor="p1",
            source_ref=src.ref,
            target_stack_id=None,
            opponent_seat="p2",
            actor_placement="top",
            opponent_placement="top",
            turn_sequence=1,
        )
        _, e_details = execute_creation_intent(engine, intent_empty)
        self.assertTrue(e_details["clash_won"])
        self.assertTrue(e_details["delayed_mana_armed"])

    def test_vengeful_rebirth_nonland_damage_and_self_exile_p2_sb_181(self) -> None:
        engine = self._create_engine()
        src = self._put_card(
            engine,
            object_id="301",
            ref="obj:vr",
            name=VENGEFUL_REBIRTH_NAME,
            owner="p1",
            zone="stack",
        )
        wurm = self._put_card(
            engine,
            object_id="302",
            ref="obj:vr_wurm",
            name="Craw Wurm",
            owner="p1",
            zone="graveyard",
        )
        opp_creature = self._put_card(
            engine,
            object_id="303",
            ref="obj:opp_bear",
            name="Grizzly Bears",
            owner="p2",
            zone="battlefield",
        )

        # Bind effect through stack_effect_binding
        vr_item = self._make_stack_item(
            stack_id="stack-301",
            ref="stack:vr",
            label=VENGEFUL_REBIRTH_NAME,
            kind="spell",
            controller="p1",
            card_object_id=src.object_id,
            source_object_id=src.object_id,
            context={"damage_target_ref": opp_creature.ref},
        )
        raw_effect = {"op": VENGEFUL_REBIRTH_OP, "p2_b5_01_version": 1, "player": "$controller"}
        bound = bind_p2_b5_01_effect(engine, vr_item, raw_effect)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["damage_target_ref"], opp_creature.ref)

        handler = VengefulRebirthChoiceHandler()
        prep = handler.prepare(bound, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn(wurm.ref, prep.request.choice.legal_refs)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"graveyard_card_ref": "obj:missing"}, engine)

        comp = handler.complete(prep.continuation_effect, {"graveyard_card_ref": wurm.ref}, engine)
        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["returned"])
        self.assertTrue(details["returned_is_nonland"])
        self.assertEqual(details["returned_mana_value"], 6)
        self.assertTrue(details["damage_dealt"])
        self.assertEqual(details["damage_amount"], 6)
        self.assertTrue(details["exiled_self"])
        self.assertEqual(wurm.zone, "hand")
        self.assertEqual(opp_creature.marked_damage, 6)
        self.assertEqual(src.zone, "exile")
        self.assertTrue(any(e.code == VENGEFUL_REBIRTH_EVENT for e in engine.state.events))

    def test_vengeful_rebirth_land_no_damage_and_player_damage_p2_sb_181(self) -> None:
        engine = self._create_engine()
        src = self._put_card(
            engine,
            object_id="401",
            ref="obj:vr_land",
            name=VENGEFUL_REBIRTH_NAME,
            owner="p1",
            zone="stack",
        )
        land = self._put_card(
            engine,
            object_id="402",
            ref="obj:gy_forest",
            name="Forest",
            owner="p1",
            zone="graveyard",
        )
        life_before = engine.state.players["p2"].life

        intent = VengefulRebirthIntent(
            actor="p1",
            source_ref=src.ref,
            graveyard_card_ref=land.ref,
            damage_target_ref="p2",
            turn_sequence=1,
        )
        _, details = execute_creation_intent(engine, intent)
        self.assertTrue(details["returned"])
        self.assertFalse(details["returned_is_nonland"])
        self.assertFalse(details["damage_dealt"])
        self.assertEqual(details["damage_amount"], 0)
        self.assertTrue(details["exiled_self"])
        self.assertEqual(land.zone, "hand")
        self.assertEqual(src.zone, "exile")
        self.assertEqual(engine.state.players["p2"].life, life_before)

        # Now return a nonland targeting player p2
        src2 = self._put_card(
            engine,
            object_id="403",
            ref="obj:vr_player",
            name=VENGEFUL_REBIRTH_NAME,
            owner="p1",
            zone="stack",
        )
        wurm2 = self._put_card(
            engine,
            object_id="404",
            ref="obj:gy_wurm2",
            name="Craw Wurm",
            owner="p1",
            zone="graveyard",
        )
        intent2 = VengefulRebirthIntent(
            actor="p1",
            source_ref=src2.ref,
            graveyard_card_ref=wurm2.ref,
            damage_target_ref="p2",
            turn_sequence=1,
        )
        _, details2 = execute_creation_intent(engine, intent2)
        self.assertTrue(details2["damage_dealt"])
        self.assertEqual(details2["damage_amount"], 6)
        self.assertEqual(details2["damage_target_kind"], "player")
        self.assertEqual(engine.state.players["p2"].life, life_before - 6)
        self.assertEqual(src2.zone, "exile")
