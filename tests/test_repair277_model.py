import unittest

from quorune.rules.variant_spec import Attack, MeleeTurns, Variant, VariantSpec


class MarkerTests(unittest.TestCase):
    seats = tuple("abcdefghijkl")

    def opening(self, n=12):
        spec = VariantSpec.resolve(Variant.GRAND_MELEE, self.seats[:n])
        return MeleeTurns.open(spec.turn_start(spec.seats), "a")

    def test_repair277_model_MarkerTests_options(self):
        spec = self.opening(10).opening.spec
        self.assertEqual(spec.groups, ())
        self.assertEqual(self.opening(8).defenders(1), ("b",))
        self.assertFalse(self.opening().opening.influence.reaches("a", "c"))
        for options in (dict(attack=Attack.RIGHT), dict(attack=Attack.MULTIPLE),
                        dict(deploy=True), dict(radius=2)):
            with self.assertRaises(ValueError):
                VariantSpec.resolve(Variant.GRAND_MELEE, self.seats, **options)
        with self.assertRaises(AttributeError):
            spec.radius = 2

    def test_distribution(self):
        self.assertEqual(self.opening().holders, ("a", "e", "i"))
        self.assertEqual(self.opening(11).holders, ("a", "e"))
        def deal(seed):
            spec = VariantSpec.randomized(Variant.GRAND_MELEE, self.seats,
                                          starter="e", seed=seed)
            return MeleeTurns.open(spec.turn_start(spec.seats), "e")
        self.assertEqual(deal(1), deal(1))
        self.assertNotEqual(deal(1).live, deal(2).live)
        self.assertEqual(deal(1).holders, deal(1).live[::4])
        with self.assertRaises(ValueError):
            self.opening(3)

    def test_repair277_model_MarkerTests_transfer(self):
        start = self.opening(11)
        wait = start.end(1)
        self.assertIsNone(wait.markers[0].turn)
        self.assertIs(start.markers[1], wait.markers[1])
        with self.assertRaises(ValueError):
            wait.end(1)
        self.assertEqual(wait.end(2).defenders(1), ("c",))
        self.assertEqual(wait.depart(("b",)).holders, ("c", "e"))
        gone = start.depart(("a",))
        self.assertEqual(gone.holders, ("a", "e"))
        self.assertEqual(gone.end(1).holders, ("b", "e"))
        self.assertEqual(start.holders, ("a", "e"))

    def test_departures(self):
        start = self.opening()
        first = start.depart(("b",))
        self.assertEqual(first.defenders(1), ())
        self.assertEqual(first.depart(("c",)).end(1).holders, ("e", "i"))
        self.assertEqual(start.depart(("f", "b")), start.depart(("b", "f")))
        self.assertEqual(start.depart(("f", "b")).markers[0].removals, 1)
        self.assertEqual(start.end(1).depart(("c",)).holders, ("e", "i"))
        cascade = start.depart(tuple("bcdfg")).end(1)
        self.assertEqual(cascade.markers[-1].removals, 1)
        self.assertEqual(cascade.end(3).holders, ("e",))
        with self.assertRaises(ValueError):
            first.depart(("b",))

    def test_neighbors(self):
        state = self.opening(11).depart(("c",))
        self.assertFalse(state.markers[0].turn.influence.reaches("b", "d"))
        self.assertEqual(state.end(1).end(2).end(2).defenders(1), ("d",))

    def test_giant_guard(self):
        from quorune.model import GameConfig

        for sides in (("abc", "def"), ("ab", "cdef")):
            with self.assertRaises(ValueError):
                GameConfig(format_name="two_headed_giant",
                           giant_teams={s: side for side in sides for s in side},
                           giant_order=tuple(tuple(side) for side in sides))

        from quorune.team import GiantLimits, TeamLedger

        for size in (2, 3, 4):
            teams = (self.seats[:size], self.seats[size:2 * size])
            limits = GiantLimits.for_sides(teams)
            self.assertEqual(limits.starting_life, 15 * size)
            self.assertEqual(limits.poison_to_lose, 5 * (size + 1))
            if size == 2:
                self.assertEqual(TeamLedger(teams).poison_threshold(GameConfig()), 15)
        with self.assertRaises(ValueError):
            GiantLimits.for_sides((("a", "b"), ("c", "d", "e")))
