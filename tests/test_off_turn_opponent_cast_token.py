"""Observe the opponent's cast turn and create one fixed creature token."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_cast_events import OFF_TURN_OPPONENT_TOKEN_CAPABILITY
from scripts.build_test_database import build_fixture_database


class OffTurnOpponentCastTokenTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="off-turn-opponent-cast.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "off-turn-opponent-cast-token-cards.json",
        ),
        deck_name="March",
        commander="Generic Bound Commander",
        land="Generic Bound Plains",
    )

    def test_march_uses_only_original_opponent_off_turn_casts_and_replays(self):
        for active, caster in (("A", "B"), ("B", "B"), ("B", "A")):
            with self.subTest(active=active, caster=caster):
                session = self.session(180205)
                origin = self.add(session.engine, "March of the World Ooze")
                spell = self.add(session.engine, "Unsummon", seat=caster, zone="hand")
                bear = self.add(session.engine, "Grizzly Bears", seat="C")
                self.add(session.engine, "Island", seat=caster, ref="march-spell-land")
                scenario.prepare_checkpoint(self, session, origin, actor=active, active=active)
                self.cast_for(session, caster, spell, [bear.ref])
                eligible = active == "A" and caster == "B"
                self.assertEqual(int(eligible), self.trigger_count(session, origin))
                session = self.replay(session, load=True)
                if eligible:
                    self.resolve_top(session)
                self.resolve_top(session)
                tokens = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
                self.assertEqual(int(eligible), len(tokens))
                if eligible:
                    token, = tokens
                    self.assertEqual(("A", "Elephant Token"), (token.controller, token.printed_name))
                    self.assertEqual(6, session.engine._numeric_stat(token.object_id, "power"))
                    self.assertEqual(6, session.engine._numeric_stat(token.object_id, "toughness"))
                self.replay(session, load=True)

    def test_march_requires_exact_cast_result_dependency(self):
        self.assert_requires_capability("a04696c4-4138-47e2-8da4-81d61748519f", OFF_TURN_OPPONENT_TOKEN_CAPABILITY)

    def test_march_off_turn_match_mutation_is_killed(self):
        test = type(self)("test_march_requires_exact_cast_result_dependency")
        with patch("_quorune_rules_native.native_off_turn_opponent_elephant_text", return_value=False):
            self.assert_mutation_detected(test)
