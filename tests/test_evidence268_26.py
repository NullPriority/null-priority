"Selection, timing and starting-deck boundaries for late keywords."

import scenario_protocol_fixture as scenario
import unittest

import test_activated_companion as companion
import test_fixed_combat_entry_keyword_lifecycles as combat
import test_mutate_cast_native as mutate
import test_riot_rules as riot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.activated_companion import qualify_starting_deck


class KeywordControls(unittest.TestCase):
    def fixture(self, case):
        class Isolated(case):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_commander_counts_but_sideboard_does_not_for_zirda(self):
        f = self.fixture(companion.ActivatedCompanionTests)
        game = f.game(2682601)
        for board in ("sideboard", "commander", "mainboard"):
            with self.subTest(board=board):
                # Probe the requirement independently of commander legality.
                leader = "Generic Bound Body" if board == "commander" else "Activated Role Commander"
                entries = [DeckEntry(leader, 1, "commander"),
                           DeckEntry("Generic Bound Plains", 98 if board == "mainboard" else 99)]
                if board != "commander":
                    entries.append(DeckEntry("Generic Bound Body", 1, board))
                deck = DeckDefinition("Zirda scope", entries, [leader])
                self.assertEqual(board == "sideboard",
                                 qualify_starting_deck(f.db, game.engine.semantics, deck))

    def test_second_riot_choice_still_belongs_to_destination_controller(self):
        f = self.fixture(riot.RiotRuntimeTests)
        game = f.session(2682602, players=4)
        card = f.add_card(game.engine, seat="A", controller="C", name="Zhur-Taa Goblin",
                          ref="riot-twice", zone="stack")
        f.register_riot(game.engine, card, repeated=True)
        f.begin_entry(game, card)
        for haste in (True, False):
            _, options = f.replacement_options(game, "C")
            selection = next(x for x in options if x.startswith("decline:") == haste)
            self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
            self.reject(game, "A", {"action_id": "choose", "choices": {"replacement": selection}})
            f.choose(game, "C", selection)
        current = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", "C", 1),
                         (current.zone, current.controller, current.counters.get("+1/+1")))
        self.assertTrue(riot.has_effective_haste(game.engine, current))

    def test_normal_heron_enters_without_mutating_or_drawing(self):
        f = self.fixture(mutate.MutateCastNativeTests)
        game, root, source, *_ = f.scene(2682603)
        f.priority(game, "A")
        action = f.action(game, "A", source)
        hand = len(game.state.players["A"].zones["hand"])
        life = game.state.players["D"].life
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": "normal", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack[-1].targets)
        self.assertIsNone(f.resolve(game))
        for card in (root, source):
            current = game.state.cards[card.object_id]
            self.assertEqual("battlefield", current.zone)
            self.assertIsNone(current.permanent_composition)
        self.assertEqual(hand - 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(life + 1, game.state.players["D"].life)
        f.replay(game, load=True)

    def test_second_encore_cannot_respond_to_first_even_with_mana(self):
        f = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        game = f.session(2682604, players=3)
        first, second = [
            f.add_card(game.engine, name="Generic Encore Adept", ref=ref, zone="graveyard")
            for ref in ("first-encore", "second-encore")
        ]
        game.state.players["A"].mana_pool.update({"B": 2, "C": 4})
        f.prepare_main(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ids = {row["id"] for row in actions}
        one, two = [f"activate:{card.ref}:ab1" for card in (first, second)]
        self.assertTrue({one, two} <= ids)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": one, "pay": "auto"})
        self.assertEqual("A", game.state.priority_player)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(3, sum(game.state.players["A"].mana_pool.values()))
        self.reject(game, "A", {"action_id": two, "pay": "auto"})
        self.assertEqual("exile", game.state.cards[first.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
