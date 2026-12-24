from contextlib import nullcontext
from dataclasses import replace
import unittest

from quorune import commander
from quorune.commander_pairing import BrawlConstruction
from quorune.deck import CommanderColorDeclaration, CommanderDeckInventory, DeckEntry, DeckLoader
from quorune.designated_construction import IdentitySnapshot
from quorune.model import GameConfig
from quorune.state_based_actions import player_loss_seats
from tests import test_impl248_20 as fixtures


class Review(unittest.TestCase):
    def setUp(self):
        self.db = fixtures.DraftConstructionTests()
        self.db.setUp()
        self.db.brawl_deck()
        self.db.pinned_reads = nullcontext
        self.deck = self.db.deck
        self.config = GameConfig(format_name="Brawl", seed=7)

    def start(self, seats="AB", policy=None):
        return commander.initial_review_state(
            self.db, dict.fromkeys(seats, self.deck), config=self.config, brawl=policy,
        )

    def test_loss(self):
        for seats, life in (("AB", 25), ("ABC", 30)):
            state = self.start(seats)
            target = state.players["B"]
            self.assertEqual(target.life, life)
            leader = state.cards[state.players["A"].zones["command"][0]]
            target.commander_damage_received[leader.commander_designation_id] = 21
            target.life -= 21
            self.assertEqual(player_loss_seats(state, seats), ())
            from quorune.loop_combat_outcome import CombatCycleOutcome
            cycle = CombatCycleOutcome("B", 1, 0, (), ((leader.commander_designation_id, 1),))
            self.assertEqual(cycle.safe_repeats(state), target.life - 1)
            target.life = 0
            self.assertEqual(player_loss_seats(state, seats), ("B",))
        ordinary = commander.initial_commander_state(self.db, dict.fromkeys("AB", self.deck))
        ordinary.players["B"].commander_damage_received["commander:A:1"] = 21
        self.assertEqual(player_loss_seats(ordinary, "AB"), ("B",))

    def test_pool(self):
        self.deck.metadata["format"] = "Brawl"
        self.db.cards["Lead"] = replace(self.db.cards["Lead"], type_line="Legendary Planeswalker",
                                        legalities={})
        policy = BrawlConstruction(frozenset({"lead", "plains"}))
        self.assertEqual(DeckLoader(self.db).validate_commander_deck(self.deck, brawl=policy), [])
        self.assertEqual(len(self.start(policy=policy).players["A"].zones["library"]), 59)
        for wrong in (None, BrawlConstruction(frozenset())):
            with self.assertRaises(ValueError):
                self.start(policy=wrong)
        with self.assertRaises(ValueError):
            commander.initial_commander_state(self.db, dict.fromkeys("AB", self.deck))
        self.db.cards["Lead"] = replace(self.db.cards["Lead"], type_line="Planeswalker")
        with self.assertRaises(ValueError):
            self.start(policy=policy)

    def test_limits(self):
        for count in (58, 60):
            self.deck.entries[1].quantity = count
            with self.assertRaises(ValueError):
                self.start()
        self.deck.entries[1].quantity = 58
        self.deck.entries.append(DeckEntry("Island"))
        with self.assertRaises(ValueError):
            self.start()
        self.deck.entries[1].name = "Island"
        self.db.cards["Lead"] = replace(self.db.cards["Lead"], color_identity=("U",))
        self.start()
        self.deck.entries[-1].name = "Plains"
        with self.assertRaises(ValueError):
            self.start()
        self.deck.entries[1].quantity = 57
        self.deck.entries[-1] = DeckEntry("Spell", 2)
        with self.assertRaises(ValueError):
            self.start()

    def test_repair275_brawl_Review_declaration(self):
        self.db.cards["Lead"] = lead = replace(
            self.db.cards["Lead"], oracle_text="If Lead is your commander, choose a color before the game begins."
        )
        binding = IdentitySnapshot.declare(lead, "commander:A:1", "U")
        deck = replace(self.deck, color_declaration=CommanderColorDeclaration(binding, "U"))
        with self.assertRaisesRegex(ValueError, "identity"):
            CommanderDeckInventory.resolve(self.db, deck).preview_identity(seat="A")
        deck.entries[1].name = "Island"
        inventory = CommanderDeckInventory.resolve(self.db, deck)
        self.assertEqual(inventory.preview_identity(seat="A").colors, frozenset("U"))
        with self.assertRaises(ValueError):
            inventory.preview_identity(seat="B")
        with self.assertRaises(ValueError):
            inventory.commanders(required=True, seat="A")

    def test_sealed(self):
        from quorune.draft import CommanderBuild, DraftSession, Product
        from quorune.deck import DeckDefinition
        from quorune.variant_setup import Profile
        from tests.test_draft import SEATS, boosters, finish

        self.db.cards["Wastes"] = replace(self.db.cards["Spell"], name="Wastes",
                                          oracle_id="wastes", type_line="Basic Land")
        self.db.by_oracle_id = lambda key: self.db.cards[key.title()]
        for product in (Product.COMMANDER_MASTERS, None):
            paired = product is not None
            rounds = tuple(tuple(replace(pack, product=product or pack.product, cards=tuple(
                replace(card, english_name=name) for card, name in zip(pack.cards, ("Lead", "Mate"))
            )) for pack in row) for row in boosters(Profile.COMMANDER, 2))
            draft = finish(DraftSession.open(Profile.COMMANDER, SEATS, rounds, seed=9))
            count = 58 if paired else 59
            entries = [DeckEntry("Lead", board="commander"), DeckEntry("Wastes", count)]
            if paired:
                entries.append(DeckEntry("Mate", board="commander"))
            builds = tuple(CommanderBuild(actor, DeckDefinition(actor, entries, []),
                                           basics=("wastes",) * count) for actor in SEATS)
            state = draft.start_commander_review(self.db, builds)
            self.assertEqual(state.turn_order[0], draft.prepare_commander().first)
            self.assertEqual(len(state.players["A"].zones["command"]), 1 + paired)
            self.assertTrue(all(not state.cards[key].known_to for key in state.players["A"].zones["library"]))
            for wrong in (replace(builds[0], basics=("wastes",) * (count - 1)),
                          replace(builds[0], additions=("The Prismatic Piper",))):
                with self.assertRaises(ValueError):
                    draft.start_commander_review(self.db, (wrong, *builds[1:]))
            with self.assertRaises(ValueError):
                replace(draft, piles=draft.piles[::-1]).start_commander_review(self.db, builds)
            again = draft.start_commander_review(self.db, builds)
            for seat in SEATS:
                def opening(game):
                    return [game.cards[key].ref for key in game.players[seat].zones["library"]]
                self.assertEqual(opening(state), opening(again))
