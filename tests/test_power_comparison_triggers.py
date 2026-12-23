"""Intervening power checks and source-relative graveyard targets with live responses."""

import scenario_protocol_fixture as scenario
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown


class PowerComparisonTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Power comparisons", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_only_greater_power_triggers_and_rechecks_the_entering_incarnation(self):
        for response in (None, "Giant Growth", "Unsummon"):
            with self.subTest(response=response):
                game = self.session(603404)
                source = self.add(game.engine, "Ensign Harry Kim, Operations", ref="observer")
                self.assert_closed(game, source)
                # Ageless Guardian's 1/4 has greater toughness but equal power.
                entrant = self.add(game.engine, "Grizzly Bears" if response else "Ageless Guardian", zone="hand")
                answer = self.add(game.engine, response, zone="hand") if response else None
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 2, "U": 1, "W": 1})
                self.cast_for(game, "A", entrant, reserve={"G": 1, "U": 1})
                self.resolve_top(game)
                if response:
                    self.assertEqual(1, len(game.state.stack))
                    target = entrant if response == "Unsummon" else source
                    self.cast(game, "A", answer, [target.ref])
                    self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                self.assertFalse(game.state.stack)
                self.assertEqual(int(response == "Unsummon"),
                                 game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_attack_reanimation_checks_current_or_last_known_power(self):
        for response in ("Disfigure", "Unsummon"):
            with self.subTest(response=response):
                game = self.session(608208)
                source = self.add(game.engine, "Julian Bashir, Frontier Doctor", ref="attacker")
                source.acquired_control_turn_count = -1
                source.counters["+1/+1"] = 2
                self.assert_closed(game, source)
                eligible = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                self.add(game.engine, "Ageless Guardian", zone="graveyard")
                expensive = self.add(game.engine, "Obsianus Golem", zone="graveyard")
                answer = self.add(game.engine, response, zone="hand")
                self.add(game.engine, "Swamp" if response == "Disfigure" else "Island")
                scenario.prepare_checkpoint(self, game)
                self.attack(game, [(source, "B")])
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [expensive.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [eligible.ref])
                self.cast(game, "A", answer, [source.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                card = game.state.cards[eligible.object_id]
                self.assertEqual("battlefield" if response == "Unsummon" else "graveyard", card.zone)
                self.assertFalse(card.tapped)
                self.assertEqual("graveyard", game.state.cards[expensive.object_id].zone)
                self.replay(game, load=True)
