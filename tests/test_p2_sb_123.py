"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-123`` (``p2-b4-03``).

Covers 2 cards:
1. Haunting Imitation (``c96ed5b2-6286-4f54-becb-c07f54335e63``)
   - ``Each player reveals the top card of their library. For each creature
     card revealed this way, create a token that's a copy of that card, except
     it's 1/1, it's a Spirit in addition to its other types, and it has flying.
     If no creature cards were revealed this way, return Haunting Imitation to
     its owner's hand.``
2. Imposing Grandeur (``c9ef02d6-717d-4f2a-aa10-0af717d6360f``)
   - ``Each player may discard their hand and draw cards equal to the greatest
     mana value of a commander they own on the battlefield or in the command
     zone.``
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.draw_library_03_runtime import (
    HAUNTING_IMITATION_CAPABILITY,
    HAUNTING_IMITATION_EVENT,
    HAUNTING_IMITATION_NAME,
    HAUNTING_IMITATION_OP,
    HAUNTING_IMITATION_ORACLE_ID,
    HAUNTING_IMITATION_REVEAL_EVENT,
    IMPOSING_GRANDEUR_CAPABILITY,
    IMPOSING_GRANDEUR_EVENT,
    IMPOSING_GRANDEUR_NAME,
    IMPOSING_GRANDEUR_OP,
    IMPOSING_GRANDEUR_ORACLE_ID,
    HauntingImitationIntent,
    ImposingGrandeurIntent,
    bind_p2_b4_03_effect,
    greatest_owned_commander_mv,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(commander, 1, "commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(card_name, qty, "mainboard"))
    return DeckDefinition(name, tuple(entries), (commander,))


def _make_engine(
    db: CardDatabase,
    *,
    p1_cmd: str = "Talrand, Sky Summoner",
    p2_cmd: str = "Grizzly Bears",
    p3_cmd: str = "Hill Giant",
    seed: int = 123,
) -> CommanderEngine:
    # Use legendary creatures from the pinned DB when available.
    decks = {
        "p1": _make_deck(
            "d1",
            p1_cmd,
            [
                ("Island", 40),
                ("Mountain", 30),
                ("Haunting Imitation", 1),
                ("Imposing Grandeur", 1),
                ("Grizzly Bears", 27),
            ],
        ),
        "p2": _make_deck(
            "d2",
            p2_cmd,
            [("Forest", 50), ("Grizzly Bears", 49)],
        ),
        "p3": _make_deck(
            "d3",
            p3_cmd,
            [("Mountain", 50), ("Hill Giant", 49)],
        ),
    }
    return CommanderEngine.create(db, decks, first_player="p1", config=GameConfig(seed=seed))


def _place_on_top_of_library(engine: CommanderEngine, seat: str, card_name: str, db: CardDatabase) -> CardInstance:
    rec = db.lookup(card_name)
    oid = f"test-lib-{seat}-{len(engine.state.cards) + 1}"
    ref = f"card-{oid}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="library",
    )
    engine.state.cards[oid] = card
    engine.state.players[seat].zones["library"].append(oid)
    return card


def _push_resolving_spell(engine: CommanderEngine, seat: str, card_name: str, db: CardDatabase) -> tuple[CardInstance, StackItem]:
    rec = db.lookup(card_name)
    oid = f"test-spell-{seat}-{len(engine.state.cards) + 1}"
    ref = f"card-{oid}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=seat,
        controller=seat,
        zone="stack",
    )
    engine.state.cards[oid] = card
    item = StackItem(
        ref=f"stack-{oid}",
        stack_id=len(engine.state.stack) + 1,
        label=rec.name,
        kind="spell",
        controller=seat,
        card_object_id=oid,
        context={"currently_resolving": True},
    )
    engine.state.stack.append(item)
    return card, item


