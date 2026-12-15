"""Opponent land entry uses the event controller and the original trigger source (CR 400.7, 603.2, 608.2c)."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_result_shapes import is_closed_fixed_event_player_result_program
from scripts.build_test_database import build_fixture_database

NAME = "Nightshade Harvester"
PROFILE = "commander_review"


class NightshadeHarvesterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-land-entry.sqlite3"
        fixture_dir = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixture_dir / "nightshade-harvester-cards.json",
            fixture_dir / "bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Opponent land entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_full_clause_preserves_order_and_keeps_neighboring_shapes_closed(self):
        card = self.db.lookup(NAME, fuzzy=False)

        def compile_card(text):
            return compile_oracle_card(replace(card, oracle_text=text),
                                       capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, node.text)
        self.assertEqual("land.enter", node.event)
        self.assertIsNone(node.target_schema)
        loss, counter = node.effects
        self.assertEqual(("lose_life", "$context.controller", 1),
                         (loss["op"], loss["player"], loss["amount"]))
        self.assertEqual(("place_counters", "$source.zone_object", "+1/+1", 1),
                         (counter["op"], counter["card"], counter["counter"], counter["amount"]))
        self.assertIn("counter.producer.fixed_effect", node.capability_dependencies)

        text = card.oracle_text
        for changed in (
            text.replace("an opponent controls", "you control"),
            text.replace("on this creature", "on target creature"),
            text.replace("Put a +1/+1 counter", "You may put a +1/+1 counter"),
            text + " Draw a card.",
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual("exact", compile_card(changed).status)
        inherited = compile_card("Whenever a land an opponent controls enters, that player loses 2 life and you gain 2 life.")
        self.assertEqual("exact", inherited.status, inherited.material_residuals)

    def test_real_land_play_affects_only_the_opponent_and_replays_exactly(self):
        for acting_seat in ("A", "B", "C"):
            with self.subTest(acting_seat=acting_seat):
                game = self.session(578013)
                source = self.add(game.engine, NAME)
                land = self.add(game.engine, "Generic Bound Plains", seat=acting_seat, zone="hand", ref="land-to-play")
                game.state.players[acting_seat].land_plays_remaining = 1
                self.prepare(game, actor=acting_seat, active=acting_seat)

                program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                self.assertTrue(is_closed_fixed_event_player_result_program(program))
                self.assertFalse(is_closed_fixed_event_player_result_program(replace(program, event_condition=None)))
                self.checkpoint(game)

                actions = game.packet("pilot:" + acting_seat, full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = [action for action in actions if action["id"].startswith("play-land:" + land.ref)]
                command = {"action_id": offer["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:D", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:" + acting_seat, command)
                self.assertTrue(result.ok, result.summary)
                opponent = acting_seat != "A"
                self.assertEqual(int(opponent), self.trigger_count(game, source))
                self.assertEqual(40, game.state.players[acting_seat].life)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(
                    {seat: 39 if opponent and seat == acting_seat else 40 for seat in "ABCD"},
                    {seat: game.state.players[seat].life for seat in "ABCD"},
                )
                self.assertEqual(int(opponent), game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)
