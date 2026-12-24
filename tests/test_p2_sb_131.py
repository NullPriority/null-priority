"""Unit tests for P2 Stage B batch ``p2-sb-131`` (``p2-b4-11``).

Covers:
- Wire spec registration and handler lookup via ``load_p2_wire_spec_handlers()``
- Real DB ``oracle_id`` verification for Arcane Endeavor and Bag of Tricks
- Arcane Endeavor two-d8 roll, choose index 0 vs 1, draw, and prepend cast step
- Arcane Endeavor free cast from hand filtering (instant/sorcery & MV <= other)
- Arcane Endeavor decline and no-legal-spell auto-continue
- Bag of Tricks d8 roll, reveal from top (``library[-1]``), matching creature
  to battlefield, rest to bottom in deterministic random order
- Bag of Tricks no-match fallback and empty library handling
- ``bind_p2_b4_11_effect`` and ``execute_creation_intent`` dispatch
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.random_selection import roll_fixed_die
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.draw_library_arcane_bag_runtime import (
    ARCANE_ENDEAVOR_CAST_OP,
    ARCANE_ENDEAVOR_NAME,
    ARCANE_ENDEAVOR_OP,
    ARCANE_ENDEAVOR_ORACLE_ID,
    BAG_OF_TRICKS_NAME,
    BAG_OF_TRICKS_OP,
    BAG_OF_TRICKS_ORACLE_ID,
    ArcaneEndeavorCastIntent,
    ArcaneEndeavorDrawIntent,
    BagOfTricksIntent,
    bind_p2_b4_11_effect,
)
from tests.common import resolve_pinned_card_db


def _find_seed_for_bag_of_tricks(
    *,
    want_roll: int,
    source_ref: str,
    turn_sequence: int,
    actor: str,
) -> int:
    key = f"p2-b4-11:bag-of-tricks:{source_ref}:{turn_sequence}:{actor}"
    for seed in range(1, 500):
        val = roll_fixed_die(8, seed=seed, instruction_key=key, seat=actor)
        if val == want_roll:
            return seed
    raise AssertionError(f"Could not find seed for d8={want_roll}")


def _make_card(
    object_id: str,
    name: str,
    type_line: str,
    mana_value: int,
    *,
    owner: str = "Alice",
    zone: str = "library",
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=f"card:{object_id}",
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone=zone,
        annotations={"type_line": type_line, "mana_value": mana_value},
    )


class _FakeSink:
    def __init__(
        self,
        *,
        seed: int = 42,
        turn_sequence: int = 3,
        actor: str = "Alice",
        cards: list[CardInstance] | None = None,
        zones: dict[str, list[str]] | None = None,
    ) -> None:
        self.config = GameConfig(seed=seed)
        self.actor = actor
        self.drawn: list[tuple[str, int]] = []
        self.events: list[dict] = []
        self.moves: list[tuple[str, str, str | None, str]] = []
        cards_map = {c.object_id: c for c in (cards or [])}
        player_zones: dict[str, list[str]] = {
            "library": [],
            "hand": [],
            "battlefield": [],
            "graveyard": [],
            "exile": [],
            "stack": [],
        }
        if zones:
            for k, v in zones.items():
                player_zones[k] = list(v)
        self.state = SimpleNamespace(
            turn_sequence=turn_sequence,
            annotations=[],
            cards=cards_map,
            stack=[],
            next_stack_id=10,
            players={
                actor: SimpleNamespace(zones=player_zones),
                "Bob": SimpleNamespace(
                    zones={
                        "library": [],
                        "hand": [],
                        "battlefield": [],
                        "graveyard": [],
                        "exile": [],
                        "stack": [],
                    }
                ),
            },
        )

    def _log(self, actor: str, code: str, summary: str, details: dict, **kwargs) -> None:
        self.events.append(
            {"actor": actor, "code": code, "summary": summary, "details": dict(details)}
        )

    def draw(self, player: str, count: int) -> None:
        self.drawn.append((player, count))

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        position: str | int = "top",
    ) -> None:
        self.moves.append((object_id, destination, controller, str(position)))
        card = self.state.cards[object_id]
        for pstate in self.state.players.values():
            for zlist in pstate.zones.values():
                if object_id in zlist:
                    zlist.remove(object_id)
        target_player = self.state.players[controller or card.owner]
        zlist = target_player.zones.setdefault(destination, [])
        if position == "bottom":
            zlist.insert(0, object_id)
        else:
            zlist.append(object_id)
        card.zone = destination
        if controller is not None:
            card.controller = controller


class TestP2Sb131(unittest.TestCase):
    def test_wire_spec_and_oracle_ids_p2_sb_131(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_name = {
            name: h
            for h in handlers
            for name in h.face_names
            if name in (ARCANE_ENDEAVOR_NAME, BAG_OF_TRICKS_NAME)
        }
        self.assertIn(ARCANE_ENDEAVOR_NAME, by_name)
        self.assertIn(BAG_OF_TRICKS_NAME, by_name)

        db = CardDatabase(resolve_pinned_card_db())
        ae_rec = db.lookup(ARCANE_ENDEAVOR_NAME)
        bt_rec = db.lookup(BAG_OF_TRICKS_NAME)
        self.assertEqual(ae_rec.oracle_id, ARCANE_ENDEAVOR_ORACLE_ID)
        self.assertEqual(bt_rec.oracle_id, BAG_OF_TRICKS_ORACLE_ID)

    def test_cap_fragment_no_test_modules_p2_sb_131(self) -> None:
        frag_path = Path(__file__).resolve().parents[1] / "local" / "cap-fragments" / "p2_sb_131.json"
        if not frag_path.exists():
            self.skipTest("gitignored local cap fragment not present")
        data = json.loads(frag_path.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertNotIn("test_modules", data)
        for cap in data["capabilities"]:
            self.assertNotIn("test_modules", cap)
            self.assertEqual(cap["status"], "trusted")

    def test_bind_p2_b4_11_effect_p2_sb_131(self) -> None:
        item = StackItem(
            ref="stack:7",
            stack_id=7,
            label=ARCANE_ENDEAVOR_NAME,
            kind="spell",
            controller="Alice",
        )
        raw = {"op": ARCANE_ENDEAVOR_OP, "p2_b4_11_version": 1, "player": "$controller"}
        bound = bind_p2_b4_11_effect(None, item, raw)
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "Alice")
        self.assertEqual(bound["_source_ref"], "stack:7")

    def test_arcane_endeavor_roll_choose_and_draw_p2_sb_131(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(ARCANE_ENDEAVOR_OP)
        sink = _FakeSink(seed=17, turn_sequence=4, actor="Alice")

        prep = handler.prepare(
            {
                "op": ARCANE_ENDEAVOR_OP,
                "p2_b4_11_version": 1,
                "_actor": "Alice",
                "_source_ref": "stack:1",
            },
            sink,
        )
        self.assertIsInstance(prep, SemanticChoicePreparation)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        rolls = prep.continuation_effect["_rolls"]
        self.assertEqual(len(rolls), 2)
        self.assertTrue(all(1 <= r <= 8 for r in rolls))

        # Choose index 0 -> draw rolls[0], cast limit rolls[1]
        comp0 = handler.complete(prep.continuation_effect, {"chosen_index": 0}, sink)
        self.assertIsInstance(comp0, SemanticChoiceCompletion)
        self.assertEqual(len(comp0.intents), 1)
        self.assertIsInstance(comp0.intents[0], ArcaneEndeavorDrawIntent)
        self.assertEqual(len(comp0.prepend_effects), 1)
        self.assertEqual(comp0.prepend_effects[0]["op"], ARCANE_ENDEAVOR_CAST_OP)
        self.assertEqual(comp0.prepend_effects[0]["_cast_mv_limit"], rolls[1])

        execute_creation_intent(sink, comp0.intents[0])
        self.assertEqual(sink.drawn, [("Alice", rolls[0])])
        die_events = [e for e in sink.events if e["code"] == "die.roll"]
        self.assertEqual(len(die_events), 2)

        # Choose index 1 -> draw rolls[1], cast limit rolls[0]
        comp1 = handler.complete(prep.continuation_effect, {"chosen_index": 1}, sink)
        self.assertEqual(comp1.prepend_effects[0]["_cast_mv_limit"], rolls[0])
        execute_creation_intent(sink, comp1.intents[0])
        self.assertEqual(sink.drawn[-1], ("Alice", rolls[1]))

    def test_arcane_endeavor_cast_filter_cast_and_decline_p2_sb_131(self) -> None:
        registry = default_semantic_choice_registry()
        cast_handler = registry.handler_for_operation(ARCANE_ENDEAVOR_CAST_OP)

        legal_inst = _make_card("c1", "Opt", "Instant", 1, zone="hand")
        legal_sorc = _make_card("c2", "Divination", "Sorcery", 3, zone="hand")
        too_big = _make_card("c3", "Time Stretch", "Sorcery", 10, zone="hand")
        creature = _make_card("c4", "Llanowar Elves", "Creature — Elf Druid", 1, zone="hand")
        sink = _FakeSink(
            cards=[legal_inst, legal_sorc, too_big, creature],
            zones={"hand": ["c1", "c2", "c3", "c4"]},
        )

        prep = cast_handler.prepare(
            {
                "op": ARCANE_ENDEAVOR_CAST_OP,
                "p2_b4_11_version": 1,
                "_actor": "Alice",
                "_source_ref": "stack:1",
                "_cast_mv_limit": 3,
            },
            sink,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("card:c1", "card:c2"))
        self.assertTrue(prep.request.choice.optional)

        # Reject illegal choice (creature / too big)
        with self.assertRaises(SemanticChoiceError):
            cast_handler.complete(prep.continuation_effect, {"card_ref": "card:c3"}, sink)
        with self.assertRaises(SemanticChoiceError):
            cast_handler.complete(prep.continuation_effect, {"card_ref": "card:c4"}, sink)

        # Decline
        decline_comp = cast_handler.complete(prep.continuation_effect, {"card_ref": None}, sink)
        self.assertIsInstance(decline_comp.intents[0], ArcaneEndeavorCastIntent)
        self.assertIsNone(decline_comp.intents[0].card_ref)
        execute_creation_intent(sink, decline_comp.intents[0])
        self.assertEqual(len(sink.state.stack), 0)

        # Cast legal sorcery
        cast_comp = cast_handler.complete(prep.continuation_effect, {"card_ref": "card:c2"}, sink)
        execute_creation_intent(sink, cast_comp.intents[0])
        self.assertEqual(len(sink.state.stack), 1)
        self.assertEqual(sink.state.stack[0].label, "Divination")
        self.assertTrue(sink.state.stack[0].context["without_paying_mana_cost"])
        self.assertEqual(sink.state.cards["c2"].zone, "stack")

    def test_arcane_endeavor_cast_no_legal_spell_autocontinues_p2_sb_131(self) -> None:
        registry = default_semantic_choice_registry()
        cast_handler = registry.handler_for_operation(ARCANE_ENDEAVOR_CAST_OP)
        creature = _make_card("c1", "Grizzly Bears", "Creature — Bear", 2, zone="hand")
        sink = _FakeSink(cards=[creature], zones={"hand": ["c1"]})

        prep = cast_handler.prepare(
            {
                "op": ARCANE_ENDEAVOR_CAST_OP,
                "p2_b4_11_version": 1,
                "_actor": "Alice",
                "_source_ref": "stack:1",
                "_cast_mv_limit": 2,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsNone(prep.preparation_intents[0].card_ref)

    def test_bag_of_tricks_match_and_bottom_order_p2_sb_131(self) -> None:
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(BAG_OF_TRICKS_OP)

        seed = _find_seed_for_bag_of_tricks(
            want_roll=3, source_ref="stack:5", turn_sequence=2, actor="Alice"
        )
        # Library list: index -1 is top.
        untouched = _make_card("u1", "Forest", "Basic Land — Forest", 0)
        match_card = _make_card("m1", "Wood Elves", "Creature — Elf Scout", 3)
        miss_creature = _make_card("x1", "Llanowar Elves", "Creature — Elf Druid", 1)
        miss_spell = _make_card("x2", "Cultivate", "Sorcery", 3)

        sink = _FakeSink(
            seed=seed,
            turn_sequence=2,
            actor="Alice",
            cards=[untouched, match_card, miss_creature, miss_spell],
            zones={"library": ["u1", "m1", "x1", "x2"]},
        )

        prep = handler.prepare(
            {
                "op": BAG_OF_TRICKS_OP,
                "p2_b4_11_version": 1,
                "_actor": "Alice",
                "_source_ref": "stack:5",
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], BagOfTricksIntent)

        _, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertEqual(details["roll_result"], 3)
        self.assertTrue(details["matched"])
        self.assertEqual(details["put_onto_battlefield_ref"], "card:m1")
        self.assertEqual(sink.state.cards["m1"].zone, "battlefield")
        self.assertEqual(sink.state.players["Alice"].zones["battlefield"], ["m1"])

        # Library now has untouched on top ([-1]) and x1, x2 on the bottom ([:2])
        lib = sink.state.players["Alice"].zones["library"]
        self.assertEqual(len(lib), 3)
        self.assertEqual(lib[-1], "u1")
        self.assertEqual(set(lib[:2]), {"x1", "x2"})

    def test_bag_of_tricks_no_match_and_empty_library_p2_sb_131(self) -> None:
        seed = _find_seed_for_bag_of_tricks(
            want_roll=7, source_ref="stack:6", turn_sequence=2, actor="Alice"
        )
        c1 = _make_card("a1", "Forest", "Basic Land — Forest", 0)
        c2 = _make_card("a2", "Grizzly Bears", "Creature — Bear", 2)
        sink = _FakeSink(
            seed=seed,
            turn_sequence=2,
            actor="Alice",
            cards=[c1, c2],
            zones={"library": ["a1", "a2"]},
        )
        _, details = execute_creation_intent(
            sink, BagOfTricksIntent(actor="Alice", source_ref="stack:6")
        )
        self.assertFalse(details["matched"])
        self.assertIsNone(details["put_onto_battlefield_ref"])
        self.assertEqual(sink.state.players["Alice"].zones["battlefield"], [])
        self.assertEqual(set(sink.state.players["Alice"].zones["library"]), {"a1", "a2"})

        empty_sink = _FakeSink(seed=seed, turn_sequence=2, actor="Alice")
        _, empty_details = execute_creation_intent(
            empty_sink, BagOfTricksIntent(actor="Alice", source_ref="stack:6")
        )
        self.assertFalse(empty_details["matched"])
        self.assertEqual(empty_details["revealed_refs"], [])


if __name__ == "__main__":
    unittest.main()
