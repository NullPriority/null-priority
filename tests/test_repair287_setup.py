import unittest
from dataclasses import replace

from quorune.commander import initial_review_state, initial_commander_state
from quorune.deck import DeckEntry, DeckLoader, MatchPool
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.opening_hand_model import OpeningOrder
from tests import test_closure273_join_start as fixture


class Setup(unittest.TestCase):
    def setUp(self):
        fixture.StartTests.setUp(self)
        self.decks = dict.fromkeys("AB", self.plain)
        self.config = GameConfig(format_name="ordinary", seed=287)

    def test_totals(self):
        state = initial_review_state(self.db, self.decks, config=self.config)
        self.assertEqual(state.config.starting_life, 20)
        self.assertEqual([p.life for p in state.players.values()], [20, 20])
        self.assertEqual(self.config.starting_life, 40)
        state = initial_commander_state(self.db, self.decks, config=GameConfig(seed=287))
        self.assertEqual([p.life for p in state.players.values()], [40, 40])
        for invalid in (True, -1, 40.0):
            with self.assertRaises(ValueError):
                initial_commander_state(self.db, self.decks, config=GameConfig(starting_life=invalid))

    def test_repair287_setup_Setup_open(self):
        for config in (self.config, GameConfig(format_name="archenemy", archenemy_seat="B")):
            state = initial_review_state(self.db, dict.fromkeys("ABC", self.plain), config=config)
            expected = (("A",), ("B",), ("C",)) if config is self.config else (("B",), ("C", "A"))
            self.assertEqual(OpeningOrder.read(state).blocks, expected)
            state.turn_order = state.turn_order[:-1]
            with self.assertRaises(GameRuleError):
                CommanderEngine._open_initialized_game(self.db, state, None, "Review")
            self.assertTrue(all(not p.zones["hand"] for p in state.players.values()))

    def test_repair287_setup_Setup_reserve(self):
        pool = MatchPool("limited", ("Spell",) * 41, product_counts=(3, 3))
        match = DeckLoader(self.db).prepare_match(dict.fromkeys(
            (("A",), ("B",)), (pool, (range(40),))))
        self.assertEqual(match.reserve_owner("A", 40, legal_owner="B"), "A")
        decks = match.review_decks({"A": 40})
        self.assertEqual(decks["A"].entries[-1].board, "companion")
        self.assertEqual(len(decks["B"].entries), 40)
        for bad in ({"A": 39}, {"B": True}, {"C": 40}):
            with self.assertRaises(ValueError):
                match.review_decks(bad)

    def test_repair287_setup_Setup_registration(self):
        events = []
        self.db.cards["Spell"] = replace(self.db.cards["Spell"], layout="transform")
        options = dict(config=self.config, review_events=events,
                       represented={"A": (0,), "B": None})
        with self.assertRaises(ValueError):
            initial_review_state(self.db, self.decks, **options)
        self.assertFalse(events)
        options["represented"]["B"] = ()
        initial_review_state(self.db, self.decks, **options)
        self.assertEqual(events[0].references, ("A01",))

    def test_repair287_setup_Setup_draft(self):
        self.plain.entries.append(DeckEntry("Plan", board="sideboard"))
        plan = replace(self.db.cards["Lead"], name="Plan", oracle_id="plan", type_line="Conspiracy")
        options = dict(config=self.config, conspiracy_draft={"A": (0,), "B": ()}, review_events=[])
        self.db.cards["Plan"] = replace(plan, faces=({"type_line": "Scheme"},))
        with self.assertRaises(ValueError):
            initial_review_state(self.db, self.decks, **options)
        self.assertFalse(options["review_events"])
        self.db.cards["Plan"] = plan
        state = initial_review_state(self.db, self.decks, **options)
        card, = state.players["A"].zones["command"]
        self.assertEqual(state.cards[card].owner, "A")
        self.assertFalse(state.players["B"].zones["command"])

    def test_legality(self):
        loader = DeckLoader(self.db)
        for status in ("restricted", "banned", None, "legal"):
            self.db.cards["Spell"] = replace(self.db.cards["Spell"],
                                             legalities={"commander": status}, released_at=None)
            issues = loader.commander_legality_issues(self.plain)
            if status == "legal":
                self.assertEqual(issues, [])
            else:
                issue, = issues
                self.assertEqual(issue["legality"], status or "unknown")
                self.assertFalse(issue["confirmable"])

    def test_starter(self):
        from quorune.variant_setup import Card, CommandZone, Kind, power_play_controller

        zones = tuple(CommandZone(s, (), (Card(s, "Power Play", Kind.CONSPIRACY),), ())
                      for s in "AB")
        self.assertIsNone(power_play_controller(()))
        self.assertEqual(power_play_controller(zones[:1]), "A")
        with self.assertRaises(ValueError):
            power_play_controller(zones)
