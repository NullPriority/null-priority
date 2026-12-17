import unittest
from dataclasses import replace

from quorune.deck import MatchPool
from quorune.model import GameConfig
from quorune.session import CommanderSession
from tests import test_closure273_join_decks as decks


class Registration(unittest.TestCase):
    setUp = decks.Boards.setUp

    def test_repair275_integrated_match_Registration_constructed(self):
        pool = MatchPool("constructed", ("B",) * 112 + ("A",) * 4)
        groups = {(s,): (pool, (range(101),)) for s in "AB"}
        start = self.loader.prepare_match(groups)
        self.assertEqual(start.decks["A"].total_cards(), 101)
        self.assertEqual(len(start.boards[0].sides[0]), 15)
        for cards, n in ((pool.cards, 59), (pool.cards + ("B",), 101),
                         (("Alias",) + pool.cards[1:], 101)):
            with self.assertRaises(ValueError):
                self.loader.prepare_match({**groups, ("B",): (replace(pool, cards=cards), (range(n),))})
        changed = {**groups, ("A",): (pool, (range(15, 116),))}
        with self.assertRaises(ValueError):
            self.loader.prepare_match(changed, previous=start, tournament=lambda *_: False)
        next_game = self.loader.prepare_match(changed, previous=start, tournament=lambda *_: True)
        self.assertEqual(next_game.boards[0].sides, (tuple(range(15)),))
        self.assertEqual(self.loader.prepare_match(groups, previous=next_game), start)

    def test_repair275_integrated_match_Registration_limited(self):
        pool = MatchPool("limited", ("A",) * 40 + ("B",), product_counts=(3, 3), added_basics=(40,))
        groups = {(s,): (pool, (range(40),)) for s in "AB"}
        start = self.loader.prepare_match(groups)
        self.assertEqual(start.boards[1].sides, ((40,),))
        for bad, n in ((pool, 39), (replace(pool, product_counts=(4, 4)), 40),
                       (replace(pool, added_basics=(39,)), 40)):
            with self.assertRaises(ValueError):
                self.loader.prepare_match({**groups, ("B",): (bad, (range(n),))})
        with self.assertRaises(ValueError):
            self.loader.prepare_match({**groups, ("A",): (replace(pool, cards=("B",) * 41),
                                                          (range(40),))}, previous=start)

    def test_repair275_integrated_match_Registration_teams(self):
        giant = MatchPool("giant", ("A",) * 82, product_counts=(3, 3))
        team = replace(giant, profile="team", owners=(0, 1) * 41)
        for pool in (giant, team):
            groups = {pair: (pool, (range(0, 80, 2), range(1, 80, 2)))
                      for pair in (("A", "B"), ("C", "D"))}
            start = self.loader.prepare_match(groups)
            expected = ((80, 81),) if pool is giant else ((80,), (81,))
            self.assertEqual(start.boards[0].sides, expected)
            groups[("A", "B")] = (pool, ((*range(2, 80, 2), 81), range(1, 80, 2)))
            if pool is giant:
                updated = self.loader.prepare_match(groups, previous=start)
                self.assertEqual(updated.boards[0].sides, ((0, 80),))
            else:
                with self.assertRaises(ValueError):
                    self.loader.prepare_match(groups, previous=start)


class Table(unittest.TestCase):
    def test_public_markers(self):
        from tests.test_attached_static_characteristics import AttachedQuotedAbilityRuntimeTests

        class Harness(AttachedQuotedAbilityRuntimeTests):
            pass

        Harness.setUpClass()
        self.addCleanup(Harness.tearDownClass)
        db = Harness.db
        pool = MatchPool("constructed", ("Forest",) * 61)
        groups = {(s,): (pool, (range(60),)) for s in "AB"}
        config = GameConfig(format_name="ordinary", seed=27503, starting_life=20)
        create = CommanderSession.create_private_match
        game = create(db, groups, config=config)
        with self.assertRaises(ValueError):
            create(db, groups, config=config, previous=game)
        with self.assertRaises(ValueError):
            create(db, groups, config=GameConfig())
        players = game.state.players
        libraries = [set(players[s].zones["library"]) for s in "AB"]
        self.assertTrue(all(libraries))
        self.assertTrue(libraries[0].isdisjoint(libraries[1]))
        refs = game.engine.create_token("A", name="Twin", characteristics={
            "type_line": "Token Creature", "power": "2", "toughness": "2", "keywords": [],
        }, quantity=2)
        self.assertEqual(len(set(refs)), 2)
        for index, ref in enumerate(refs, 1):
            game.engine._resolve_object("A", ref, zones={"battlefield"}).counters["+1/+1"] = index
        for principal in ("pilot:A", "pilot:B", "spectator"):
            visible = game.packet(principal, full=True)["state"]["players"]
            self.assertEqual([visible[s]["life"] for s in "AB"], [players[s].life for s in "AB"])
            markers = {row["id"]: row["ctr"] for row in visible["A"]["bf"] if row["id"] in refs}
            self.assertEqual(markers, {refs[0]: {"+1/+1": 1}, refs[1]: {"+1/+1": 2}})
