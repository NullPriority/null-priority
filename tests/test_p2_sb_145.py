"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-145`` (``p2-b4-25``).

Covers 2 cards:
1. Tromokratis (``9aa2f27b-4c00-44c1-8bc4-014350f05b6d``)
   - ``Tromokratis has hexproof unless it's attacking or blocking.``
   - ``Tromokratis can't be blocked unless all creatures defending player
     controls block it.``
2. Open into Wonder (``d9688f6e-7163-408b-b32b-b9645aed1f8c``)
   - ``X target creatures can't be blocked this turn. Until end of turn, those
     creatures gain "Whenever this creature deals combat damage to a player,
     draw a card."``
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
from quorune.semantic_choices.p2_b4_25_choices import (
    OpenIntoWonderChoiceHandler,
    TromokratisAllBlockRestrictionChoiceHandler,
    TromokratisConditionalHexproofChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b4_25_runtime import (
    OPEN_INTO_WONDER_CAPABILITY,
    OPEN_INTO_WONDER_DRAW_EVENT,
    OPEN_INTO_WONDER_EVENT,
    OPEN_INTO_WONDER_HANDLER_ID,
    OPEN_INTO_WONDER_NAME,
    OPEN_INTO_WONDER_OP,
    OPEN_INTO_WONDER_ORACLE_ID,
    OPEN_INTO_WONDER_STATS_KEY,
    OPEN_INTO_WONDER_TEMPLATE_ID,
    P2_B4_25_INTENT_TYPES,
    P2_B4_25_OPS,
    TROMOKRATIS_ALL_BLOCK_CAPABILITY,
    TROMOKRATIS_ALL_BLOCK_EVENT,
    TROMOKRATIS_ALL_BLOCK_HANDLER_ID,
    TROMOKRATIS_ALL_BLOCK_OP,
    TROMOKRATIS_ALL_BLOCK_TEMPLATE_ID,
    TROMOKRATIS_HEXPROOF_CAPABILITY,
    TROMOKRATIS_HEXPROOF_EVENT,
    TROMOKRATIS_HEXPROOF_HANDLER_ID,
    TROMOKRATIS_HEXPROOF_OP,
    TROMOKRATIS_HEXPROOF_TEMPLATE_ID,
    TROMOKRATIS_NAME,
    TROMOKRATIS_ORACLE_ID,
    TROMOKRATIS_STATE_STATS_KEY,
    OpenIntoWonderIntent,
    TromokratisAllBlockRestrictionIntent,
    TromokratisConditionalHexproofIntent,
    bind_p2_b4_25_effect,
    card_cant_be_blocked_this_turn,
    clear_expired_open_into_wonder_riders,
    execute_p2_b4_25_intent,
    plan_open_into_wonder_combat_damage_triggers,
    resolve_open_into_wonder_combat_damage_draw,
    tromokratis_block_assignment_is_legal,
    tromokratis_has_hexproof,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb145(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            TROMOKRATIS_NAME,
            [("Island", 98), (OPEN_INTO_WONDER_NAME, 1)],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 99)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=145),
        )

    def _put_card_on_battlefield(
        self,
        engine: CommanderEngine,
        *,
        owner: str,
        ref: str,
        object_id: str,
        oracle_id: str,
        printed_name: str,
        type_line: str,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={"type_line": type_line},
            zone="battlefield",
        )
        card.owner = owner
        card.controller = owner
        engine.state.cards[object_id] = card
        bf = engine.state.players[owner].zones.setdefault("battlefield", [])
        if object_id not in bf:
            bf.append(object_id)
        return card

    def _put_library_cards(
        self,
        engine: CommanderEngine,
        owner: str,
        count: int,
        prefix: str = "lib",
    ) -> list[str]:
        lib = engine.state.players[owner].zones.setdefault("library", [])
        refs: list[str] = []
        for idx in range(count):
            oid = f"{prefix}-oid-{idx}"
            ref = f"{prefix}-ref-{idx}"
            c = CardInstance(
                object_id=oid,
                ref=ref,
                oracle_id=OPEN_INTO_WONDER_ORACLE_ID,
                printed_name="Island",
                marked_damage=0,
                annotations={"type_line": "Basic Land — Island"},
                zone="library",
            )
            c.owner = owner
            c.controller = owner
            engine.state.cards[oid] = c
            lib.insert(0, oid)
            refs.append(ref)
        return refs

    def test_wire_spec_and_compilation_p2_sb_145(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_25.json"
        )
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        by_name = {h["card_name"]: h for h in data["handlers"]}
        self.assertIn(TROMOKRATIS_NAME, by_name)
        self.assertIn(OPEN_INTO_WONDER_NAME, by_name)
        for handler in data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = [
            h
            for h in load_p2_wire_spec_handlers()
            if h.face_names & {TROMOKRATIS_NAME, OPEN_INTO_WONDER_NAME}
        ]
        self.assertEqual(len(handlers), 2)

        for name, expected_oid, expected_nodes in (
            (TROMOKRATIS_NAME, TROMOKRATIS_ORACLE_ID, 2),
            (OPEN_INTO_WONDER_NAME, OPEN_INTO_WONDER_ORACLE_ID, 1),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)
            ir = compile_oracle_card(rec)
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), expected_nodes)
            self.assertTrue(all(n.lowerable for n in nodes), f"Not all nodes lowerable for {name}")

        trom_nodes = compile_oracle_card(self.db.lookup(TROMOKRATIS_NAME)).faces[0].nodes
        self.assertEqual(trom_nodes[0].template_id, TROMOKRATIS_HEXPROOF_TEMPLATE_ID)
        self.assertEqual(trom_nodes[1].template_id, TROMOKRATIS_ALL_BLOCK_TEMPLATE_ID)
        oiw_nodes = compile_oracle_card(self.db.lookup(OPEN_INTO_WONDER_NAME)).faces[0].nodes
        self.assertEqual(oiw_nodes[0].template_id, OPEN_INTO_WONDER_TEMPLATE_ID)

    def test_registrations_p2_sb_145(self) -> None:
        registry = default_semantic_choice_registry()
        for op, handler_id in (
            (TROMOKRATIS_HEXPROOF_OP, TROMOKRATIS_HEXPROOF_HANDLER_ID),
            (TROMOKRATIS_ALL_BLOCK_OP, TROMOKRATIS_ALL_BLOCK_HANDLER_ID),
            (OPEN_INTO_WONDER_OP, OPEN_INTO_WONDER_HANDLER_ID),
        ):
            self.assertIn(op, P2_B4_25_OPS)
            h = registry.handler_for_operation(op)
            self.assertIsNotNone(h)
            self.assertEqual(h.handler_id, handler_id)

        for intent_cls in P2_B4_25_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_tromokratis_conditional_hexproof_p2_sb_145(self) -> None:
        engine = self._create_engine()
        trom = self._put_card_on_battlefield(
            engine,
            owner="p1",
            ref="trom-1",
            object_id="oid-trom-1",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name=TROMOKRATIS_NAME,
            type_line="Legendary Creature — Kraken",
        )

        # Idle on battlefield -> has hexproof.
        self.assertTrue(tromokratis_has_hexproof(engine, trom.ref))

        # Attacking -> loses hexproof.
        trom.annotations["attacking"] = True
        self.assertFalse(tromokratis_has_hexproof(engine, trom.ref))

        # Blocking -> loses hexproof.
        trom.annotations["attacking"] = False
        trom.annotations["blocking"] = True
        self.assertFalse(tromokratis_has_hexproof(engine, trom.ref))

        # Handler prepare + intent execution records snapshot & emits event.
        trom.annotations["blocking"] = False
        handler = TromokratisConditionalHexproofChoiceHandler()
        prep = handler.prepare(
            {
                "op": TROMOKRATIS_HEXPROOF_OP,
                "p2_b4_25_version": 1,
                "_actor": "p1",
                "_source_ref": trom.ref,
            },
            engine,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        intent = prep.auto_continue.intents[0]
        self.assertIsInstance(intent, TromokratisConditionalHexproofIntent)
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertTrue(details["has_hexproof"])
        self.assertFalse(details["is_attacking_or_blocking"])
        self.assertTrue(
            any(e.code == TROMOKRATIS_HEXPROOF_EVENT for e in engine.state.events)
        )
        stats_entries = engine.state.players["p1"].stats[TROMOKRATIS_STATE_STATS_KEY]
        self.assertEqual(len(stats_entries), 1)
        self.assertTrue(stats_entries[0]["has_hexproof"])

        # Off battlefield -> False.
        trom.zone = "graveyard"
        self.assertFalse(tromokratis_has_hexproof(engine, trom.ref))

    def test_tromokratis_all_block_restriction_p2_sb_145(self) -> None:
        engine = self._create_engine()
        trom = self._put_card_on_battlefield(
            engine,
            owner="p1",
            ref="trom-1",
            object_id="oid-trom-1",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name=TROMOKRATIS_NAME,
            type_line="Legendary Creature — Kraken",
        )
        b1 = self._put_card_on_battlefield(
            engine,
            owner="p2",
            ref="blocker-1",
            object_id="oid-b1",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name="Bear One",
            type_line="Creature — Bear",
        )
        b2 = self._put_card_on_battlefield(
            engine,
            owner="p2",
            ref="blocker-2",
            object_id="oid-b2",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name="Bear Two",
            type_line="Creature — Bear",
        )

        # Zero blockers is always legal.
        self.assertTrue(tromokratis_block_assignment_is_legal(engine, trom.ref, "p2", ()))
        # Partial block is illegal.
        self.assertFalse(
            tromokratis_block_assignment_is_legal(engine, trom.ref, "p2", (b1.ref,))
        )
        # Full block is legal.
        self.assertTrue(
            tromokratis_block_assignment_is_legal(
                engine, trom.ref, "p2", (b1.ref, b2.ref)
            )
        )

        handler = TromokratisAllBlockRestrictionChoiceHandler()
        prep = handler.prepare(
            {
                "op": TROMOKRATIS_ALL_BLOCK_OP,
                "p2_b4_25_version": 1,
                "_actor": "p1",
                "_source_ref": trom.ref,
                "defending_player": "p2",
                "assigned_blocker_refs": (b1.ref,),
            },
            engine,
        )
        intent = prep.auto_continue.intents[0]
        self.assertIsInstance(intent, TromokratisAllBlockRestrictionIntent)
        _actor, details = execute_p2_b4_25_intent(engine, intent)
        self.assertFalse(details["is_legal_block"])
        self.assertEqual(set(details["required_blocker_refs"]), {b1.ref, b2.ref})
        self.assertTrue(
            any(e.code == TROMOKRATIS_ALL_BLOCK_EVENT for e in engine.state.events)
        )

    def test_open_into_wonder_choice_resolution_and_draw_p2_sb_145(self) -> None:
        engine = self._create_engine()
        c1 = self._put_card_on_battlefield(
            engine,
            owner="p1",
            ref="att-1",
            object_id="oid-att-1",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name="Merfolk One",
            type_line="Creature — Merfolk",
        )
        c2 = self._put_card_on_battlefield(
            engine,
            owner="p1",
            ref="att-2",
            object_id="oid-att-2",
            oracle_id=TROMOKRATIS_ORACLE_ID,
            printed_name="Merfolk Two",
            type_line="Creature — Merfolk",
        )
        self._put_library_cards(engine, "p1", 3)

        handler = OpenIntoWonderChoiceHandler()

        # X = 0 auto-continues cleanly.
        prep_zero = handler.prepare(
            {
                "op": OPEN_INTO_WONDER_OP,
                "p2_b4_25_version": 1,
                "_actor": "p1",
                "_source_ref": "oiw-zero",
                "x_value": 0,
            },
            engine,
        )
        self.assertIsNone(prep_zero.request)
        self.assertIsNotNone(prep_zero.auto_continue)
        self.assertEqual(prep_zero.auto_continue.intents[0].target_refs, ())

        # X = 2 prompts ObjectChoice for 2 target creatures.
        prep = handler.prepare(
            {
                "op": OPEN_INTO_WONDER_OP,
                "p2_b4_25_version": 1,
                "_actor": "p1",
                "_source_ref": "oiw-1",
                "x_value": 2,
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(len(prep.request.choices), 1)
        choice = prep.request.choices[0]
        self.assertIsInstance(choice, ObjectChoice)
        self.assertEqual(choice.min_count, 2)
        self.assertEqual(choice.max_count, 2)

        completion = handler.complete(
            prep.continuation_effect,
            {"target_refs": [c1.ref, c2.ref]},
            engine,
        )
        intent = completion.intents[0]
        self.assertIsInstance(intent, OpenIntoWonderIntent)
        self.assertEqual(intent.target_refs, (c1.ref, c2.ref))

        _actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["affected_refs"], (c1.ref, c2.ref))
        self.assertTrue(card_cant_be_blocked_this_turn(engine, c1.ref))
        self.assertTrue(card_cant_be_blocked_this_turn(engine, c2.ref))
        self.assertTrue(
            any(e.code == OPEN_INTO_WONDER_EVENT for e in engine.state.events)
        )

        # Combat damage trigger draws 1 card.
        hand_before = len(engine.state.players["p1"].zones["hand"])
        triggers = plan_open_into_wonder_combat_damage_triggers(
            engine,
            source_ref=c1.ref,
            damaged_player="p2",
            combat_damage_amount=2,
        )
        self.assertEqual(len(triggers), 1)
        draw_details = resolve_open_into_wonder_combat_damage_draw(
            engine,
            source_ref=c1.ref,
            damaged_player="p2",
            combat_damage_amount=2,
        )
        self.assertEqual(len(draw_details["drawn_refs"]), 1)
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), hand_before + 1)
        self.assertTrue(
            any(e.code == OPEN_INTO_WONDER_DRAW_EVENT for e in engine.state.events)
        )

        # CR 400.7 isolation: changing object_id clears rider inheritance.
        old_oid = c2.object_id
        c2.object_id = "oid-att-2-blinked"
        self.assertFalse(card_cant_be_blocked_this_turn(engine, c2.ref))
        c2.object_id = old_oid
        self.assertTrue(card_cant_be_blocked_this_turn(engine, c2.ref))

        # Turn expiration removes prior-turn riders.
        removed = clear_expired_open_into_wonder_riders(
            engine.state,
            current_turn_sequence=intent.turn_sequence + 1,
        )
        self.assertEqual(removed, 2)
        self.assertFalse(card_cant_be_blocked_this_turn(engine, c1.ref))
        self.assertEqual(
            engine.state.players["p1"].stats[OPEN_INTO_WONDER_STATS_KEY],
            [],
        )

    def test_bind_p2_b4_25_effect_and_version_errors_p2_sb_145(self) -> None:
        item = SimpleNamespace(
            controller="p1",
            source_object_id="oiw-src",
            ref="stack-oiw-1",
            context={"x_value": 3, "target_refs": ["a", "b", "c"]},
        )
        bound = bind_p2_b4_25_effect(
            None,
            item,
            {"op": OPEN_INTO_WONDER_OP, "p2_b4_25_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "oiw-src")
        self.assertEqual(bound["x_value"], 3)
        self.assertEqual(bound["target_refs"], ("a", "b", "c"))

        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_25_effect(
                None,
                item,
                {"op": OPEN_INTO_WONDER_OP, "p2_b4_25_version": 99},
            )
        with self.assertRaises(SemanticChoiceError):
            OpenIntoWonderChoiceHandler().prepare(
                {"op": OPEN_INTO_WONDER_OP, "p2_b4_25_version": 99},
                None,
            )


if __name__ == "__main__":
    unittest.main()
