"""A synthetic trusted resolution boundary, never card admission evidence."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.compiler.resolution_effect_templates import typed_resolution_effect_template
from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.executor import prepare_stack_resolution_effect
from quorune.semantics import SemanticProgram
from quorune.turn_counter_coordination import MainActionSetup

import test_impl244_10 as fixtures


OPEN = "Open an Attraction."
VISIT = "Roll to visit your Attractions."


def template(text):
    return typed_resolution_effect_template(text, card_name="Test spell", source_is_permanent=False)


class AttractionStackTests(unittest.TestCase):
    def setUp(self):
        self.game = fixtures.AttractionInstructionTests()
        self.game.setUp()
        self.host = self.game.host
        self.host.main_action_setup = MainActionSetup("table", attractions=self.game.table)
        self.item = self.game.item
        self.item.kind = "spell"
        self.item.context["currently_resolving"] = True
        self.host.state.stack.append(self.item)
        self.host.semantics.get = lambda key: self.program if key == self.program.key else None
        self.host.semantic_program_is_current_trusted = lambda program: program is self.program
        self.compile(OPEN)

    def compile(self, text):
        name, effects, target, mechanics = template(text)
        self.assertIsNone(target)
        self.assertEqual(len(effects), 1)
        self.assertEqual(mechanics, (name.removesuffix("-v1"),))
        self.effect = dict(effects[0])
        # No production program or capability is registered by this proposal.
        self.program = SimpleNamespace(
            key=name, effects=[dict(self.effect)], event="resolve", active_zone="stack",
            requires_arbiter=False, handlers=[], event_condition=None, cost_schema=None,
            target_schema=None,
        )
        self.item.semantic_key = self.program.key

    def resolve(self, *, effect=None, pointer=0):
        self.assertIsNone(prepare_stack_resolution_effect(
            self.host, self.item, self.effect if effect is None else effect,
            instruction_pointer=pointer,
        ))

    def reload(self):
        self.item = fixtures.restored(self.item)
        self.host.state.stack[-1] = self.item

    def test_top_entry_once_after_reload(self):
        lower, next_card, top = self.game.ids["A"]
        self.resolve()
        self.reload()
        self.resolve()
        card = self.game.cards[top]
        self.assertEqual((card.zone, card.face_down, card.controller), ("battlefield", False, "A"))
        self.assertEqual(self.host.events, [("attraction.opened", {
            "player": "A", "object_id": top, "logical_object_id": top + "@1",
        }, ())])
        self.assertEqual(len(self.host.moves), 1)
        public = json.dumps([self.item.to_dict(), self.host.events])
        for oid in (lower, next_card, *self.game.ids["B"]):
            self.assertNotIn(oid, public)
            self.assertTrue(self.game.cards[oid].face_down)
            self.assertEqual(self.game.cards[oid].zone, "command")

    def test_registration_and_exhaustion_are_actor_local(self):
        self.item.controller = "C"
        self.resolve()
        self.assertEqual(self.host.moves, [])
        self.assertEqual(self.host.events, [])
        self.item.controller = "A"
        for n in range(4):
            self.item.context = {"currently_resolving": True}
            self.item.ref = f"open-{n}"
            self.item.stack_id = f"stack-{n}"
            self.resolve()
        self.assertEqual([row[0] for row in self.host.moves], list(reversed(self.game.ids["A"])))
        self.assertEqual(len(self.host.events), 3)

    def test_prevented_redirected_and_ordinary_do_not_emit_open(self):
        self.host.destination = None
        self.resolve()
        self.reload()
        self.resolve()
        self.assertEqual(len(self.host.moves), 1)
        self.host.destination = "exile"
        self.item.context = {"currently_resolving": True}
        self.item.ref = "redirect"
        self.item.stack_id = "second"
        self.resolve()
        self.assertEqual(self.game.cards[self.game.ids["A"][-1]].zone, "exile")
        self.host.destination = "battlefield"
        self.host.move_card(self.game.ids["A"][0], "battlefield", controller="A")
        self.assertEqual(self.host.events, [])
        self.assertEqual(self.item.context["attraction_resolution_0"]["objects"], [])

    def test_tampering_fails_before_movement(self):
        for changes in ({"action": "visit"}, {"schema_version": True}, {"schema_version": 2},
                        {"player": "B"}, {"result": 6}, {"object_id": self.game.ids["B"][-1]}):
            with self.subTest(changes=changes), self.assertRaises(SemanticNodeError):
                self.resolve(effect={**self.effect, **changes})
        for pointer in (False, 1, -1):
            with self.assertRaises(SemanticNodeError):
                self.resolve(pointer=pointer)
        self.host.semantic_program_is_current_trusted = lambda _: False
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.assertEqual((self.host.logs, self.host.moves, self.host.events), ([], [], []))

    def test_missing_or_wrong_setup_cannot_become_an_empty_deck(self):
        for setup in (None, MainActionSetup("other", attractions=self.game.table)):
            self.host.main_action_setup = setup
            with self.assertRaises(SemanticNodeError):
                self.resolve()
        self.assertNotIn("attraction_resolution_0", self.item.context)
        self.assertEqual(self.host.moves, [])

    def test_visit_one_roll_multiple_sources_after_reload(self):
        self.compile(VISIT)
        self.game.enter_all()
        die = FixedDieRollOccurrence("A", "ability-1|0", 6, (2,), (), (2,))
        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", return_value=die) as roll:
            self.resolve()
            self.reload()
            self.resolve()
            roll.assert_called_once()
        expected = tuple(card.logical_object_id for card in self.game.cards.values()
                         if card.controller == "A" and card.printing.scryfall_id.endswith("-a"))
        self.assertEqual(len(expected), 2)
        self.assertEqual(self.host.events, [("attraction.visited", {
            "player": "A", "result": 2, "stack": "ability-1", "instruction_pointer": 0,
        }, expected)])

    def test_template_cannot_register_unsupported_operation(self):
        for text in (OPEN, VISIT):
            self.compile(text)
            with self.assertRaisesRegex(ValueError, "Unsupported semantic effect operation"):
                SemanticProgram("unregistered", text, effects=[self.effect])

    def test_non_current_or_changed_program_is_rejected(self):
        self.program.effects[0]["schema_version"] = True
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.compile(OPEN)
        self.program.effects.append(dict(self.effect))
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.compile(OPEN)
        self.host.state.stack[-1] = fixtures.restored(self.item)
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.assertEqual(self.host.moves, [])

    def test_explicit_visit_rolls_even_with_no_registered_decks(self):
        self.compile(VISIT)
        self.host.main_action_setup = MainActionSetup("table")
        self.resolve()
        self.reload()
        self.resolve()
        self.assertEqual(len(self.host.logs), 1)
        actor, kind, data = self.host.logs[0]
        self.assertEqual((actor, kind, data["sides"]), ("A", "die.roll", 6))
        self.assertEqual(self.host.events, [("random.dice.rolled", {"player": "A"}, ())])

    def test_discovery_failure_rolls_back_stack_and_private_top(self):
        from quorune.engine import CommanderEngine

        top = self.game.ids["A"][-1]
        before = self.item.to_dict()
        with patch.object(self.host, "_dispatch_semantic_event", side_effect=RuntimeError("stop")):
            with self.assertRaisesRegex(RuntimeError, "stop"), CommanderEngine.transaction(self.host):
                self.resolve()
        self.item = self.host.state.stack[-1]
        self.assertEqual(self.item.to_dict(), before)
        card = self.host.state.cards[top]
        self.assertTrue(card.face_down)
        self.assertEqual(card.zone, "command")
        self.resolve()
        self.assertEqual(self.host.events[0][1]["logical_object_id"], top + "@1")
        self.assertEqual(len(self.host.events), 1)

    def test_deckless_actor_controls_another_players_ride(self):
        self.compile(VISIT)
        self.item.controller = "C"
        top = self.game.ids["B"][-1]
        self.host.move_card(top, "battlefield", controller="C")
        die = FixedDieRollOccurrence("C", "ability-1|0", 6, (6,), (), (6,))
        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", return_value=die):
            self.resolve()
        self.assertEqual(self.host.events[0][2], (top + "@1",))
        self.assertEqual(self.host.events[0][1]["player"], "C")

    def test_replay_cannot_reassign_open_receipt_to_another_seat(self):
        self.resolve()
        self.reload()
        self.item.controller = "B"
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.assertEqual(len(self.host.events), 1)
        self.assertEqual(len(self.host.moves), 1)
        self.assertTrue(all(self.game.cards[oid].face_down for oid in self.game.ids["B"]))

    def test_malformed_program_and_unrelated_instructions(self):
        from quorune.compiler.attraction_templates import attraction_template

        for line in ("You may open an Attraction.", "Open an Attraction. Draw a card.",
                     "Whenever you open an Attraction, draw a card.", "Roll a six-sided die."):
            self.assertIsNone(attraction_template(line))
        self.program.effects = [None]
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.assertEqual(self.host.moves, [])

    def test_unreviewed_action_does_not_close_commander_ir(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from test_bound_effect_programs import record

        registry = load_default_capability_registry()
        for text in (OPEN, VISIT):
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text), capability_registry=registry,
                                         capability_profile="commander_review")
                self.assertNotEqual(ir.status, "exact")

    def test_stale_physical_binding_cannot_fall_through_to_lower_card(self):
        top = self.game.ids["A"][-1]
        self.game.cards[top].printing = None
        with self.assertRaises(SemanticNodeError):
            self.resolve()
        self.assertEqual(self.host.moves, [])
        self.assertNotIn("attraction_resolution_0", self.item.context)
