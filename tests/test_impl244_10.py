"""CR 701.51–52 boundary tests. No card program or admission fabricated."""
import json
import unittest
from random import Random
from types import SimpleNamespace
from unittest.mock import patch

from quorune.card_printing import CardPrinting
from quorune.compiler.attraction_templates import AttractionAction, attraction_instruction
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem
from quorune.rules.attractions import AttractionDeckSpec, prepare_attractions
from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
from quorune.semantic_choices.attraction import AttractionTable
from quorune.zone_object_state import reset_card_after_zone_change
from quorune.zone_trigger_processing import semantic_event_sources
from test_attraction_decks import printing


class Host:
    """Control replacement outcomes at move_card; capture discovery and publication."""

    def __init__(self):
        players = {s: PlayerState(s, s, life=0) for s in "ABC"}
        self.state = GameState("table", GameConfig(seed=71), players, {}, {}, {},
                               list(players), None, None)
        self.semantics = SimpleNamespace(programs_for_oracle=lambda _: (), programs_for_event=lambda _: ())
        self.events = []
        self.moves = []
        self.logs = []
        self.destination = "battlefield"

    def _semantic_event_sources(self, *, zones):
        return semantic_event_sources(self.state.cards.values(),
                                      active_seats=self.state.active_seats(), zones=zones)

    def _effective_card_data(self, card):
        return {"type_line": "Artifact — Attraction"}

    def _log(self, actor, kind, message, data, **kwargs):
        self.logs.append((actor, kind, data))

    def _dispatch_semantic_event(self, event, context, *, sources=()):
        self.events.append((event, context, tuple(c.logical_object_id for c in sources)))

    def move_card(self, oid, destination, *, controller, **kwargs):
        self.moves.append((oid, destination, controller, kwargs))
        card = self.state.cards[oid]
        if self.destination is None:
            return card
        self.state.players[card.owner].zones[card.zone].remove(oid)
        reset_card_after_zone_change(card, destination=self.destination, stack_to_battlefield=False)
        card.zone = self.destination
        card.zone_change_counter += 1
        card.controller = controller
        self.state.players[controller].zones[card.zone].append(oid)
        return card


def restored(item):
    return StackItem.from_dict(json.loads(json.dumps(item.to_dict())))


