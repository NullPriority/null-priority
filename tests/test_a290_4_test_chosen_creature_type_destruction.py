import scenario_protocol_fixture as scenario
import unittest
import test_chosen_creature_type_destruction as fixtures
import json
from inherited_composition_fixture import InheritedNativeFixture
from test_chosen_creature_type_destruction import EXTINCTION


class ChosenCreatureTypeDestructionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixtures.ChosenCreatureTypeDestructionTests.setUpClass.__func__)
    _choose_action = fixtures.ChosenCreatureTypeDestructionTests._choose_action
    _commit_choice = fixtures.ChosenCreatureTypeDestructionTests._commit_choice

    def test_compound_choice_rejects_single_words_and_wrong_family_before_replay(self):
        game = self.session(6494141)
        spell = self.add(game.engine, EXTINCTION, zone="hand")
        changeling = self.add(game.engine, "Universal Automaton", seat="C")
        bear = self.add(game.engine, "Grizzly Bears", seat="D")
        private = self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand",
                           ref="compound-choice-private")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "B": 1})
        self.cast(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        # Shared helper also rejects an opposing principal and reused action,
        # checking the authoritative hash before and after each rejection.
        destruction = self._commit_choice(game, "Time Lord", rejected=(
            {"creature_type": "Time"}, {"creature_type": "Lord"},
            {"creature_type": "Timelord"}, {"creature_type": "Forest"},
            {"creature_type": "Time Lord", "choice": "Time Lord"},
        ))
        self.assertEqual((1, 1), (destruction["affected_count"], destruction["destroyed_count"]))
        self.assertEqual("graveyard", game.state.cards[changeling.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)
