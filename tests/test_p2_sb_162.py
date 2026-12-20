"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-162`` (``p2-b4-42``).

Covers 2 cards:
1. Progenitor Mimic (``88929ea9-900f-4dbb-b16c-cf3bad4e410c``)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it has "At the beginning of your upkeep, if this
     creature isn't a token, create a token that's a copy of this creature."``
2. Read the Runes (``74316be1-041f-4a2e-a296-0b496f90ca25``)
   - ``Draw X cards. For each card drawn this way, discard a card unless you
     sacrifice a permanent.``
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
from quorune.semantic_choices.static_control_04_choices import (
    ProgenitorMimicCloneChoiceHandler,
    ProgenitorMimicUpkeepTokenChoiceHandler,
    ReadTheRunesChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_progenitor_read_runtime import (
    P2_B4_42_INTENT_TYPES,
    P2_B4_42_OPS,
    PROGENITOR_MIMIC_CAPABILITY,
    PROGENITOR_MIMIC_DECLINED_EVENT,
    PROGENITOR_MIMIC_EVENT,
    PROGENITOR_MIMIC_GRANTED_TEXT,
    PROGENITOR_MIMIC_HANDLER_ID,
    PROGENITOR_MIMIC_NAME,
    PROGENITOR_MIMIC_OP,
    PROGENITOR_MIMIC_ORACLE_ID,
    PROGENITOR_MIMIC_TEMPLATE_ID,
    PROGENITOR_MIMIC_UPKEEP_HANDLER_ID,
    PROGENITOR_MIMIC_UPKEEP_OP,
    PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT,
    PROGENITOR_MIMIC_UPKEEP_STATS_KEY,
    PROGENITOR_MIMIC_UPKEEP_TOKEN_EVENT,
    READ_THE_RUNES_CAPABILITY,
    READ_THE_RUNES_EVENT,
    READ_THE_RUNES_HANDLER_ID,
    READ_THE_RUNES_NAME,
    READ_THE_RUNES_OP,
    READ_THE_RUNES_ORACLE_ID,
    READ_THE_RUNES_STATS_KEY,
    READ_THE_RUNES_TEMPLATE_ID,
    ProgenitorMimicCloneIntent,
    ProgenitorMimicUpkeepTokenIntent,
    ReadTheRunesIntent,
    bind_p2_b4_42_effect,
    execute_p2_b4_42_intent,
    legal_copy_targets_for_mimic,
    progenitor_mimic_copied_profile,
    resolve_progenitor_mimic_upkeep_triggers,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)


def _make_deck(
    name: str,
    commander: str,
    fillers: list[tuple[str, int]],
) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(
        name=name,
        entries=tuple(entries),
        commanders=(commander,),
    )


class TestP2Sb162(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Talrand, Sky Summoner",
            [
                ("Island", 96),
                (PROGENITOR_MIMIC_NAME, 1),
                (READ_THE_RUNES_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Gyrus, Waker of Corpses",
            [
                ("Forest", 98),
                ("Llanowar Elves", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=162),
        )

    def _place_card(
        self,
        engine: CommanderEngine,
        *,
        name: str,
        object_id: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        is_token: bool = False,
        annotations: dict | None = None,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        assert rec is not None, f"Missing card in pinned DB: {name}"
        ctrl = controller or owner
        anns = dict(annotations or {})
        if is_token:
            anns["is_token"] = True
        card = CardInstance(
            object_id=object_id,
            ref=f"ref:{object_id}",
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations=anns,
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        card.is_token = is_token
        engine.state.cards[object_id] = card
        zone_list = engine.state.players[ctrl if zone == "battlefield" else owner].zones.get(zone)
        if isinstance(zone_list, list) and object_id not in zone_list:
            zone_list.append(object_id)
        return card

    def _context(self, engine: CommanderEngine, actor: str = "p1") -> SimpleNamespace:
        return SimpleNamespace(state=engine.state, card_db=self.db, actor=actor)

    def test_wire_spec_and_registration_p2_sb_162(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        handler_names = {
            name for h in handlers for name in getattr(h, "face_names", ())
        }
        self.assertIn(PROGENITOR_MIMIC_NAME, handler_names)
        self.assertIn(READ_THE_RUNES_NAME, handler_names)

        mimic_rec = self.db.lookup(PROGENITOR_MIMIC_NAME)
        runes_rec = self.db.lookup(READ_THE_RUNES_NAME)
        assert mimic_rec is not None and runes_rec is not None
        self.assertEqual(mimic_rec.oracle_id, PROGENITOR_MIMIC_ORACLE_ID)
        self.assertEqual(runes_rec.oracle_id, READ_THE_RUNES_ORACLE_ID)

        mimic_ir = compile_oracle_card(mimic_rec)
        runes_ir = compile_oracle_card(runes_rec)
        mimic_nodes = mimic_ir.faces[0].nodes
        runes_nodes = runes_ir.faces[0].nodes
        self.assertEqual(len(mimic_nodes), 1)
        self.assertTrue(mimic_nodes[0].lowerable)
        self.assertEqual(mimic_nodes[0].template_id, PROGENITOR_MIMIC_TEMPLATE_ID)
        self.assertIn(PROGENITOR_MIMIC_CAPABILITY, mimic_nodes[0].capability_dependencies)
        self.assertEqual(len(runes_nodes), 1)
        self.assertTrue(runes_nodes[0].lowerable)
        self.assertEqual(runes_nodes[0].template_id, READ_THE_RUNES_TEMPLATE_ID)
        self.assertIn(READ_THE_RUNES_CAPABILITY, runes_nodes[0].capability_dependencies)

        # Verify wire spec JSON has no oracle_id / oracle_text_hash in handler dicts
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_42.json"
        )
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        registry = default_semantic_choice_registry()
        for op in P2_B4_42_OPS:
            self.assertIsNotNone(registry.handler_for_operation(op))
        self.assertEqual(
            registry.handler_for_operation(PROGENITOR_MIMIC_OP).handler_id,
            PROGENITOR_MIMIC_HANDLER_ID,
        )
        self.assertEqual(
            registry.handler_for_operation(PROGENITOR_MIMIC_UPKEEP_OP).handler_id,
            PROGENITOR_MIMIC_UPKEEP_HANDLER_ID,
        )
        self.assertEqual(
            registry.handler_for_operation(READ_THE_RUNES_OP).handler_id,
            READ_THE_RUNES_HANDLER_ID,
        )

        for intent_cls in P2_B4_42_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_progenitor_mimic_clone_and_upkeep_token_p2_sb_162(self) -> None:
        engine = self._create_engine()
        mimic = self._place_card(
            engine,
            name=PROGENITOR_MIMIC_NAME,
            object_id="obj_mimic_1",
            zone="battlefield",
            owner="p1",
        )
        bears = self._place_card(
            engine,
            name="Grizzly Bears",
            object_id="obj_bears_1",
            zone="battlefield",
            owner="p1",
        )
        elves = self._place_card(
            engine,
            name="Llanowar Elves",
            object_id="obj_elves_1",
            zone="battlefield",
            owner="p2",
        )
        ctx = self._context(engine, "p1")

        # Both friendly and opponent creatures are legal (non-targeting).
        legal = legal_copy_targets_for_mimic(ctx, mimic.ref)
        self.assertIn(bears.ref, legal)
        self.assertIn(elves.ref, legal)
        self.assertNotIn(mimic.ref, legal)

        handler = ProgenitorMimicCloneChoiceHandler()
        effect = {
            "op": PROGENITOR_MIMIC_OP,
            "p2_b4_42_version": 1,
            "_actor": "p1",
            "_source_ref": mimic.ref,
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)

        # Reject illegal target.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"chosen_ref": "ref:bogus"}, ctx)

        # Choose Grizzly Bears.
        comp = handler.complete(prep.continuation_effect, {"chosen_ref": bears.ref}, ctx)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(actor, "p1")
        self.assertTrue(details["cloned"])
        self.assertEqual(details["copied_name"], "Grizzly Bears")
        self.assertTrue(details["granted_upkeep_trigger"])

        profile = progenitor_mimic_copied_profile(engine.state, mimic.ref)
        self.assertIsNotNone(profile)
        self.assertEqual(profile["name"], "Grizzly Bears")
        self.assertIn(PROGENITOR_MIMIC_GRANTED_TEXT, profile["oracle_text"])
        self.assertTrue(
            any(e.code == PROGENITOR_MIMIC_EVENT for e in engine.state.events)
        )

        # Resolve upkeep trigger on p2's turn -> should NOT fire for p1's Mimic.
        p2_results = resolve_progenitor_mimic_upkeep_triggers(
            engine, controller="p2", turn_sequence=2
        )
        self.assertEqual(p2_results, [])

        # Resolve upkeep trigger on p1's turn -> creates a token copy of Grizzly Bears.
        p1_results = resolve_progenitor_mimic_upkeep_triggers(
            engine, controller="p1", turn_sequence=3
        )
        self.assertEqual(len(p1_results), 1)
        self.assertTrue(p1_results[0]["created"])
        self.assertTrue(p1_results[0]["token_is_token"])
        self.assertEqual(p1_results[0]["token_name"], "Grizzly Bears")
        tok_oid = p1_results[0]["token_object_id"]
        tok_card = engine.state.cards[tok_oid]
        self.assertTrue(tok_card.is_token)
        self.assertEqual(tok_card.zone, "battlefield")
        self.assertEqual(tok_card.controller, "p1")
        self.assertTrue(
            any(e.code == PROGENITOR_MIMIC_UPKEEP_TOKEN_EVENT for e in engine.state.events)
        )

        # Intervening-if: invoking upkeep trigger on the TOKEN copy does NOT create another token.
        upkeep_handler = ProgenitorMimicUpkeepTokenChoiceHandler()
        tok_prep = upkeep_handler.prepare(
            {
                "op": PROGENITOR_MIMIC_UPKEEP_OP,
                "p2_b4_42_version": 1,
                "_actor": "p1",
                "_source_ref": tok_card.ref,
            },
            ctx,
        )
        self.assertIsNone(tok_prep.request)
        _, skip_details = execute_p2_b4_42_intent(
            engine, tok_prep.preparation_intents[0]
        )
        self.assertFalse(skip_details["created"])
        self.assertEqual(skip_details["reason"], "source_is_token")
        self.assertTrue(
            any(e.code == PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT for e in engine.state.events)
        )

        # CR 400.7: if original Mimic leaves battlefield, stale rider is pruned.
        mimic.zone = "graveyard"
        after_left = resolve_progenitor_mimic_upkeep_triggers(
            engine, controller="p1", turn_sequence=4
        )
        self.assertEqual(after_left, [])
        self.assertEqual(
            engine.state.players["p1"].stats.get(PROGENITOR_MIMIC_UPKEEP_STATS_KEY),
            [],
        )

    def test_progenitor_mimic_declined_p2_sb_162(self) -> None:
        engine = self._create_engine()
        mimic = self._place_card(
            engine,
            name=PROGENITOR_MIMIC_NAME,
            object_id="obj_mimic_decl",
            zone="battlefield",
            owner="p1",
        )
        handler = ProgenitorMimicCloneChoiceHandler()
        ctx = self._context(engine, "p1")
        prep = handler.prepare(
            {
                "op": PROGENITOR_MIMIC_OP,
                "p2_b4_42_version": 1,
                "_actor": "p1",
                "_source_ref": mimic.ref,
                "chosen_ref": None,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertFalse(details["cloned"])
        self.assertTrue(
            any(e.code == PROGENITOR_MIMIC_DECLINED_EVENT for e in engine.state.events)
        )

    def test_read_the_runes_draw_sacrifice_and_discard_p2_sb_162(self) -> None:
        engine = self._create_engine()
        runes = self._place_card(
            engine,
            name=READ_THE_RUNES_NAME,
            object_id="obj_runes_1",
            zone="stack",
            owner="p1",
        )
        perm1 = self._place_card(
            engine,
            name="Island",
            object_id="obj_island_sac_1",
            zone="battlefield",
            owner="p1",
        )
        hand1 = self._place_card(
            engine,
            name="Island",
            object_id="obj_island_hand_1",
            zone="hand",
            owner="p1",
        )
        lib1 = self._place_card(
            engine,
            name="Island",
            object_id="obj_island_lib_1",
            zone="library",
            owner="p1",
        )
        lib2 = self._place_card(
            engine,
            name="Island",
            object_id="obj_island_lib_2",
            zone="library",
            owner="p1",
        )
        # Ensure lib1 and lib2 are at the front of the library.
        p1_lib = engine.state.players["p1"].zones["library"]
        p1_lib[:] = [lib1.object_id, lib2.object_id] + [
            x for x in p1_lib if x not in (lib1.object_id, lib2.object_id)
        ]

        handler = ReadTheRunesChoiceHandler()
        ctx = self._context(engine, "p1")
        # Draw X=2, sacrifice 1 permanent (perm1), discard 1 card (hand1).
        prep = handler.prepare(
            {
                "op": READ_THE_RUNES_OP,
                "p2_b4_42_version": 1,
                "_actor": "p1",
                "_source_ref": runes.ref,
                "x_value": 2,
                "sacrifice_refs": (perm1.ref,),
                "discard_refs": (hand1.ref,),
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        actor, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["drawn_count"], 2)
        self.assertEqual(details["sacrificed_count"], 1)
        self.assertEqual(details["discarded_count"], 1)
        self.assertEqual(perm1.zone, "graveyard")
        self.assertEqual(hand1.zone, "graveyard")
        self.assertEqual(lib1.zone, "hand")
        self.assertEqual(lib2.zone, "hand")
        self.assertTrue(
            any(e.code == READ_THE_RUNES_EVENT for e in engine.state.events)
        )
        self.assertTrue(
            len(engine.state.players["p1"].stats.get(READ_THE_RUNES_STATS_KEY, [])) >= 1
        )

    def test_read_the_runes_x_zero_and_stack_binding_p2_sb_162(self) -> None:
        engine = self._create_engine()
        runes = self._place_card(
            engine,
            name=READ_THE_RUNES_NAME,
            object_id="obj_runes_zero",
            zone="stack",
            owner="p1",
        )
        item = SimpleNamespace(
            controller="p1",
            source_object_id=runes.object_id,
            card_object_id=runes.object_id,
            context={"x_value": 0},
        )
        bound = bind_p2_b4_42_effect(
            engine,
            item,
            {
                "op": READ_THE_RUNES_OP,
                "p2_b4_42_version": 1,
                "player": "$controller",
            },
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["x_value"], 0)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], runes.ref)

        handler = ReadTheRunesChoiceHandler()
        prep = handler.prepare(bound, self._context(engine, "p1"))
        self.assertIsNone(prep.request)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["drawn_count"], 0)
        self.assertEqual(details["sacrificed_count"], 0)
        self.assertEqual(details["discarded_count"], 0)


if __name__ == "__main__":
    unittest.main()