class TestP2Sb123(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_p2_sb_123(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        all_faces = set()
        for h in handlers:
            all_faces.update(h.face_names)
        self.assertIn(HAUNTING_IMITATION_NAME, all_faces)
        self.assertIn(IMPOSING_GRANDEUR_NAME, all_faces)

        hi_rec = self.db.lookup(HAUNTING_IMITATION_NAME)
        ig_rec = self.db.lookup(IMPOSING_GRANDEUR_NAME)
        self.assertEqual(hi_rec.oracle_id, HAUNTING_IMITATION_ORACLE_ID)
        self.assertEqual(ig_rec.oracle_id, IMPOSING_GRANDEUR_ORACLE_ID)

        hi_spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_03.json")
        raw_spec = json.loads(hi_spec_path.read_text(encoding="utf-8"))
        for handler_dict in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler_dict)
            self.assertNotIn("oracle_text_hash", handler_dict)

        hi_node = raw_spec["handlers"][0]["nodes"][0]
        ig_node = raw_spec["handlers"][1]["nodes"][0]
        self.assertEqual(hi_node["match"]["exact_material"], hi_rec.oracle_text.strip())
        self.assertEqual(ig_node["match"]["exact_material"], ig_rec.oracle_text.strip())

        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry.handler_for_operation(HAUNTING_IMITATION_OP))
        self.assertIsNotNone(registry.handler_for_operation(IMPOSING_GRANDEUR_OP))

        self.assertIn(HauntingImitationIntent, CREATION_INTENT_TYPES)
        self.assertIn(ImposingGrandeurIntent, CREATION_INTENT_TYPES)

        frag_path = Path("tests/fixtures/cap-fragments/p2_sb_123.json")
        self.assertTrue(frag_path.exists())
        frag = json.loads(frag_path.read_text(encoding="utf-8"))
        self.assertNotIn("test_modules", frag)
        caps = frag["capabilities"]
        self.assertIn(HAUNTING_IMITATION_CAPABILITY, caps)
        self.assertIn(IMPOSING_GRANDEUR_CAPABILITY, caps)

    def test_haunting_imitation_creates_spirit_copies_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Talrand, Sky Summoner", p2_cmd="Krenko, Mob Boss", p3_cmd="Azami, Lady of Scrolls")
        p1_top = _place_on_top_of_library(engine, "p1", "Grizzly Bears", self.db)
        p2_top = _place_on_top_of_library(engine, "p2", "Hill Giant", self.db)
        p3_top = _place_on_top_of_library(engine, "p3", "Island", self.db)

        spell_card, stack_item = _push_resolving_spell(engine, "p1", HAUNTING_IMITATION_NAME, self.db)
        bound = bind_p2_b4_03_effect(
            engine,
            stack_item,
            {"op": HAUNTING_IMITATION_OP, "p2_b4_03_version": 1, "player": "$controller"},
        )
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(HAUNTING_IMITATION_OP)
        prep = handler.prepare(bound, engine)
        self.assertIsInstance(prep, AutoContinue)
        payload = prep.prepend_effects[0]
        intent = HauntingImitationIntent(
            actor=payload["_actor"],
            stack_ref=payload["_stack_ref"],
            reason=f"{HAUNTING_IMITATION_NAME} resolved",
        )
        created_refs = execute_creation_intent(engine, intent)

        self.assertEqual(len(created_refs), 2)
        for ref in created_refs:
            tok = next(c for c in engine.state.cards.values() if c.ref == ref)
            self.assertTrue(tok.is_token)
            self.assertEqual(tok.controller, "p1")
            self.assertEqual(tok.zone, "battlefield")
            eff_data = engine._effective_card_data(tok)
            self.assertEqual(int(eff_data["power"]), 1)
            self.assertEqual(int(eff_data["toughness"]), 1)
            types, subtypes, _ = type_parts(eff_data.get("type_line", ""))
            self.assertIn("creature", types)
            self.assertIn("spirit", subtypes)
            kws = {k.lower() for k in (eff_data.get("keywords") or ())}
            self.assertIn("flying", kws)

        # Revealed cards remain on top of libraries.
        self.assertEqual(engine.state.players["p1"].zones["library"][-1], p1_top.object_id)
        self.assertEqual(engine.state.players["p2"].zones["library"][-1], p2_top.object_id)
        self.assertEqual(engine.state.players["p3"].zones["library"][-1], p3_top.object_id)

        # Haunting Imitation was NOT returned to hand.
        self.assertEqual(spell_card.zone, "stack")

        reveal_events = [e for e in engine.state.events if e.code == HAUNTING_IMITATION_REVEAL_EVENT]
        self.assertEqual(len(reveal_events), 3)
        res_events = [e for e in engine.state.events if e.code == HAUNTING_IMITATION_EVENT]
        self.assertEqual(len(res_events), 1)
        self.assertFalse(res_events[0].details["returned_to_hand"])

    def test_haunting_imitation_no_creatures_returns_to_hand_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Talrand, Sky Summoner", p2_cmd="Krenko, Mob Boss", p3_cmd="Azami, Lady of Scrolls")
        _place_on_top_of_library(engine, "p1", "Island", self.db)
        _place_on_top_of_library(engine, "p2", "Forest", self.db)
        _place_on_top_of_library(engine, "p3", "Mountain", self.db)

        spell_card, stack_item = _push_resolving_spell(engine, "p1", HAUNTING_IMITATION_NAME, self.db)
        intent = HauntingImitationIntent(
            actor="p1",
            stack_ref=stack_item.ref,
            reason="Haunting Imitation resolved",
        )
        created_refs = execute_creation_intent(engine, intent)
        self.assertEqual(created_refs, ())
        self.assertEqual(spell_card.zone, "hand")
        self.assertIn(spell_card.object_id, engine.state.players["p1"].zones["hand"])

        res_events = [e for e in engine.state.events if e.code == HAUNTING_IMITATION_EVENT]
        self.assertEqual(len(res_events), 1)
        self.assertTrue(res_events[0].details["returned_to_hand"])

    def test_haunting_imitation_empty_libraries_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Talrand, Sky Summoner", p2_cmd="Krenko, Mob Boss", p3_cmd="Azami, Lady of Scrolls")
        for seat in ("p1", "p2", "p3"):
            engine.state.players[seat].zones["library"].clear()

        spell_card, stack_item = _push_resolving_spell(engine, "p1", HAUNTING_IMITATION_NAME, self.db)
        intent = HauntingImitationIntent(
            actor="p1",
            stack_ref=stack_item.ref,
            reason="Haunting Imitation resolved",
        )
        created_refs = execute_creation_intent(engine, intent)
        self.assertEqual(created_refs, ())
        self.assertEqual(spell_card.zone, "hand")

    def test_imposing_grandeur_choices_and_execution_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Talrand, Sky Summoner", p2_cmd="Krenko, Mob Boss", p3_cmd="Azami, Lady of Scrolls")
        # Ensure each player has a known non-empty hand.
        p1_initial_hand = set(engine.state.players["p1"].zones["hand"])
        p2_initial_hand = set(engine.state.players["p2"].zones["hand"])
        p3_initial_hand = set(engine.state.players["p3"].zones["hand"])

        p1_mv = greatest_owned_commander_mv(engine, "p1")
        p2_mv = greatest_owned_commander_mv(engine, "p2")
        p3_mv = greatest_owned_commander_mv(engine, "p3")
        self.assertEqual(p1_mv, 4)  # Talrand {2}{U}{U}
        self.assertEqual(p2_mv, 4)  # Krenko {2}{R}{R}
        self.assertEqual(p3_mv, 5)  # Azami {2}{U}{U}{U}

        _, stack_item = _push_resolving_spell(engine, "p1", IMPOSING_GRANDEUR_NAME, self.db)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(IMPOSING_GRANDEUR_OP)
        effect = bind_p2_b4_03_effect(
            engine,
            stack_item,
            {"op": IMPOSING_GRANDEUR_OP, "p2_b4_03_version": 1, "player": "$controller"},
        )

        # p1 chooses yes
        prep1 = handler.prepare(effect, engine)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertEqual(prep1.request.public_context["player"], "p1")
        self.assertEqual(prep1.request.public_context["commander_mv"], 4)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep1.continuation_effect, {"discard_and_draw": "maybe"}, engine)
        comp1 = handler.complete(prep1.continuation_effect, {"discard_and_draw": "yes"}, engine)

        # p2 chooses no
        prep2 = handler.prepare(comp1.prepend_effects[0], engine)
        self.assertEqual(prep2.request.public_context["player"], "p2")
        comp2 = handler.complete(prep2.continuation_effect, {"discard_and_draw": "no"}, engine)

        # p3 chooses yes
        prep3 = handler.prepare(comp2.prepend_effects[0], engine)
        self.assertEqual(prep3.request.public_context["player"], "p3")
        self.assertEqual(prep3.request.public_context["commander_mv"], 5)
        comp3 = handler.complete(prep3.continuation_effect, {"discard_and_draw": "yes"}, engine)

        intent = comp3.intents[0]
        self.assertIsInstance(intent, ImposingGrandeurIntent)
        self.assertEqual(intent.choosing_players, ("p1", "p3"))

        execute_creation_intent(engine, intent)

        # p1 discarded old hand and drew 4.
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), 4)
        self.assertFalse(p1_initial_hand & set(engine.state.players["p1"].zones["hand"]))
        # p2 did NOT discard or draw.
        self.assertEqual(set(engine.state.players["p2"].zones["hand"]), p2_initial_hand)
        # p3 discarded old hand and drew 5.
        self.assertEqual(len(engine.state.players["p3"].zones["hand"]), 5)
        self.assertFalse(p3_initial_hand & set(engine.state.players["p3"].zones["hand"]))

        res_events = [e for e in engine.state.events if e.code == IMPOSING_GRANDEUR_EVENT]
        self.assertEqual(len(res_events), 1)
        self.assertEqual(res_events[0].details["choosing_players"], ["p1", "p3"])
        self.assertEqual(res_events[0].details["drawn_counts"], {"p1": 4, "p3": 5})

    def test_imposing_grandeur_stolen_commander_uses_owner_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Azami, Lady of Scrolls", p2_cmd="Isamaru, Hound of Konda", p3_cmd="Talrand, Sky Summoner")
        p1_cmd_id = engine.state.players["p1"].zones["command"][0]
        # Move p1's commander onto the battlefield under p2's control.
        engine.move_card(p1_cmd_id, "battlefield", controller="p2", reason="test control exchange")
        self.assertEqual(greatest_owned_commander_mv(engine, "p1"), 5)  # Azami owned by p1
        self.assertEqual(greatest_owned_commander_mv(engine, "p2"), 1)  # Isamaru owned by p2

    def test_imposing_grandeur_empty_hand_and_no_commander_p2_sb_123(self) -> None:
        engine = _make_engine(self.db, p1_cmd="Talrand, Sky Summoner", p2_cmd="Krenko, Mob Boss", p3_cmd="Azami, Lady of Scrolls")
        # Empty p1's hand; exile p2's commander so p2 owns none on battlefield/command.
        for oid in list(engine.state.players["p1"].zones["hand"]):
            engine.move_card(oid, "graveyard", controller="p1", reason="test empty hand")
        p2_cmd_id = engine.state.players["p2"].zones["command"][0]
        engine.move_card(p2_cmd_id, "exile", controller="p2", reason="test no commander")

        _, stack_item = _push_resolving_spell(engine, "p1", IMPOSING_GRANDEUR_NAME, self.db)
        intent = ImposingGrandeurIntent(
            actor="p1",
            stack_ref=stack_item.ref,
            choosing_players=("p1", "p2"),
            reason="Imposing Grandeur resolved",
        )
        execute_creation_intent(engine, intent)
        self.assertEqual(len(engine.state.players["p1"].zones["hand"]), 4)
        self.assertEqual(len(engine.state.players["p2"].zones["hand"]), 0)


if __name__ == "__main__":
    unittest.main()
