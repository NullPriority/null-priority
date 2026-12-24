from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune import commander
from quorune.commander_cast_counts import command_zone_tax
from quorune.deck import DeckDefinition, DeckEntry
from quorune.life_state import LifeChange, commit_life_changes, plan_life_changes
from quorune.model import GameConfig
from tests import test_impl248_20 as fixtures
from tests.test_impl247_28 import table


class StartTests(unittest.TestCase):
    def setUp(self):
        self.db = fixtures.DraftConstructionTests()
        self.db.setUp()
        self.plain = DeckDefinition("Deck", [DeckEntry("Spell", 60)], [])

    def start(self, variant, seats="AB", deck=None, **kw):
        config = GameConfig(format_name=variant, seed=4, **kw)
        return commander.initial_review_state(self.db, dict.fromkeys(seats, deck or self.plain), config=config)

    def test_closure273_join_start_StartTests_life(self):
        for variant, expected, options in (
            ("ordinary", [20, 20], {}),
            ("vanguard", [24, 17], dict(vanguard_modifiers={"A": 4, "B": -3})),
            ("archenemy", [20, 40, 20], dict(archenemy_seat="B")),
            ("archenemy", [40, 20, 20], dict(archenemy_seat="A")),
        ):
            state = self.start(variant, "ABC"[:len(expected)], **options)
            self.assertEqual([p.life for p in state.players.values()], expected)
            with self.assertRaises(ValueError):
                commander.initial_commander_state(self.db, dict.fromkeys(state.players, self.plain),
                                                  config=state.config)
        with self.assertRaises(ValueError):
            self.start("vanguard", vanguard_modifiers={"A": 4})
        with self.assertRaises(ValueError):
            self.start("archenemy", archenemy_seat="X")

    def test_brawl(self):
        self.db.brawl_deck()
        for seats, life in (("AB", 25), ("ABC", 30)):
            state = self.start("brawl", seats, self.db.deck)
            self.assertEqual([p.life for p in state.players.values()], [life] * len(seats))
        with self.assertRaises(ValueError):
            self.start("brawl")

    def test_shared(self):
        self.db.brawl_deck()
        for state, expected in (
            (self.start("two_headed_giant", "ABCD", giant_teams=dict(A="1", B="1", C="2", D="2")),
             [27, 27, 30, 30]),
            (self.start("archenemy_commander", "ABCD", self.db.deck, archenemy_seat="D"),
             [57, 57, 57, 60]),
        ):
            host = table(state.config, "ABCD")
            host.state = state
            commit_life_changes(host, plan_life_changes(host, (LifeChange("B", -3),)))
            self.assertEqual([p.life for p in state.players.values()], expected)
        with self.assertRaises(ValueError):
            self.start("two_headed_giant")

    def test_draft(self):
        decks = dict.fromkeys("AB", self.db.deck)
        pools = dict.fromkeys("AB", self.db.pool)
        config = GameConfig(seed=3)
        for _ in range(2):
            state = commander.initial_review_state(self.db, decks, config=config, draft_pools=pools)
            a, b = [state.cards[k] for k in state.players["A"].zones["command"]]
            self.assertNotEqual(a.commander_designation_id, b.commander_designation_id)
            state.players["A"].commander_casts[a.oracle_id] = 1
            self.assertEqual([command_zone_tax(state, "A", card) for card in (a, b)], [2, 0])
            damage = state.players["B"].commander_damage_received
            damage.update({a.commander_designation_id: 20, b.commander_designation_id: 1})
            self.assertEqual(commander.commander_damage_losers(state), ())
            damage[a.commander_designation_id] += 1
            self.assertEqual(commander.commander_damage_losers(state), ("B",))
        with self.assertRaises(ValueError):
            commander.initial_review_state(self.db, decks, config=config, draft_pools={"A": self.db.pool})
        with self.assertRaises(ValueError):
            commander.initial_review_state(self.db, decks, config=replace(config, semantic_policy="trusted_only"),
                                            draft_pools=pools)
        with self.assertRaises(ValueError):
            commander.initial_commander_state(self.db, decks, config=config)
        self.assertEqual(config.profile, "auto")

    def test_seats(self):
        for seats in ("AB", "ABC"):
            state = commander.initial_commander_state(self.db, dict.fromkeys(seats, self.plain))
            self.assertEqual(len(state.cards), 60 * len(seats))
            for seat, player in state.players.items():
                self.assertEqual(player.life, 40)
                self.assertTrue(all(state.cards[k].owner == seat and not state.cards[k].known_to
                                    for k in player.zones["library"]))
        for decks in ({"A": self.plain}, {"A": self.plain, "B": DeckDefinition("Missing", [], [])}):
            with self.assertRaises(ValueError):
                commander.initial_commander_state(self.db, decks)

    def test_piles(self):
        for line in ("Plane — Test", "Scheme", "Artifact — Attraction"):
            self.db.cards["Spell"] = replace(self.db.cards["Spell"], type_line=line)
            with self.assertRaises(ValueError):
                self.start("ordinary")

    def test_stages(self):
        events = []
        register = commander._register_commander_deck

        def designate(*args):
            events.append("command" + args[4].seat)
            return register(*args)

        with patch("quorune.rules.activated_companion.register_companion",
                   side_effect=lambda *args, **kwargs: events.append("companion" + args[3].seat)), patch.object(
                   commander, "_register_commander_deck", side_effect=designate), patch(
                   "quorune.rules.name_stickers.registration",
                   side_effect=lambda *args, **kw: events.append("sheet" + kw["seat"])):
            self.db.brawl_deck()
            commander.initial_commander_state(self.db, dict.fromkeys("AB", self.db.deck), first_player="B")
        self.assertEqual(events, [stage + seat for stage in ("companion", "command", "sheet") for seat in "BA"])
