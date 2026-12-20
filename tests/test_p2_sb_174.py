"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-174`` (``p2-b4-54``).

Covers 2 cards:
1. Reincarnation (``d6bf5e22-8d33-43a9-8824-435068e0a87a``)
   - ``Choose target creature. When that creature dies this turn, return a
     creature card from its owner's graveyard to the battlefield under the
     control of that creature's owner.``
2. Serene Master (``2ce0d583-81ca-4dca-bde0-52f86b683afd``)
   - ``Whenever this creature blocks, exchange its power and the power of
     target creature it's blocking until end of combat.``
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
from quorune.semantic_choices.reanimate_graveyard_01_choices import (
    ReincarnationChoiceHandler,
    ReincarnationReturnChoiceHandler,
    SereneMasterChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.reanimate_graveyard_reincarnation_serene_runtime import (
    P2_B4_54_INTENT_TYPES,
    P2_B4_54_OPS,
    REINCARNATION_CAPABILITY,
    REINCARNATION_EVENT,
    REINCARNATION_NAME,
    REINCARNATION_OP,
    REINCARNATION_ORACLE_ID,
    REINCARNATION_RETURN_EVENT,
    REINCARNATION_RETURN_OP,
    REINCARNATION_STATS_KEY,
    REINCARNATION_TEMPLATE_ID,
    SERENE_MASTER_CAPABILITY,
    SERENE_MASTER_EVENT,
    SERENE_MASTER_NAME,
    SERENE_MASTER_OP,
    SERENE_MASTER_ORACLE_ID,
    SERENE_MASTER_STATS_KEY,
    SERENE_MASTER_TEMPLATE_ID,
    ReincarnationIntent,
    ReincarnationReturnIntent,
    SereneMasterIntent,
    bind_p2_b4_54_effect,
    check_reincarnation_death_triggers,
    cleanup_reincarnation_riders,
    cleanup_serene_master_eoc_effects,
    serene_master_effective_power,
    serene_master_power_override,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb174(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Arahbo, Roar of the World",
            [
                ("Forest", 48),
                ("Plains", 48),
                (REINCARNATION_NAME, 1),
                (SERENE_MASTER_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [
                ("Island", 97),
                ("Savannah Lions", 1),
                ("Craw Wurm", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=174),
        )

    def _put_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        name: str,
        owner: str,
        controller: str,
        zone: str,
        counters: dict[str, int] | None = None,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        self.assertIsNotNone(rec, f"Card {name!r} not found in DB")
        card = CardInstance(
            object_id=str(object_id),
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations={},
            zone=zone,
            owner=owner,
            controller=controller,
        )
        if counters:
            card.counters = dict(counters)
        engine.state.cards[card.object_id] = card
        zlist = engine.state.players[owner].zones.setdefault(zone, [])
        if card.object_id not in zlist:
            zlist.append(card.object_id)
        if zone == "battlefield" and controller != owner:
            # Ensure controller zone list also doesn't duplicate
            pass
        return card

    def test_wire_spec_and_registration_p2_sb_174(self) -> None:
        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_54.json")
        self.assertTrue(spec_path.is_file(), f"Missing {spec_path}")
        raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw_spec["schema_version"], 1)
        self.assertEqual(len(raw_spec["handlers"]), 2)
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        matched_faces = {
            name
            for h in loaded
            for name in h.face_names
            if name in {REINCARNATION_NAME, SERENE_MASTER_NAME}
        }
        self.assertEqual(matched_faces, {REINCARNATION_NAME, SERENE_MASTER_NAME})

        # Verify oracle IR compiles and matches wire spec exact_material
        reinc_rec = self.db.lookup(REINCARNATION_NAME)
        sm_rec = self.db.lookup(SERENE_MASTER_NAME)
        self.assertEqual(reinc_rec.oracle_id, REINCARNATION_ORACLE_ID)
        self.assertEqual(sm_rec.oracle_id, SERENE_MASTER_ORACLE_ID)

        reinc_ir = compile_oracle_card(reinc_rec)
        sm_ir = compile_oracle_card(sm_rec)
        self.assertTrue(reinc_ir.faces)
        self.assertTrue(sm_ir.faces)

        # Verify choice registry registrations
        registry = default_semantic_choice_registry()
        for op in P2_B4_54_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        self.assertIsInstance(
            registry.handler_for_operation(REINCARNATION_OP),
            ReincarnationChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(REINCARNATION_RETURN_OP),
            ReincarnationReturnChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(SERENE_MASTER_OP),
            SereneMasterChoiceHandler,
        )

        # Verify creation intent registrations
        for intent_cls in P2_B4_54_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        # Verify stack effect binding
        engine = self._create_engine()
        item = SimpleNamespace(
            controller="p1",
            source_object_id="9001",
            card_object_id=None,
            targets=("tgt_1",),
            context={"blocking_refs": ("blk_1",)},
        )
        bound = bind_p2_b4_54_effect(
            engine,
            item,
            {"op": SERENE_MASTER_OP, "p2_b4_54_version": 1},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["target_ref"], "tgt_1")
        self.assertEqual(bound["blocking_refs"], ("blk_1",))

        _, bound_via_hook = _bind_original_occurrence_result(
            engine,
            item,
            {"op": REINCARNATION_OP, "p2_b4_54_version": 1},
        )
        self.assertEqual(bound_via_hook["op"], REINCARNATION_OP)
        self.assertEqual(bound_via_hook["target_ref"], "tgt_1")

        # Verify capability & template constants match spec
        self.assertEqual(
            raw_spec["handlers"][0]["nodes"][0]["template_id"],
            REINCARNATION_TEMPLATE_ID,
        )
        self.assertEqual(
            raw_spec["handlers"][0]["nodes"][0]["capability_deps"],
            [REINCARNATION_CAPABILITY],
        )
        self.assertEqual(
            raw_spec["handlers"][1]["nodes"][0]["template_id"],
            SERENE_MASTER_TEMPLATE_ID,
        )
        self.assertEqual(
            raw_spec["handlers"][1]["nodes"][0]["capability_deps"],
            [SERENE_MASTER_CAPABILITY],
        )

    def test_reincarnation_delayed_death_reanimate_p2_sb_174(self) -> None:
        engine = self._create_engine()
        reinc = self._put_card(
            engine,
            object_id="8001",
            ref="obj_reinc_1",
            name=REINCARNATION_NAME,
            owner="p1",
            controller="p1",
            zone="stack",
        )
        # P2 owns Grizzly Bears, currently controlled by P1 (stolen creature!)
        stolen = self._put_card(
            engine,
            object_id="8002",
            ref="obj_bear_stolen",
            name="Grizzly Bears",
            owner="p2",
            controller="p1",
            zone="battlefield",
        )
        # P2 also has Craw Wurm in P2's graveyard
        wurm = self._put_card(
            engine,
            object_id="8003",
            ref="obj_wurm_gy",
            name="Craw Wurm",
            owner="p2",
            controller="p2",
            zone="graveyard",
        )

        # 1. Prepare and complete Reincarnation targeting the stolen bear
        handler = ReincarnationChoiceHandler()
        effect = {
            "op": REINCARNATION_OP,
            "p2_b4_54_version": 1,
            "_actor": "p1",
            "_source_ref": reinc.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertIn(stolen.ref, prep.request.choice.legal_refs)

        comp = handler.complete(prep.continuation_effect, {"target_ref": stolen.ref}, engine)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ReincarnationIntent)

        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["armed"])
        self.assertEqual(details["target_owner"], "p2")
        self.assertTrue(any(e.code == REINCARNATION_EVENT for e in engine.state.events))
        self.assertEqual(len(engine.state.players["p1"].stats[REINCARNATION_STATS_KEY]), 1)

        # 2. Simulate the bear dying this turn
        stolen.zone = "graveyard"
        engine.state.players["p2"].zones["battlefield"].remove(stolen.object_id)
        engine.state.players["p2"].zones["graveyard"].append(stolen.object_id)

        fired = check_reincarnation_death_triggers(engine, stolen.object_id)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0]["op"], REINCARNATION_RETURN_OP)
        self.assertEqual(fired[0]["_actor"], "p1")
        self.assertEqual(fired[0]["target_owner"], "p2")

        # Dying again / checking twice does not refire (CR 603.7)
        self.assertEqual(check_reincarnation_death_triggers(engine, stolen.object_id), ())

        # 3. Resolve delayed trigger: P1 chooses Craw Wurm from P2's graveyard
        ret_handler = ReincarnationReturnChoiceHandler()
        ret_prep = ret_handler.prepare(fired[0], engine)
        self.assertIsNotNone(ret_prep.request)
        self.assertIn(wurm.ref, ret_prep.request.choice.legal_refs)
        self.assertIn(stolen.ref, ret_prep.request.choice.legal_refs)

        ret_comp = ret_handler.complete(
            ret_prep.continuation_effect, {"card_ref": wurm.ref}, engine
        )
        self.assertEqual(len(ret_comp.intents), 1)
        self.assertIsInstance(ret_comp.intents[0], ReincarnationReturnIntent)

        _, ret_details = execute_creation_intent(engine, ret_comp.intents[0])
        self.assertTrue(ret_details["returned"])
        # Returned under OWNER's (p2) control, NOT p1's!
        self.assertEqual(wurm.zone, "battlefield")
        self.assertEqual(wurm.controller, "p2")
        self.assertTrue(any(e.code == REINCARNATION_RETURN_EVENT for e in engine.state.events))

        # 4. Cleanup at end of turn
        removed = cleanup_reincarnation_riders(engine)
        self.assertEqual(removed, 1)
        self.assertEqual(engine.state.players["p1"].stats[REINCARNATION_STATS_KEY], [])

    def test_reincarnation_edge_cases_p2_sb_174(self) -> None:
        engine = self._create_engine()
        handler = ReincarnationChoiceHandler()
        # No creatures on battlefield -> auto-continue
        prep = handler.prepare(
            {
                "op": REINCARNATION_OP,
                "p2_b4_54_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_reinc_empty",
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, det = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertFalse(det["armed"])

        # Delayed trigger with no creature cards in owner's graveyard -> auto-continue
        ret_handler = ReincarnationReturnChoiceHandler()
        ret_prep = ret_handler.prepare(
            {
                "op": REINCARNATION_RETURN_OP,
                "p2_b4_54_version": 1,
                "_actor": "p1",
                "_source_ref": "obj_reinc_empty",
                "target_owner": "p2",
            },
            engine,
        )
        self.assertIsNone(ret_prep.request)
        self.assertIsNotNone(ret_prep.auto_continue)
        _, ret_det = execute_creation_intent(engine, ret_prep.preparation_intents[0])
        self.assertFalse(ret_det["returned"])

        # Illegal graveyard creature rejected
        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(
                {
                    "op": REINCARNATION_RETURN_OP,
                    "p2_b4_54_version": 1,
                    "_actor": "p1",
                    "_source_ref": "obj_reinc_empty",
                    "target_owner": "p2",
                },
                {"card_ref": "nonexistent_ref"},
                engine,
            )

    def test_serene_master_exchange_power_p2_sb_174(self) -> None:
        engine = self._create_engine()
        sm = self._put_card(
            engine,
            object_id="8101",
            ref="obj_serene_master",
            name=SERENE_MASTER_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        # Craw Wurm is 6/4; give it a +1/+1 counter so effective power is 7!
        wurm = self._put_card(
            engine,
            object_id="8102",
            ref="obj_attacking_wurm",
            name="Craw Wurm",
            owner="p2",
            controller="p2",
            zone="battlefield",
            counters={"+1/+1": 1},
        )

        self.assertEqual(serene_master_effective_power(engine, sm), 0)
        self.assertEqual(serene_master_effective_power(engine, wurm), 7)

        handler = SereneMasterChoiceHandler()
        effect = {
            "op": SERENE_MASTER_OP,
            "p2_b4_54_version": 1,
            "_actor": "p1",
            "_source_ref": sm.ref,
            "blocking_refs": (wurm.ref,),
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (wurm.ref,))

        comp = handler.complete(prep.continuation_effect, {"target_ref": wurm.ref}, engine)
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], SereneMasterIntent)

        _, details = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(details["exchanged"])
        self.assertEqual(details["old_source_power"], 0)
        self.assertEqual(details["old_target_power"], 7)
        self.assertEqual(details["new_source_power"], 7)
        self.assertEqual(details["new_target_power"], 0)
        self.assertTrue(any(e.code == SERENE_MASTER_EVENT for e in engine.state.events))
        self.assertEqual(len(engine.state.players["p1"].stats[SERENE_MASTER_STATS_KEY]), 1)

        # Effective powers are swapped until end of combat
        self.assertEqual(serene_master_effective_power(engine, sm), 7)
        self.assertEqual(serene_master_effective_power(engine, wurm), 0)
        self.assertEqual(serene_master_power_override(engine, sm), 7)
        self.assertEqual(serene_master_power_override(engine, wurm), 0)

        # Cleanup at end of combat restores original powers
        removed = cleanup_serene_master_eoc_effects(engine)
        self.assertEqual(removed, 1)
        self.assertIsNone(serene_master_power_override(engine, sm))
        self.assertEqual(serene_master_effective_power(engine, sm), 0)
        self.assertEqual(serene_master_effective_power(engine, wurm), 7)

    def test_serene_master_edge_cases_p2_sb_174(self) -> None:
        engine = self._create_engine()
        sm = self._put_card(
            engine,
            object_id="8201",
            ref="obj_sm_edge",
            name=SERENE_MASTER_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
        )
        wurm = self._put_card(
            engine,
            object_id="8202",
            ref="obj_wurm_edge",
            name="Craw Wurm",
            owner="p2",
            controller="p2",
            zone="battlefield",
        )

        # No blocked creatures -> auto-continue
        handler = SereneMasterChoiceHandler()
        prep = handler.prepare(
            {
                "op": SERENE_MASTER_OP,
                "p2_b4_54_version": 1,
                "_actor": "p1",
                "_source_ref": sm.ref,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        _, det = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertFalse(det["exchanged"])

        # Illegal blocked target rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                {
                    "op": SERENE_MASTER_OP,
                    "p2_b4_54_version": 1,
                    "_actor": "p1",
                    "_source_ref": sm.ref,
                    "blocking_refs": (wurm.ref,),
                },
                {"target_ref": "not_blocked_ref"},
                engine,
            )

        # CR 701.10a: if either creature left the battlefield, exchange does nothing
        wurm.zone = "graveyard"
        intent = SereneMasterIntent(
            actor="p1",
            source_ref=sm.ref,
            target_ref=wurm.ref,
            turn_sequence=0,
        )
        _, det_gone = execute_creation_intent(engine, intent)
        self.assertFalse(det_gone["exchanged"])
        self.assertEqual(det_gone["reason"], "creature_left_battlefield")
        self.assertIsNone(serene_master_power_override(engine, sm))


if __name__ == "__main__":
    unittest.main()
