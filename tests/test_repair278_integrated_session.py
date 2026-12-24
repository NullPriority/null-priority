import unittest
from unittest.mock import patch

from quorune import CardDatabase, CommanderSession, GameConfig
from quorune.commander import commander_damage_losers
from quorune.commander_cast_counts import command_zone_tax, record_commander_cast
from quorune.deck import DeckDefinition, DeckEntry, MatchPool
from quorune.draft import CommanderBuild
from quorune.rules.variant_setup import prepare_draft
from quorune.session import SemanticRegistry
from quorune.variant_setup import Card, Kind, Profile
from tests.common import DB_PATH
from tests import test_repair278_host as fixtures


class Integrated(unittest.TestCase):
    def test_repair278_integrated_session_Integrated_match(self):
        db = CardDatabase(DB_PATH)
        self.addCleanup(db.close)
        groups = {(s,): (MatchPool("constructed", ("Forest",) * 60), (range(60),)) for s in "AB"}
        mods = {"A": -2, "B": 2}
        cards = {s: Card(s, s, Kind.VANGUARD, True, hand_modifier=n, life_modifier=n)
                 for s, n in mods.items()}
        config = GameConfig(format_name="vanguard", seed=4, vanguard_modifiers=mods)
        events = []

        def start(values):
            return CommanderSession.create_private_match(
                db, groups, config=config, vanguard_cards=values, review_events=events)

        for bad in (None, {}, {"A": cards["A"]}):
            with self.assertRaises(ValueError):
                start(bad)
        with patch.object(CommanderSession, "_from_opening", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                start(cards)
        self.assertEqual(events, [])
        game = start(cards)
        self.assertEqual([(e.rule, e.seat) for e in events],
                         [("103.2a", s) for s in game.state.turn_order])
        for seat, n in mods.items():
            player = game.state.players[seat]
            self.assertEqual((player.life, len(player.zones["hand"])), (20 + n, 7 + n))
        start(cards)
        self.assertEqual(events[:2], events[2:])

    def setUp(self):
        fixtures.Host.setUp(self)

    @patch("quorune.session._compile_session_rules", return_value=SemanticRegistry())
    def test_repair278_integrated_session_Integrated_brawl(self, compile_rules):
        self.db.brawl_deck()
        for seats, life in (("AB", 25), ("ABC", 30)):
            decks = dict.fromkeys(seats, self.db.deck)
            with self.assertRaises(ValueError):
                CommanderSession.create_private_brawl(
                    self.db, decks, config=GameConfig(format_name="brawl", semantic_policy="trusted_only"))
            events = []
            game = CommanderSession.create_private_brawl(
                self.db, decks, config=GameConfig(format_name="brawl", seed=4), review_events=events)
            self.assertEqual([p.life for p in game.state.players.values()], [life] * len(seats))
            self.assertEqual([e.rule for e in events], ["103.2a"] * len(seats) + ["103.2c"] * len(seats))

    @patch("quorune.session._compile_session_rules", return_value=SemanticRegistry())
    def test_repair278_integrated_session_Integrated_draft(self, compile_rules):
        seats = fixtures.SEATS
        draft = fixtures.finish(prepare_draft(self.db, Profile.COMMANDER, seats, self.rounds, seed=9))
        builds = tuple(CommanderBuild(s, DeckDefinition(s, [
            DeckEntry("Lead", board="commander"), DeckEntry("Wastes", 59),
        ], []), basics=("wastes",) * 59) for s in seats)
        game = CommanderSession.create_private_commander_draft(
            self.db, draft, builds, sealed_rounds=self.rounds)
        engine = game.engine
        actor, target = seats[:2]

        def leader():
            return engine.state.cards[engine.state.players[actor].zones["command"][0]]

        with self.assertRaisesRegex(RuntimeError, "abort"):
            with engine.transaction():
                for n in (2, 4):
                    record_commander_cast(engine.state, actor, leader())
                    self.assertEqual(command_zone_tax(engine.state, actor, leader()), n)
                damage = engine.state.players[target].commander_damage_received
                damage[leader().commander_designation_id] = 20
                self.assertNotIn(target, commander_damage_losers(engine.state))
                damage[leader().commander_designation_id] += 1
                self.assertIn(target, commander_damage_losers(engine.state))
                raise RuntimeError("abort")
        self.assertEqual(command_zone_tax(engine.state, actor, leader()), 0)
        self.assertFalse(engine.state.players[target].commander_damage_received)