class AttractionInstructionTests(unittest.TestCase):
    def setUp(self):
        self.host = Host()
        self.item = StackItem("stack-id", "ability-1", "ability", "A", "fixture")
        # Identical Oracle identity, distinct physical printings and lights.
        pool = (printing(0), printing(0), printing(0, "b"))
        self.piles = prepare_attractions(
            players=tuple("ABC"), decks=tuple(AttractionDeckSpec(s, "limited", pool) for s in "AB"),
            pools={s: pool for s in "AB"}, main_ids=frozenset(), opponents={},
            actions=(), rng=Random(52),
        )
        self.ids = {}
        self.cards = self.host.state.cards
        for pile in self.piles:
            ids = tuple(f"private-{pile.owner}-{i}" for i in range(3))
            self.ids[pile.owner] = ids
            for oid, p in zip(ids, pile.cards, strict=True):
                self.cards[oid] = CardInstance(
                    oid, oid, p.reference.oracle_id, p.english_name, pile.owner,
                    pile.owner, "command", face_down=True,
                    printing=CardPrinting(scryfall_id=p.reference.printing_id),
                )
                self.host.state.players[pile.owner].zones["command"].append(oid)
        self.table = AttractionTable.bind(self.host, self.piles, self.ids)

    def run_action(self, text="Open an Attraction.", *, item=None, pointer=0):
        return self.table.resolve(self.host, item or self.item, attraction_instruction(text),
                                  pointer=pointer)

    def test_only_closed_instructions_and_registered_seats(self):
        for text in ("You may open an Attraction.", "Whenever you open an Attraction, draw.",
                     "Open an Attraction. Draw a card.", "Roll a six-sided die."):
            self.assertIsNone(attraction_instruction(text))
            with self.assertRaises(ValueError):
                self.run_action(text)
        self.item.controller = "C"
        self.assertEqual(self.run_action(), (None, ()))
        self.assertEqual(self.host.moves, [])
        self.assertFalse(self.host.events)
        self.item.controller = "A"
        with self.assertRaises(ValueError):
            self.run_action()
        self.assertFalse(self.host.moves)

    def test_top_only_face_up_private_and_replayed_once(self):
        _, second, top = self.ids["A"]
        expected = None, (top + "@1",)
        self.assertEqual(self.run_action(), expected)
        self.assertEqual(self.run_action(item=restored(self.item)), expected)
        self.assertEqual(len(self.host.moves), 1)
        oid, zone, controller, kwargs = self.host.moves[0]
        self.assertEqual((oid, zone, controller), (top, "battlefield", "A"))
        self.assertEqual(kwargs["putting_player"], "A")
        self.assertTrue(kwargs["semantic_events"])
        self.assertFalse(self.cards[top].face_down)
        self.assertEqual(self.cards[second].zone, "command")
        self.assertTrue(self.cards[second].face_down)
        self.assertEqual(self.host.events, [("attraction.opened", {
            "player": "A", "object_id": top, "logical_object_id": top + "@1",
        }, ())])
        for hidden in (second, *self.ids["B"]):
            self.assertNotIn(hidden, repr((self.table, self.host.events, self.item.context)))

    def test_exhaustion_and_returned_command_card_are_not_draws(self):
        for pointer, oid in enumerate(reversed(self.ids["A"])):
            self.assertEqual(self.run_action(pointer=pointer), (None, (oid + "@1",)))
        self.host.destination = "command"
        self.host.move_card(self.ids["A"][0], "command", controller="A")
        self.assertEqual(self.run_action(pointer=3), (None, ()))
        self.assertEqual(len(self.host.moves), 4)
        self.assertEqual(len(self.host.events), 3)

    def test_prevented_redirected_and_unrelated_entry_do_not_open(self):
        top = self.ids["A"][-1]
        self.host.destination = None
        self.assertEqual(self.run_action(), (None, ()))
        self.assertEqual(self.cards[top].zone, "command")
        self.host.destination = "exile"
        self.assertEqual(self.run_action(pointer=1), (None, ()))
        self.assertEqual(self.cards[top].zone, "exile")
        self.host.destination = "battlefield"
        self.host.move_card(self.ids["B"][-1], "battlefield", controller="B")
        self.assertEqual(self.host.events, [])

    def test_stale_printing_and_duplicate_registration_are_atomic(self):
        ids = dict(self.ids, A=(self.ids["A"][0],) * 3)
        with self.assertRaises(ValueError):
            AttractionTable.bind(self.host, self.piles, ids)
        top = self.cards[self.ids["A"][-1]]
        original = top.printing
        top.printing = CardPrinting(scryfall_id="other")
        with self.assertRaises(ValueError):
            self.run_action()
        self.assertEqual((self.host.moves, self.host.events, self.item.context), ([], [], {}))
        top.printing = original
        self.assertEqual(self.run_action()[1], (top.logical_object_id,))

    def enter_all(self):
        for owner, ids in self.ids.items():
            for oid in ids:
                self.host.move_card(oid, "battlefield", controller=owner)

    def test_all_faces_use_current_controller_and_printing(self):
        self.enter_all()
        # Exchange a pair of identical lights. Ownership no longer predicts control.
        for owner, other in (("A", "B"), ("B", "A")):
            next(c for c in self.cards.values() if c.owner == owner
                 and c.printing.scryfall_id.endswith("-a")).controller = other
        for face in range(1, 7):
            with self.subTest(face=face):
                die = FixedDieRollOccurrence("A", f"ability-1|{face}", 6, (face,), (), (face,))
                self.host.events.clear()
                with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die",
                           return_value=die) as roll:
                    actual = self.run_action("Roll to visit your Attractions.", pointer=face)
                    replay = self.run_action("Roll to visit your Attractions.", pointer=face,
                                             item=restored(self.item))
                    roll.assert_called_once_with(self.host, self.item, sides=6,
                                                 instruction_pointer=face)
                expected = tuple(c.logical_object_id for c in self.cards.values()
                                 if c.controller == "A" and (face == 6 or face == (
                                     2 if c.printing.scryfall_id.endswith("-a") else 3)))
                self.assertEqual(actual, (face, expected))
                self.assertEqual(replay, actual)
                self.assertEqual(len(expected), (0, 2, 1, 0, 0, 3)[face - 1])
                self.assertEqual(self.host.events, [] if not expected else [
                    ("attraction.visited", {"player": "A", "result": face,
                                            "stack": "ability-1", "instruction_pointer": face},
                     expected)])

    def test_real_roll_once_after_restore_and_reject_changed_action(self):
        self.enter_all()
        self.cards[self.ids["A"][0]].phased_out = True
        text = "Roll to visit your Attractions."
        result = self.run_action(text)
        self.assertEqual(self.run_action(text, item=restored(self.item)), result)
        self.assertEqual(self.host.logs, [("A", "die.roll", {
            "player": "A", "sides": 6, "result": result[0], "stack": self.item.ref,
        })])
        self.assertNotIn(self.cards[self.ids["A"][0]].logical_object_id, result[1])
        with self.assertRaises(ValueError):
            self.table.resolve(self.host, restored(self.item), AttractionAction.OPEN, pointer=0)
        self.assertEqual(len(self.host.moves), 6)

    def test_engine_move_and_transaction_recovery(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests, FIXTURE

        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "rides.sqlite3"
            fixture = Path(tmp) / "ride.json"
            fixture.write_text(json.dumps({"schema_version": 1, "cards": [{
                "oracle_id": "oracle-0", "name": "Ride 0", "mana_cost": "", "cmc": 0,
                "type_line": "Artifact — Attraction", "layout": "normal",
                "oracle_text": "", "colors": [], "color_identity": [],
                "legalities": {"commander": "legal"},
            }]}), encoding="utf-8")
            build_fixture_database([FIXTURE, fixture], db_path)
            self.db = CardDatabase(db_path)
            try:
                self.register_fixture_cards_on_add = True
                self.deck = DeckDefinition("Table", [
                    DeckEntry("Generic Bound Commander", 1, "commander"),
                    DeckEntry("Generic Bound Plains", 99),
                ], ["Generic Bound Commander"])
                engine = BoundEffectProgramRuntimeTests.session(self, 70151).engine
                for card in self.cards.values():
                    engine.state.cards[card.object_id] = card
                    engine.state.players[card.owner].zones["command"].append(card.object_id)
                table = AttractionTable.bind(engine, self.piles, self.ids)
                top = self.ids["A"][-1]
                second = self.ids["A"][-2]
                dispatch = engine._dispatch_semantic_event

                def interrupt(event, context, **kwargs):
                    if event == "attraction.opened":
                        self.assertEqual(engine.state.cards[top].zone, "battlefield")
                        raise RuntimeError("interrupted discovery")
                    return dispatch(event, context, **kwargs)

                with patch.object(engine, "_dispatch_semantic_event", side_effect=interrupt):
                    with self.assertRaisesRegex(RuntimeError, "interrupted discovery"):
                        with engine.transaction():
                            table.resolve(engine, self.item, AttractionAction.OPEN, pointer=0)
                self.assertEqual(self.item.context, {})
                self.assertEqual(engine.state.cards[top].zone, "command")
                self.assertTrue(engine.state.cards[top].face_down)
                with engine.transaction():
                    receipt = table.resolve(engine, self.item, AttractionAction.OPEN, pointer=0)
                self.assertEqual(receipt, (None, (top + "@1",)))
                self.assertIn(top, engine.state.players["A"].zones["battlefield"])
                self.assertFalse(engine.state.cards[top].face_down)
                self.assertTrue(engine.state.cards[second].face_down)
                self.assertIn(second, engine.state.players["A"].zones["command"])
            finally:
                self.db.close()

    def test_unknown_lights_fail_before_die_publication(self):
        self.enter_all()
        self.cards[self.ids["A"][1]].printing = None
        with self.assertRaises(ValueError):
            self.run_action("Roll to visit your Attractions.")
        self.assertEqual((self.host.logs, self.host.events, self.item.context), ([], [], {}))

    def test_copy_cannot_borrow_the_physical_printings_lights(self):
        self.enter_all()
        self.cards[self.ids["A"][0]].annotations["copy_overrides"] = {}
        with self.assertRaisesRegex(ValueError, "light provenance"):
            self.run_action("Roll to visit your Attractions.")
        self.assertEqual(self.host.logs, [])
        self.assertEqual(self.host.events, [])

    def test_receipt_cannot_change_instruction_or_stack_identity(self):
        self.run_action()
        for field in ("ref", "stack_id"):
            changed = restored(self.item)
            setattr(changed, field, "another")
            with self.assertRaises(ValueError):
                self.run_action(item=changed)
        changed = restored(self.item)
        changed.context["attraction_resolution_1"] = changed.context.pop("attraction_resolution_0")
        with self.assertRaises(ValueError):
            self.run_action(item=changed, pointer=1)
        self.assertEqual(len(self.host.moves), 1)

    def test_controller_without_deck_can_still_visit(self):
        self.enter_all()
        self.item.controller = "C"
        ride = self.cards[self.ids["A"][2]]
        ride.controller = "C"
        die = FixedDieRollOccurrence("C", "ability-1|0", 6, (6,), (), (6,))
        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", return_value=die):
            result = self.run_action("Roll to visit your Attractions.")
        self.assertEqual(result, (6, (ride.logical_object_id,)))
        self.assertEqual(self.host.events[0][2], result[1])
