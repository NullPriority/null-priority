"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-108`` (``p2-b3-48``).

Covers 2 cards:
1. Make an Example (``591edddc-3736-44cf-9719-117c24ff3980``, NCC)
   - ``Each opponent separates the creatures they control into two piles. For
     each opponent, you choose one of their piles. Each opponent sacrifices the
     creatures in their chosen pile. (Piles can be empty.)``
2. Master of Ceremonies (``18ed0c8a-db8f-4247-87c4-544b833f01bd``, NCC)
   - ``At the beginning of your upkeep, each opponent chooses money, friends, or
     secrets. For each player who chose money, you and that player each create
     a Treasure token. For each player who chose friends, you and that player
     each create a 1/1 green and white Citizen creature token. For each player
     who chose secrets, you and that player each draw a card.``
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
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_make_master_runtime import (
    MAKE_AN_EXAMPLE_CAPABILITY,
    MAKE_AN_EXAMPLE_EVENT,
    MAKE_AN_EXAMPLE_NAME,
    MAKE_AN_EXAMPLE_OP,
    MAKE_AN_EXAMPLE_ORACLE_ID,
    MASTER_OF_CEREMONIES_CAPABILITY,
    MASTER_OF_CEREMONIES_CHOICES,
    MASTER_OF_CEREMONIES_EVENT,
    MASTER_OF_CEREMONIES_NAME,
    MASTER_OF_CEREMONIES_OP,
    MASTER_OF_CEREMONIES_ORACLE_ID,
    MakeAnExampleIntent,
    MasterOfCeremoniesIntent,
    bind_p2_b3_48_effect,
)


def _make_decks() -> dict[str, DeckDefinition]:
    return {
        "P1": DeckDefinition(
            name="P1",
            commanders=("Kenrith, the Returned King",),
            entries=(
                DeckEntry("Kenrith, the Returned King", 1, "commander"),
                DeckEntry("Make an Example", 1, "mainboard"),
                DeckEntry("Master of Ceremonies", 1, "mainboard"),
                DeckEntry("Plains", 48, "mainboard"),
                DeckEntry("Swamp", 49, "mainboard"),
            ),
        ),
        "P2": DeckDefinition(
            name="P2",
            commanders=("Kenrith, the Returned King",),
            entries=(
                DeckEntry("Kenrith, the Returned King", 1, "commander"),
                DeckEntry("Grizzly Bears", 1, "mainboard"),
                DeckEntry("Llanowar Elves", 1, "mainboard"),
                DeckEntry("Plains", 97, "mainboard"),
            ),
        ),
        "P3": DeckDefinition(
            name="P3",
            commanders=("Kenrith, the Returned King",),
            entries=(
                DeckEntry("Kenrith, the Returned King", 1, "commander"),
                DeckEntry("Hill Giant", 1, "mainboard"),
                DeckEntry("Plains", 98, "mainboard"),
            ),
        ),
    }


def _place_battlefield_card(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
    *,
    object_id: str,
    ref: str,
) -> CardInstance:
    rec = db.lookup(card_name)
    inst = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        annotations={
            "type_line": rec.type_line,
            "oracle_text": rec.oracle_text,
        },
    )
    engine.state.cards[object_id] = inst
    engine.state.players[seat].zones["battlefield"].append(object_id)
    return inst


