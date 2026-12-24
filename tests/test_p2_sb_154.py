"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-154`` (``p2-b4-34``).

Covers 2 cards:
1. Road of Return (``0007c283-5b7a-4c00-9ca1-b455c8dff8c3``)
   - ``Choose one —``
   - ``• Return target permanent card from your graveyard to your hand.``
   - ``• Put your commander into your hand from the command zone.``
   - ``Entwine {2}``
2. Runic Repetition (``8ab99b5e-c9e0-45c2-8df2-864ab0ad1caf``)
   - ``Return target exiled card with flashback you own to your hand.``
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
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.modal_spells_02_choices import (
    RoadOfReturnChoiceHandler,
    RunicRepetitionChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.modal_spells_road_runic_runtime import (
    P2_B4_34_INTENT_TYPES,
    P2_B4_34_OPS,
    ROAD_OF_RETURN_CAPABILITY,
    ROAD_OF_RETURN_EVENT,
    ROAD_OF_RETURN_HANDLER_ID,
    ROAD_OF_RETURN_MODE_BOTH,
    ROAD_OF_RETURN_MODE_COMMANDER,
    ROAD_OF_RETURN_MODE_GRAVEYARD,
    ROAD_OF_RETURN_NAME,
    ROAD_OF_RETURN_OP,
    ROAD_OF_RETURN_ORACLE_ID,
    RUNIC_REPETITION_CAPABILITY,
    RUNIC_REPETITION_EVENT,
    RUNIC_REPETITION_HANDLER_ID,
    RUNIC_REPETITION_NAME,
    RUNIC_REPETITION_OP,
    RUNIC_REPETITION_ORACLE_ID,
    RoadOfReturnIntent,
    RunicRepetitionIntent,
    bind_p2_b4_34_effect,
    execute_p2_b4_34_intent,
    legal_command_zone_commanders,
    legal_exiled_flashback_cards,
    legal_graveyard_permanent_cards,
)

# Real DB oracle_ids for fixture cards
AZUSA_ORACLE_ID = "6c2c8bf3-9bf8-4a86-89d3-3bb36260dc51"
TALRAND_ORACLE_ID = "ea1eb902-a23c-44ff-9169-19baf71de238"
SOL_RING_ORACLE_ID = "6ad8011d-3471-4369-9d68-b264cc027487"
LIGHTNING_BOLT_ORACLE_ID = "4457ed35-7c10-48c8-9776-456485fdf070"
THINK_TWICE_ORACLE_ID = "fa85c5a2-8e83-4624-a35a-a0bbf17ecbb4"
FAITHLESS_LOOTING_ORACLE_ID = "3d6fa57a-aa53-4b5c-b8af-a7612c823117"


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb154(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Azusa, Lost but Seeking",
            [("Forest", 98), (ROAD_OF_RETURN_NAME, 1)],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 98), (RUNIC_REPETITION_NAME, 1)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=154),
        )

    def _inject_card(
        self,
        engine: CommanderEngine,
        *,
        owner: str,
        zone: str,
        object_id: str,
        ref: str,
        oracle_id: str,
        printed_name: str,
        annotations: dict | None = None,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            owner=owner,
            controller=owner,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
        )
        engine.state.cards[object_id] = card
        zone_list = engine.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            zone_list.append(object_id)
        return card

    def _sink_for(self, engine: CommanderEngine) -> SimpleNamespace:
        def _log(actor: str, code: str, summary: str, details: dict) -> None:
            from quorune.model import Event
            state = engine.state
            turn_seq = (
                state.turn_history.turn_sequence
                if getattr(state, "turn_history", None) is not None
                else 0
            )
            state.events.append(
                Event(
                    event_id=len(state.events) + 1,
                    revision=getattr(state, "revision", 0),
                    turn_sequence=turn_seq,
                    active_player=getattr(state, "active_player", actor),
                    phase=getattr(state, "phase", "main"),
                    step=getattr(state, "step", "main"),
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )

        return SimpleNamespace(
            state=engine.state,
            db=self.db,
            move_card=engine.move_card,
            _log=_log,
        )

    def _ctx(self, engine: CommanderEngine, actor: str) -> SimpleNamespace:
        return SimpleNamespace(state=engine.state, db=self.db, actor=actor)

    def test_wire_spec_and_registration_p2_sb_154(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_34.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        names = {h["card_name"] for h in data["handlers"]}
        self.assertEqual(names, {ROAD_OF_RETURN_NAME, RUNIC_REPETITION_NAME})
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_names: set[str] = set()
        for handler in loaded:
            loaded_names.update(handler.face_names)
        self.assertIn(ROAD_OF_RETURN_NAME, loaded_names)
        self.assertIn(RUNIC_REPETITION_NAME, loaded_names)

        registry = default_semantic_choice_registry()
        for op in P2_B4_34_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))
        for intent_cls in P2_B4_34_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        engine = self._create_engine()
        item = SimpleNamespace(
            controller="p1",
            source_object_id="",
            ref="stk-1",
        )
        bound_road = bind_p2_b4_34_effect(
            engine,
            item,
            {"op": ROAD_OF_RETURN_OP, "p2_b4_34_version": 1},
        )
        self.assertEqual(bound_road["_actor"], "p1")
        self.assertEqual(bound_road["_source_ref"], "stk-1")

        bound_runic = bind_p2_b4_34_effect(
            engine,
            item,
            {"op": RUNIC_REPETITION_OP, "p2_b4_34_version": 1},
        )
        self.assertEqual(bound_runic["_actor"], "p1")
        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_34_effect(
                engine,
                item,
                {"op": ROAD_OF_RETURN_OP, "p2_b4_34_version": 99},
            )

    def test_road_of_return_graveyard_mode_and_legality_p2_sb_154(self) -> None:
        engine = self._create_engine()
        sink = self._sink_for(engine)
        ctx = self._ctx(engine, "p1")

        perm = self._inject_card(
            engine,
            owner="p1",
            zone="graveyard",
            object_id="oid-sol-ring-gy",
            ref="ref-sol-ring-gy",
            oracle_id=SOL_RING_ORACLE_ID,
            printed_name="Sol Ring",
            annotations={"type_line": "Artifact"},
        )
        self._inject_card(
            engine,
            owner="p1",
            zone="graveyard",
            object_id="oid-bolt-gy",
            ref="ref-bolt-gy",
            oracle_id=LIGHTNING_BOLT_ORACLE_ID,
            printed_name="Lightning Bolt",
            annotations={"type_line": "Instant"},
        )
        self._inject_card(
            engine,
            owner="p2",
            zone="graveyard",
            object_id="oid-opp-ring-gy",
            ref="ref-opp-ring-gy",
            oracle_id=SOL_RING_ORACLE_ID,
            printed_name="Sol Ring",
            annotations={"type_line": "Artifact"},
        )

        legal = legal_graveyard_permanent_cards(ctx, "p1")
        self.assertEqual([c.ref for c in legal], [perm.ref])

        handler = RoadOfReturnChoiceHandler()
        # Step 1: mode prompt
        prep1 = handler.prepare(
            {"op": ROAD_OF_RETURN_OP, "p2_b4_34_version": 1, "_actor": "p1", "_source_ref": "road-1"},
            ctx,
        )
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)

        comp1 = handler.complete(
            prep1.continuation_effect,
            {"mode": ROAD_OF_RETURN_MODE_GRAVEYARD},
            ctx,
        )
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Step 2: graveyard permanent target prompt
        prep2 = handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ObjectChoice)
        self.assertEqual(prep2.request.choice.legal_refs, (perm.ref,))

        comp2 = handler.complete(
            prep2.continuation_effect,
            {"target_ref": perm.ref},
            ctx,
        )
        self.assertEqual(len(comp2.intents), 1)
        actor, _ = execute_creation_intent(sink, comp2.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(engine.state.cards[perm.object_id].zone, "hand")
        self.assertEqual(engine.state.cards["oid-bolt-gy"].zone, "graveyard")
        self.assertEqual(engine.state.cards["oid-opp-ring-gy"].zone, "graveyard")
        self.assertTrue(
            any(e.code == ROAD_OF_RETURN_EVENT for e in engine.state.events)
        )

    def test_road_of_return_commander_mode_p2_sb_154(self) -> None:
        engine = self._create_engine()
        sink = self._sink_for(engine)
        ctx = self._ctx(engine, "p1")

        cmd_cards = legal_command_zone_commanders(ctx, "p1")
        self.assertEqual(len(cmd_cards), 1)
        cmd = cmd_cards[0]
        self.assertEqual(cmd.printed_name, "Azusa, Lost but Seeking")

        handler = RoadOfReturnChoiceHandler()
        prep = handler.prepare(
            {
                "op": ROAD_OF_RETURN_OP,
                "p2_b4_34_version": 1,
                "_actor": "p1",
                "_source_ref": "road-2",
                "mode": ROAD_OF_RETURN_MODE_COMMANDER,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_p2_b4_34_intent(sink, prep.preparation_intents[0])
        self.assertEqual(engine.state.cards[cmd.object_id].zone, "hand")

    def test_road_of_return_entwined_both_modes_p2_sb_154(self) -> None:
        engine = self._create_engine()
        sink = self._sink_for(engine)
        ctx = self._ctx(engine, "p1")

        cmd = legal_command_zone_commanders(ctx, "p1")[0]
        perm = self._inject_card(
            engine,
            owner="p1",
            zone="graveyard",
            object_id="oid-sol-ring-entwine",
            ref="ref-sol-ring-entwine",
            oracle_id=SOL_RING_ORACLE_ID,
            printed_name="Sol Ring",
            annotations={"type_line": "Artifact"},
        )

        handler = RoadOfReturnChoiceHandler()
        prep = handler.prepare(
            {
                "op": ROAD_OF_RETURN_OP,
                "p2_b4_34_version": 1,
                "_actor": "p1",
                "_source_ref": "road-3",
                "entwined": True,
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        comp = handler.complete(prep.continuation_effect, {"target_ref": perm.ref}, ctx)
        execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(engine.state.cards[perm.object_id].zone, "hand")
        self.assertEqual(engine.state.cards[cmd.object_id].zone, "hand")
        evt = [e for e in engine.state.events if e.code == ROAD_OF_RETURN_EVENT][-1]
        self.assertTrue(evt.details["entwined"])
        self.assertEqual(evt.details["mode"], ROAD_OF_RETURN_MODE_BOTH)

        # Entwined with empty graveyard still moves commander to hand.
        engine2 = self._create_engine()
        sink2 = self._sink_for(engine2)
        ctx2 = self._ctx(engine2, "p1")
        cmd2 = legal_command_zone_commanders(ctx2, "p1")[0]
        prep2 = handler.prepare(
            {
                "op": ROAD_OF_RETURN_OP,
                "p2_b4_34_version": 1,
                "_actor": "p1",
                "_source_ref": "road-4",
                "entwined": True,
            },
            ctx2,
        )
        self.assertIsNone(prep2.request)
        self.assertIsNotNone(prep2.auto_continue)
        execute_creation_intent(sink2, prep2.preparation_intents[0])
        self.assertEqual(engine2.state.cards[cmd2.object_id].zone, "hand")

    def test_runic_repetition_exiled_flashback_owned_p2_sb_154(self) -> None:
        engine = self._create_engine()
        sink = self._sink_for(engine)
        ctx = self._ctx(engine, "p2")

        # Legal: own face-up exiled card with flashback (Think Twice)
        legal_tt = self._inject_card(
            engine,
            owner="p2",
            zone="exile",
            object_id="oid-tt-exile",
            ref="ref-tt-exile",
            oracle_id=THINK_TWICE_ORACLE_ID,
            printed_name="Think Twice",
            annotations={"oracle_text": "Draw a card.\nFlashback {2}{U}"},
        )
        # Illegal: opponent's exiled card with flashback
        opp_fl = self._inject_card(
            engine,
            owner="p1",
            zone="exile",
            object_id="oid-fl-opp-exile",
            ref="ref-fl-opp-exile",
            oracle_id=FAITHLESS_LOOTING_ORACLE_ID,
            printed_name="Faithless Looting",
            annotations={"oracle_text": "Draw two cards, then discard two cards.\nFlashback {2}{R}"},
        )
        # Illegal: own exiled card without flashback
        no_fb = self._inject_card(
            engine,
            owner="p2",
            zone="exile",
            object_id="oid-bolt-exile",
            ref="ref-bolt-exile",
            oracle_id=LIGHTNING_BOLT_ORACLE_ID,
            printed_name="Lightning Bolt",
            annotations={"oracle_text": "Lightning Bolt deals 3 damage to any target."},
        )
        # Illegal: own face-down exiled card with flashback
        face_down_tt = self._inject_card(
            engine,
            owner="p2",
            zone="exile",
            object_id="oid-tt-facedown",
            ref="ref-tt-facedown",
            oracle_id=THINK_TWICE_ORACLE_ID,
            printed_name="Think Twice",
            annotations={"oracle_text": "Draw a card.\nFlashback {2}{U}", "face_down": True},
        )
        # Illegal: own card with flashback in graveyard (not exile)
        gy_tt = self._inject_card(
            engine,
            owner="p2",
            zone="graveyard",
            object_id="oid-tt-gy",
            ref="ref-tt-gy",
            oracle_id=THINK_TWICE_ORACLE_ID,
            printed_name="Think Twice",
            annotations={"oracle_text": "Draw a card.\nFlashback {2}{U}"},
        )

        legal = legal_exiled_flashback_cards(ctx, "p2")
        self.assertEqual([c.ref for c in legal], [legal_tt.ref])

        handler = RunicRepetitionChoiceHandler()
        prep = handler.prepare(
            {
                "op": RUNIC_REPETITION_OP,
                "p2_b4_34_version": 1,
                "_actor": "p2",
                "_source_ref": "runic-1",
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, (legal_tt.ref,))

        comp = handler.complete(prep.continuation_effect, {"target_ref": legal_tt.ref}, ctx)
        self.assertEqual(len(comp.intents), 1)
        execute_creation_intent(sink, comp.intents[0])

        self.assertEqual(engine.state.cards[legal_tt.object_id].zone, "hand")
        self.assertEqual(engine.state.cards[opp_fl.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[no_fb.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[face_down_tt.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[gy_tt.object_id].zone, "graveyard")
        self.assertTrue(
            any(e.code == RUNIC_REPETITION_EVENT for e in engine.state.events)
        )

    def test_error_handling_p2_sb_154(self) -> None:
        engine = self._create_engine()
        ctx = self._ctx(engine, "p1")
        road = RoadOfReturnChoiceHandler()
        runic = RunicRepetitionChoiceHandler()

        with self.assertRaises(SemanticChoiceError):
            road.prepare({"op": ROAD_OF_RETURN_OP, "p2_b4_34_version": 2}, ctx)
        with self.assertRaises(SemanticChoiceError):
            road.prepare({"op": ROAD_OF_RETURN_OP, "p2_b4_34_version": 1, "mode": "bad"}, ctx)
        with self.assertRaises(SemanticChoiceError):
            runic.prepare({"op": RUNIC_REPETITION_OP, "p2_b4_34_version": 2}, ctx)
        with self.assertRaises(SemanticNodeError):
            execute_p2_b4_34_intent(self._sink_for(engine), object())

        # Empty exile auto-continues cleanly for Runic Repetition
        prep_empty = runic.prepare(
            {"op": RUNIC_REPETITION_OP, "p2_b4_34_version": 1, "_actor": "p1", "_source_ref": "r-empty"},
            ctx,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(
            prep_empty.preparation_intents[0],
            RunicRepetitionIntent(actor="p1", source_ref="r-empty", target_ref=""),
        )
