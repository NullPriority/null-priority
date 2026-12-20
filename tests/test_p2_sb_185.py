"""Stage B real CommanderEngine tests for P2 Batch 5 ``p2-sb-185`` (``p2-b5-05``).

Covers 2 cards:
1. A Good Day to Die (``4c4559a5-a7a4-4a40-8a8f-e7375c741748``)
   - ``Target creature gets +2/+0 until end of turn. When that creature dies
     this turn, you draw a card.``
2. Cantankerous Captain (``2375e6e4-bea2-4fa2-b0d5-467e3076962c``)
   - ``At the beginning of combat on your turn, target creature you control gets
     +1/+0 until end of turn. Then that creature gains menace until end of turn
     if creatures you control have total power 8 or greater.``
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
    SemanticChoiceError,
)
from quorune.semantic_choices.static_control_good_cantankerous_choices import (
    AGoodDayToDieChoiceHandler,
    AGoodDayToDieDrawChoiceHandler,
    CantankerousCaptainChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_good_cantankerous_runtime import (
    A_GOOD_DAY_TO_DIE_CAPABILITY,
    A_GOOD_DAY_TO_DIE_DRAW_EVENT,
    A_GOOD_DAY_TO_DIE_DRAW_OP,
    A_GOOD_DAY_TO_DIE_EVENT,
    A_GOOD_DAY_TO_DIE_NAME,
    A_GOOD_DAY_TO_DIE_OP,
    A_GOOD_DAY_TO_DIE_ORACLE_ID,
    A_GOOD_DAY_TO_DIE_STATS_KEY,
    A_GOOD_DAY_TO_DIE_TEMPLATE_ID,
    CANTANKEROUS_CAPTAIN_CAPABILITY,
    CANTANKEROUS_CAPTAIN_EVENT,
    CANTANKEROUS_CAPTAIN_NAME,
    CANTANKEROUS_CAPTAIN_OP,
    CANTANKEROUS_CAPTAIN_ORACLE_ID,
    CANTANKEROUS_CAPTAIN_STATS_KEY,
    CANTANKEROUS_CAPTAIN_TEMPLATE_ID,
    P2_B5_05_INTENT_TYPES,
    P2_B5_05_OPS,
    AGoodDayToDieDrawIntent,
    AGoodDayToDieIntent,
    CantankerousCaptainIntent,
    a_good_day_to_die_power_bonus,
    bind_p2_b5_05_effect,
    cantankerous_captain_has_menace,
    cantankerous_captain_power_bonus,
    check_a_good_day_to_die_death_triggers,
    cleanup_a_good_day_to_die_eot_effects,
    cleanup_cantankerous_captain_eot_effects,
    p2_b5_05_effective_power,
    total_controlled_creature_power,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb185(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Kenrith, the Returned King",
            [
                ("Swamp", 48),
                ("Mountain", 48),
                (A_GOOD_DAY_TO_DIE_NAME, 1),
                (CANTANKEROUS_CAPTAIN_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [
                ("Island", 98),
                ("Savannah Lions", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=185),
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
    ) -> CardInstance:
        rec = self.db.lookup(name)
        assert rec is not None, f"Card not found in DB: {name}"
        inst = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            zone=zone,
            owner=owner,
            controller=controller or owner,
        )
        engine.state.cards[object_id] = inst
        pstate = engine.state.players[controller or owner]
        if zone == "battlefield":
            bf = pstate.zones.setdefault("battlefield", [])
            if object_id not in bf:
                bf.append(object_id)
        else:
            owner_zone = engine.state.players[owner].zones.setdefault(zone, [])
            if object_id not in owner_zone:
                owner_zone.append(object_id)
        return inst

    def _clear_battlefield(self, engine: CommanderEngine) -> None:
        for oid, card in list(engine.state.cards.items()):
            if card.zone == "battlefield":
                card.zone = "library"
                for pstate in engine.state.players.values():
                    bf = pstate.zones.get("battlefield", [])
                    if oid in bf:
                        bf.remove(oid)

    def _turn_seq(self, engine: CommanderEngine) -> int:
        return int(getattr(engine.state, "turn_sequence", 0) or 0)

    def _ctx(self, engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
        return SimpleNamespace(
            state=engine.state,
            card_db=engine.card_db,
            actor=actor,
        )

    def test_wire_specs_oracle_ir_and_registrations_p2_sb_185(self) -> None:
        die_rec = self.db.lookup(A_GOOD_DAY_TO_DIE_NAME)
        cap_rec = self.db.lookup(CANTANKEROUS_CAPTAIN_NAME)
        self.assertIsNotNone(die_rec)
        self.assertIsNotNone(cap_rec)
        self.assertEqual(die_rec.oracle_id, A_GOOD_DAY_TO_DIE_ORACLE_ID)
        self.assertEqual(cap_rec.oracle_id, CANTANKEROUS_CAPTAIN_ORACLE_ID)

        wire_spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b5_05.json"
        )
        wire_data = json.loads(wire_spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(wire_data["handlers"]), 2)
        for handler in wire_data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded_face_names = set()
        for handler in load_p2_wire_spec_handlers():
            loaded_face_names.update(handler.face_names)
        self.assertIn(A_GOOD_DAY_TO_DIE_NAME, loaded_face_names)
        self.assertIn(CANTANKEROUS_CAPTAIN_NAME, loaded_face_names)

        die_ir = compile_oracle_card(die_rec)
        cap_ir = compile_oracle_card(cap_rec)
        self.assertTrue(die_ir.faces)
        self.assertTrue(cap_ir.faces)
        self.assertEqual(
            wire_data["handlers"][0]["nodes"][0]["template_id"],
            A_GOOD_DAY_TO_DIE_TEMPLATE_ID,
        )
        self.assertEqual(
            wire_data["handlers"][0]["nodes"][0]["capability_deps"],
            [A_GOOD_DAY_TO_DIE_CAPABILITY],
        )
        self.assertEqual(
            wire_data["handlers"][1]["nodes"][0]["template_id"],
            CANTANKEROUS_CAPTAIN_TEMPLATE_ID,
        )
        self.assertEqual(
            wire_data["handlers"][1]["nodes"][0]["capability_deps"],
            [CANTANKEROUS_CAPTAIN_CAPABILITY],
        )

        registry = default_semantic_choice_registry()
        for op in P2_B5_05_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B5_05_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        frag_path = (
            Path(__file__).resolve().parents[1]
            / "local"
            / "cap-fragments"
            / "p2_sb_185.json"
        )
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-185")
            self.assertIn(A_GOOD_DAY_TO_DIE_CAPABILITY, frag["capabilities"])
            self.assertIn(CANTANKEROUS_CAPTAIN_CAPABILITY, frag["capabilities"])

    def test_a_good_day_to_die_pump_death_draw_and_cr400_7_p2_sb_185(self) -> None:
        engine = self._create_engine()
        self._clear_battlefield(engine)
        ctx = self._ctx(engine, "p1")

        bear = self._put_card(
            engine,
            object_id="obj_bear_1",
            ref="ref_bear",
            name="Grizzly Bears",
            owner="p1",
        )
        self._put_card(
            engine,
            object_id="obj_swamp_1",
            ref="ref_swamp",
            name="Swamp",
            owner="p1",
        )

        handler = AGoodDayToDieChoiceHandler()
        effect = {
            "op": A_GOOD_DAY_TO_DIE_OP,
            "p2_b5_05_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_spell_1",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("ref_bear",))

        comp = handler.complete(prep.continuation_effect, {"target_ref": "ref_bear"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], AGoodDayToDieIntent)

        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["applied"])
        self.assertEqual(a_good_day_to_die_power_bonus(engine, bear), 2)
        self.assertEqual(p2_b5_05_effective_power(engine, bear), 4)
        self.assertTrue(any(e.code == A_GOOD_DAY_TO_DIE_EVENT for e in engine.state.events))

        # CR 400.7: a new object with the same ref gets no pump and does not fire trigger.
        del engine.state.cards["obj_bear_1"]
        new_bear = self._put_card(
            engine,
            object_id="obj_bear_2",
            ref="ref_bear",
            name="Grizzly Bears",
            owner="p1",
        )
        self.assertEqual(a_good_day_to_die_power_bonus(engine, new_bear), 0)
        self.assertEqual(
            check_a_good_day_to_die_death_triggers(engine, "obj_bear_2"),
            (),
        )

        # Original object dies this turn -> delayed draw trigger fires once.
        fired = check_a_good_day_to_die_death_triggers(engine, "obj_bear_1")
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["op"], A_GOOD_DAY_TO_DIE_DRAW_OP)
        self.assertEqual(fired[0]["_actor"], "p1")
        self.assertEqual(
            check_a_good_day_to_die_death_triggers(engine, "obj_bear_1"),
            (),
        )

        # Resolve the delayed draw trigger.
        hand_before = len(engine.state.players["p1"].zones.get("hand", []))
        lib_before = len(engine.state.players["p1"].zones.get("library", []))
        draw_handler = AGoodDayToDieDrawChoiceHandler()
        draw_prep = draw_handler.prepare(fired[0], ctx)
        self.assertIsNone(draw_prep.request)
        self.assertIsNotNone(draw_prep.auto_continue)
        self.assertEqual(len(draw_prep.preparation_intents), 1)
        self.assertIsInstance(draw_prep.preparation_intents[0], AGoodDayToDieDrawIntent)

        _, draw_details = execute_creation_intent(engine, draw_prep.preparation_intents[0])
        self.assertTrue(draw_details["drew"])
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), hand_before + 1)
        self.assertEqual(len(engine.state.players["p1"].zones["library"]), lib_before - 1)
        self.assertTrue(any(e.code == A_GOOD_DAY_TO_DIE_DRAW_EVENT for e in engine.state.events))

        # Cleanup removes rider from stats.
        removed = cleanup_a_good_day_to_die_eot_effects(engine, turn_sequence=self._turn_seq(engine))
        self.assertEqual(removed, 1)
        self.assertEqual(engine.state.players["p1"].stats.get(A_GOOD_DAY_TO_DIE_STATS_KEY), [])

    def test_a_good_day_to_die_no_legal_targets_and_illegal_response_p2_sb_185(self) -> None:
        engine = self._create_engine()
        self._clear_battlefield(engine)
        ctx = self._ctx(engine, "p1")

        handler = AGoodDayToDieChoiceHandler()
        effect = {
            "op": A_GOOD_DAY_TO_DIE_OP,
            "p2_b5_05_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_spell_2",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertFalse(details["applied"])

        self._put_card(
            engine,
            object_id="obj_bear_legal",
            ref="ref_bear_legal",
            name="Grizzly Bears",
            owner="p1",
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"target_ref": "ref_not_legal"}, ctx)

    def test_cantankerous_captain_pump_and_ferocious_menace_threshold_p2_sb_185(self) -> None:
        engine = self._create_engine()
        self._clear_battlefield(engine)
        ctx = self._ctx(engine, "p1")

        captain = self._put_card(
            engine,
            object_id="obj_captain_1",
            ref="ref_captain",
            name=CANTANKEROUS_CAPTAIN_NAME,
            owner="p1",
        )
        bear_a = self._put_card(
            engine,
            object_id="obj_bear_a",
            ref="ref_bear_a",
            name="Grizzly Bears",
            owner="p1",
        )
        bear_b = self._put_card(
            engine,
            object_id="obj_bear_b",
            ref="ref_bear_b",
            name="Grizzly Bears",
            owner="p1",
        )
        self._put_card(
            engine,
            object_id="obj_opp_lions",
            ref="ref_opp_lions",
            name="Savannah Lions",
            owner="p2",
            controller="p2",
        )

        # Total power before trigger: 2 + 2 + 2 = 6 -> after +1/+0 = 7 (< 8) -> no menace.
        self.assertEqual(total_controlled_creature_power(engine, "p1"), 6)

        handler = CantankerousCaptainChoiceHandler()
        effect = {
            "op": CANTANKEROUS_CAPTAIN_OP,
            "p2_b5_05_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_captain",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIn("ref_captain", prep.request.choice.legal_refs)
        self.assertIn("ref_bear_a", prep.request.choice.legal_refs)
        self.assertIn("ref_bear_b", prep.request.choice.legal_refs)
        self.assertNotIn("ref_opp_lions", prep.request.choice.legal_refs)

        comp = handler.complete(prep.continuation_effect, {"target_ref": "ref_captain"}, ctx)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], CantankerousCaptainIntent)
        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["applied"])
        self.assertEqual(details["total_power"], 7)
        self.assertFalse(details["gains_menace"])
        self.assertEqual(cantankerous_captain_power_bonus(engine, captain), 1)
        self.assertFalse(cantankerous_captain_has_menace(engine, captain))
        self.assertTrue(any(e.code == CANTANKEROUS_CAPTAIN_EVENT for e in engine.state.events))

        # Second trigger on bear_a: total power before = 7 -> after +1/+0 = 8 (>= 8) -> gains menace!
        comp2 = handler.complete(prep.continuation_effect, {"target_ref": "ref_bear_a"}, ctx)
        _, details2 = execute_creation_intent(engine, comp2.intents[0])
        self.assertTrue(details2["applied"])
        self.assertEqual(details2["total_power"], 8)
        self.assertTrue(details2["gains_menace"])
        self.assertEqual(cantankerous_captain_power_bonus(engine, bear_a), 1)
        self.assertTrue(cantankerous_captain_has_menace(engine, bear_a))
        self.assertEqual(p2_b5_05_effective_power(engine, bear_a), 3)
        self.assertEqual(p2_b5_05_effective_power(engine, bear_b), 2)

        # CR 400.7: a new object with same ref gets 0 bonus and no menace.
        del engine.state.cards["obj_bear_a"]
        new_bear_a = self._put_card(
            engine,
            object_id="obj_bear_a_new",
            ref="ref_bear_a",
            name="Grizzly Bears",
            owner="p1",
        )
        self.assertEqual(cantankerous_captain_power_bonus(engine, new_bear_a), 0)
        self.assertFalse(cantankerous_captain_has_menace(engine, new_bear_a))

        removed = cleanup_cantankerous_captain_eot_effects(
            engine, turn_sequence=self._turn_seq(engine)
        )
        self.assertEqual(removed, 2)
        self.assertEqual(engine.state.players["p1"].stats.get(CANTANKEROUS_CAPTAIN_STATS_KEY), [])
        self.assertEqual(cantankerous_captain_power_bonus(engine, captain), 0)
        self.assertFalse(cantankerous_captain_has_menace(engine, captain))

    def test_cantankerous_captain_no_targets_and_stack_binding_p2_sb_185(self) -> None:
        engine = self._create_engine()
        self._clear_battlefield(engine)
        ctx = self._ctx(engine, "p1")

        handler = CantankerousCaptainChoiceHandler()
        effect = {
            "op": CANTANKEROUS_CAPTAIN_OP,
            "p2_b5_05_version": 1,
            "_actor": "p1",
            "_source_ref": "ref_captain",
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertFalse(details["applied"])

        # Opponent creature is rejected as target.
        self._put_card(
            engine,
            object_id="obj_opp_1",
            ref="ref_opp_1",
            name="Savannah Lions",
            owner="p2",
            controller="p2",
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, {"target_ref": "ref_opp_1"}, ctx)

        # Stack binding via bind_p2_b5_05_effect and _bind_original_occurrence_result.
        self._put_card(
            engine,
            object_id="obj_cap_src",
            ref="ref_cap_src",
            name=CANTANKEROUS_CAPTAIN_NAME,
            owner="p1",
        )
        fake_item = SimpleNamespace(
            controller="p1",
            source_object_id="obj_cap_src",
            card_object_id=None,
            context={"target_ref": "ref_cap_src"},
            targets=(),
        )
        raw_effect = {
            "op": CANTANKEROUS_CAPTAIN_OP,
            "p2_b5_05_version": 1,
        }
        bound = bind_p2_b5_05_effect(engine, fake_item, raw_effect)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_cap_src")
        self.assertEqual(bound["target_ref"], "ref_cap_src")

        _, bound_via_dispatcher = _bind_original_occurrence_result(
            engine, fake_item, raw_effect
        )
        self.assertEqual(bound_via_dispatcher["op"], CANTANKEROUS_CAPTAIN_OP)
        self.assertEqual(bound_via_dispatcher["_actor"], "p1")

        with self.assertRaises(SemanticNodeError):
            bind_p2_b5_05_effect(
                engine, fake_item, {"op": CANTANKEROUS_CAPTAIN_OP, "p2_b5_05_version": 99}
            )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare({"op": CANTANKEROUS_CAPTAIN_OP, "p2_b5_05_version": 99}, ctx)


if __name__ == "__main__":
    unittest.main()