class TestP2Sb108(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self, seed: int = 108) -> CommanderEngine:
        return CommanderEngine.create(
            self.db,
            _make_decks(),
            first_player="P1",
            config=GameConfig(seed=seed),
        )

    def test_wire_spec_and_registry_registration(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        covered_faces = {
            name for h in handlers for name in h.face_names
        }
        self.assertIn(MAKE_AN_EXAMPLE_NAME, covered_faces)
        self.assertIn(MASTER_OF_CEREMONIES_NAME, covered_faces)

        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b3_48.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for h in raw["handlers"]:
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)

        registry = default_semantic_choice_registry()
        make_h = registry.handler_for_operation(MAKE_AN_EXAMPLE_OP)
        moc_h = registry.handler_for_operation(MASTER_OF_CEREMONIES_OP)
        self.assertIn(MAKE_AN_EXAMPLE_CAPABILITY, make_h.capability_dependencies)
        self.assertIn(MASTER_OF_CEREMONIES_CAPABILITY, moc_h.capability_dependencies)
        self.assertIn(MakeAnExampleIntent, CREATION_INTENT_TYPES)
        self.assertIn(MasterOfCeremoniesIntent, CREATION_INTENT_TYPES)

    def test_oracle_ids_match_database(self) -> None:
        self.assertEqual(self.db.lookup(MAKE_AN_EXAMPLE_NAME).oracle_id, MAKE_AN_EXAMPLE_ORACLE_ID)
        self.assertEqual(
            self.db.lookup(MASTER_OF_CEREMONIES_NAME).oracle_id, MASTER_OF_CEREMONIES_ORACLE_ID
        )

    def test_bind_p2_b3_48_effect(self) -> None:
        item = SimpleNamespace(controller="P1", source_ref="obj-1", ref="stack-1")
        bound = bind_p2_b3_48_effect(
            None,
            item,
            {"op": MAKE_AN_EXAMPLE_OP, "p2_b3_48_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], "obj-1")

        self.assertIsNone(bind_p2_b3_48_effect(None, item, {"op": "other_op"}))
        with self.assertRaises(Exception):
            bind_p2_b3_48_effect(None, item, {"op": MAKE_AN_EXAMPLE_OP, "p2_b3_48_version": 99})

    def test_make_an_example_full_multiplayer_flow(self) -> None:
        engine = self._create_engine()
        c_bears = _place_battlefield_card(
            engine, self.db, "P2", "Grizzly Bears", object_id="b-p2-1", ref="ref-p2-bears"
        )
        c_elves = _place_battlefield_card(
            engine, self.db, "P2", "Llanowar Elves", object_id="b-p2-2", ref="ref-p2-elves"
        )
        c_giant = _place_battlefield_card(
            engine, self.db, "P3", "Hill Giant", object_id="b-p3-1", ref="ref-p3-giant"
        )

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MAKE_AN_EXAMPLE_OP)

        class _Query:
            active_seats = ("P1", "P2", "P3")

            def objects(self, zones=("battlefield",), controller=None):
                rows = []
                for card in engine.state.cards.values():
                    if card.zone in zones and (controller is None or card.controller == controller):
                        rows.append(card)
                return rows

        ctx = SimpleNamespace(actor="P1", query=_Query())

        # Init -> AutoContinue into separate for P2
        prep0 = handler.prepare({"op": MAKE_AN_EXAMPLE_OP, "p2_b3_48_version": 1}, ctx)
        self.assertIsNone(prep0.request)
        self.assertIsInstance(prep0.auto_continue, AutoContinue)
        eff1 = prep0.auto_continue.prepend_effects[0]
        self.assertEqual(eff1["_phase"], "separate")
        self.assertEqual(eff1["player"], "P2")

        # P2 separates into pile_1=[bears], pile_2=[elves]
        prep_p2 = handler.prepare(eff1, ctx)
        self.assertIsInstance(prep_p2.request.choice, ObjectChoice)
        self.assertEqual(prep_p2.request.choice.minimum, 0)
        self.assertEqual(prep_p2.request.choice.maximum, 2)
        comp_p2 = handler.complete(
            SimpleNamespace(effect=prep_p2.continuation_effect),
            {"pile_1": [c_bears.ref]},
            ctx.query,
        )
        eff2 = comp_p2.prepend_effects[0]
        self.assertEqual(eff2["_phase"], "separate")
        self.assertEqual(eff2["player"], "P3")

        # P3 separates into empty pile_1=[], pile_2=[giant]
        prep_p3 = handler.prepare(eff2, ctx)
        comp_p3 = handler.complete(
            SimpleNamespace(effect=prep_p3.continuation_effect),
            {"pile_1": []},
            ctx.query,
        )
        eff_choose_1 = comp_p3.prepend_effects[0]
        self.assertEqual(eff_choose_1["_phase"], "choose")
        self.assertEqual(eff_choose_1["player"], "P1")

        # P1 chooses pile_2 (elves) for P2
        prep_c1 = handler.prepare(eff_choose_1, ctx)
        self.assertIsInstance(prep_c1.request.choice, ScalarChoice)
        comp_c1 = handler.complete(
            SimpleNamespace(effect=prep_c1.continuation_effect),
            {"chosen_pile": "pile_2"},
            ctx.query,
        )
        eff_choose_2 = comp_c1.prepend_effects[0]

        # P1 chooses pile_1 (empty) for P3
        prep_c2 = handler.prepare(eff_choose_2, ctx)
        comp_c2 = handler.complete(
            SimpleNamespace(effect=prep_c2.continuation_effect),
            {"chosen_pile": "pile_1"},
            ctx.query,
        )
        self.assertEqual(len(comp_c2.intents), 1)
        intent = comp_c2.intents[0]
        self.assertIsInstance(intent, MakeAnExampleIntent)

        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(result["total_sacrificed"], 1)
        # Elves sacrificed, Bears and Giant survive
        self.assertEqual(engine.state.cards[c_elves.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[c_bears.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[c_giant.object_id].zone, "battlefield")
        self.assertTrue(
            any(a.get("code") == MAKE_AN_EXAMPLE_EVENT for a in engine.state.annotations)
        )

    def test_make_an_example_no_opponent_creatures(self) -> None:
        engine = self._create_engine()
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MAKE_AN_EXAMPLE_OP)

        class _Query:
            active_seats = ("P1", "P2", "P3")

            def objects(self, zones=("battlefield",), controller=None):
                return []

        ctx = SimpleNamespace(actor="P1", query=_Query())
        prep = handler.prepare({"op": MAKE_AN_EXAMPLE_OP, "p2_b3_48_version": 1}, ctx)
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        comp = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect), {}, ctx.query
        )
        self.assertEqual(len(comp.intents), 1)
        _, result = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(result["total_sacrificed"], 0)

    def test_master_of_ceremonies_all_three_choices(self) -> None:
        engine = self._create_engine()
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(MASTER_OF_CEREMONIES_OP)

        class _Query:
            active_seats = ("P1", "P2", "P3")

        ctx = SimpleNamespace(actor="P1", query=_Query())
        prep0 = handler.prepare({"op": MASTER_OF_CEREMONIES_OP, "p2_b3_48_version": 1}, ctx)
        self.assertIsNone(prep0.request)
        self.assertIsInstance(prep0.auto_continue, AutoContinue)
        eff_p2 = prep0.auto_continue.prepend_effects[0]

        prep_p2 = handler.prepare(eff_p2, ctx)
        self.assertEqual(prep_p2.request.choice.legal_values, MASTER_OF_CEREMONIES_CHOICES)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                SimpleNamespace(effect=prep_p2.continuation_effect),
                {"choice": "invalid"},
                ctx.query,
            )

        comp_p2 = handler.complete(
            SimpleNamespace(effect=prep_p2.continuation_effect),
            {"choice": "money"},
            ctx.query,
        )
        eff_p3 = comp_p2.prepend_effects[0]
        prep_p3 = handler.prepare(eff_p3, ctx)
        comp_p3 = handler.complete(
            SimpleNamespace(effect=prep_p3.continuation_effect),
            {"choice": "friends"},
            ctx.query,
        )
        self.assertEqual(len(comp_p3.intents), 1)
        intent = comp_p3.intents[0]
        self.assertIsInstance(intent, MasterOfCeremoniesIntent)

        p1_hand_before = len(engine.state.players["P1"].zones["hand"])
        _, result = execute_creation_intent(engine, intent)
        self.assertEqual(len(result["treasures_created"]["P1"]), 1)
        self.assertEqual(len(result["treasures_created"]["P2"]), 1)
        self.assertEqual(len(result["citizens_created"]["P1"]), 1)
        self.assertEqual(len(result["citizens_created"]["P3"]), 1)
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), p1_hand_before)
        self.assertTrue(
            any(a.get("code") == MASTER_OF_CEREMONIES_EVENT for a in engine.state.annotations)
        )

    def test_master_of_ceremonies_both_secrets_draws_two_for_controller(self) -> None:
        engine = self._create_engine()
        p1_hand_before = len(engine.state.players["P1"].zones["hand"])
        p2_hand_before = len(engine.state.players["P2"].zones["hand"])
        p3_hand_before = len(engine.state.players["P3"].zones["hand"])

        intent = MasterOfCeremoniesIntent(
            actor="P1",
            choices=(("P2", "secrets"), ("P3", "secrets")),
        )
        _, result = execute_creation_intent(engine, intent)
        self.assertEqual(result["cards_drawn"], {"P1": 2, "P2": 1, "P3": 1})
        self.assertEqual(len(engine.state.players["P1"].zones["hand"]), p1_hand_before + 2)
        self.assertEqual(len(engine.state.players["P2"].zones["hand"]), p2_hand_before + 1)
        self.assertEqual(len(engine.state.players["P3"].zones["hand"]), p3_hand_before + 1)


if __name__ == "__main__":
    unittest.main()
