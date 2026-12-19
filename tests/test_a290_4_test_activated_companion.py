import unittest
import test_activated_companion as fixtures
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckEntry
from quorune.record import authoritative_state_hash


class ActivatedCompanionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixtures.ActivatedCompanionTests.setUpClass.__func__)
    deck = staticmethod(fixtures.ActivatedCompanionTests.deck)
    game = fixtures.ActivatedCompanionTests.game

    def test_companion_rejects_wrong_movement_journal_before_mana_or_role_commit(self):
        from quorune.errors import GameRuleError
        from quorune.rules.activated_companion import ROLE_FIELD
        from quorune.rules.activated_companion_action import companion_action_offer, commit_companion_action

        game = self.game(70213911)
        self.prepare(game, mana={"C": 3})
        self.priority(game, "A")
        engine = game.engine
        offer = companion_action_offer(engine, "A")
        self.assertIsNotNone(offer)
        command = {**offer.to_dict(), "pay": "auto"}
        ref = command["card"]
        before = authoritative_state_hash(game.state)
        for journal in (
            [], False, None,
            {"zone.change:8:2:OTHER": ["x"]},
            {f"zone.change:8:2:OTHER:{ref}": ["x"]},
            {f"zone.change:8:2:{ref}": ["x"], f"zone.change:8:3:{ref}": ["y"]},
            {f"zone.change:8:2:{ref}": {}},
            {f"zone.change:8:2:{ref}": ["x"], "life.mana:foreign:S:1:0": ["y"]},
        ):
            with self.subTest(journal=journal), self.assertRaisesRegex(GameRuleError, "replacement"):
                commit_companion_action(engine, seat="A", response={
                    **command, "_mana_replacement_selections": journal,
                })
            self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.pending_decision = None
        commit_companion_action(engine, seat="A", response=command)
        role = game.state.players["A"].stats[ROLE_FIELD]
        self.assertTrue(role["used"])
        self.assertEqual("hand", game.state.cards[role["object_id"]].zone)
        self.assertFalse(game.state.stack)
        self.assertIsNone(companion_action_offer(engine, "A"))

    def test_companion_starting_deck_includes_commander_but_excludes_sideboard(self):
        from quorune.rules.activated_companion import qualify_starting_deck

        game = self.game(70213912)
        engine = game.engine
        deck = self.deck(role="companion")
        self.assertTrue(qualify_starting_deck(self.db, engine.semantics, deck))
        deck.entries.append(DeckEntry("Generic Bound Body", 1, "sideboard"))
        self.assertTrue(qualify_starting_deck(self.db, engine.semantics, deck))
        # Keep the main deck unchanged while changing only the designated
        # commander's activated-ability fact. Construction legality is separate.
        deck.entries[0] = DeckEntry("Generic Bound Body", 1, "commander")
        deck.commanders = ["Generic Bound Body"]
        self.assertFalse(qualify_starting_deck(self.db, engine.semantics, deck))
        deck.entries[0] = DeckEntry("Activated Role Commander", 1, "commander")
        deck.commanders = ["Activated Role Commander"]
        deck.entries[-1] = DeckEntry("Generic Bound Body", 1, "mainboard")
        self.assertFalse(qualify_starting_deck(self.db, engine.semantics, deck))
