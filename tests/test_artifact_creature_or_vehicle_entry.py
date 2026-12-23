"""Observe one permanent arrival under the printed artifact creature or Vehicle union."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ArtifactCreatureOrVehicleEntryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="artifact-creature-or-vehicle-entry.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "artifact-creature-or-vehicle-entry-cards.json",
        ),
        deck_name="Artifact or Vehicle entry",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_canoptek_draws_once_for_another_nontoken_artifact_creature_or_vehicle(self):
        game = self.session(60367720)
        source = self.add(game.engine, "Canoptek Spyder", zone="hand")
        servo_spell = self.add(game.engine, "Servo Exhibition", zone="hand")
        cases = [
            (self.add(game.engine, "Ornithopter", zone="hand"), True),
            (self.add(game.engine, "Consulate Dreadnought", zone="hand"), True),
            (self.add(game.engine, "Sol Ring", zone="hand"), False),
            (self.add(game.engine, "Grizzly Bears", zone="hand"), False),
            (servo_spell, False),
        ]
        scenario.prepare_checkpoint(self, game, source, servo_spell, mana={"C": 9, "G": 1, "W": 1})
        self.cast_for(game, "A", source, reserve={"G": 1, "W": 1})
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, source))
        for card, triggers in cases:
            with self.subTest(card=card.printed_name):
                hand_before_cast = len(game.state.players["A"].zones["hand"])
                self.cast_for(game, "A", card)
                self.resolve_top(game)
                self.assertEqual(int(triggers), self.trigger_count(game, source))
                if triggers:
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                self.assertEqual(hand_before_cast - 1 + triggers, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(2, sum(card.is_token and card.printed_name == "Servo Token"
                                for card in game.state.cards.values()))
        self.replay(game, load=True)
