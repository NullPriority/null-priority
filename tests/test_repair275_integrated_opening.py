import unittest

from quorune import CardDatabase, CommanderSession, GameConfig
from quorune.counter_state import CounterChange, commit_counter_changes, plan_counter_changes, player_counter_snapshot
from quorune.deck import MatchPool
from quorune.life_state import LifeChange, commit_life_changes, plan_life_changes
from quorune.team import TeamLedger
from tests.common import DB_PATH


class PrivateOpening(unittest.TestCase):
    def setUp(self):
        self.db = CardDatabase(DB_PATH)
        self.addCleanup(self.db.close)
        self.groups = {
            pair: (MatchPool("giant", ("Forest",) * 82, product_counts=(3, 3)),
                   (range(40), range(40, 80))) for pair in (("A", "B"), ("C", "D"))
        }

    def start(self, labels="xxyy", **options):
        config = GameConfig(seed=41, format_name="two_headed_giant",
                            giant_teams=dict(zip("ABCD", labels)), **options)
        return CommanderSession.create_private_match(self.db, self.groups, config=config)

    def test_roster(self):
        for labels in ("xxxy", "xyxy", "xxx"):
            with self.assertRaises(ValueError):
                self.start(labels)
        with self.assertRaises(ValueError):
            self.start(semantic_policy="trusted_only")
        game = self.start()
        self.assertEqual((("A", "B"), ("C", "D")), TeamLedger.read(game.state).pairs)
        for player in game.state.players.values():
            self.assertEqual((7, 33), tuple(len(player.zones[z]) for z in ("hand", "library")))
        with self.assertRaises(ValueError):
            CommanderSession.create(self.db, game.match_setup.decks, config=game.state.config)
        with self.assertRaises(ValueError):
            CommanderSession.create_private_match(self.db, self.groups, config=game.state.config, previous=game)

    def test_repair275_integrated_opening_PrivateOpening_life(self):
        engine = self.start().engine
        def totals():
            return [engine.state.players[s].life for s in "ABCD"]
        self.assertEqual([30] * 4, totals())
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with engine.transaction():
                commit_life_changes(engine, plan_life_changes(engine, (LifeChange("B", -3),)))
                self.assertEqual([27, 27, 30, 30], totals())
                raise RuntimeError("abort")
        self.assertEqual([30] * 4, totals())

    def test_poison(self):
        engine = self.start().engine
        players = engine.state.players
        def update(*changes):
            return commit_counter_changes(engine, plan_counter_changes(engine, changes))
        steps = update(*(CounterChange("player", seat, "poison", 1) for seat in "AB"))
        self.assertEqual([("A", 1), ("B", 2)], [(s.subject_id, s.after) for s in steps])
        update(CounterChange("player", "A", "energy", 3), CounterChange("player", "B", "poison", -1))
        self.assertEqual({"energy": 3, "poison": 1}, player_counter_snapshot(players["A"]))
        self.assertEqual({"poison": 1}, player_counter_snapshot(players["B"]))
        self.assertEqual([1, 1, 0, 0], [players[s].poison for s in "ABCD"])
        update(CounterChange("player", "A", "poison", -1))
        self.assertEqual({"energy": 3}, player_counter_snapshot(players["A"]))
        self.assertEqual({}, player_counter_snapshot(players["B"]))
        self.assertFalse(any(players[s].poison for s in "ABCD"))

    def test_private_exile(self):
        from quorune.rules.poison_private_exile import poisoned_top_changes

        engine = self.start().engine
        players = engine.state.players
        changes = tuple(CounterChange("player", seat, "poison", 3) for seat in "AC")
        commit_counter_changes(engine, plan_counter_changes(engine, changes))
        expected = tuple((players[s].zones["library"][-1], "exile")
                         for s in engine.apnap_order() if s in ("C", "D"))
        self.assertEqual(2, len(expected))
        self.assertEqual(expected, poisoned_top_changes(engine, "A"))
        loss = CounterChange("player", "D", "poison", -3)
        commit_counter_changes(engine, plan_counter_changes(engine, (loss,)))
        self.assertEqual((), poisoned_top_changes(engine, "A"))
        players["C"].poison = 3
        with self.assertRaises(ValueError):
            poisoned_top_changes(engine, "A")
