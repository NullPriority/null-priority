from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.team import TeamLedger


class MarkerTests(TestCase):
    def test_departed_ring(self):
        seats = tuple("abcdefghij")
        spec = VariantSpec.resolve(Variant.GRAND_MELEE, seats)
        self.assertEqual((spec.attack, spec.radius, spec.deploy), (Attack.LEFT, 1, False))
        turns = spec.melee_turns("a").depart(("j",))
        self.assertEqual(turns.holders, ("a", "e"))
        self.assertEqual(turns.defenders(1), ("b",))
        waiting = turns.end(1)
        self.assertEqual(waiting.holders, ("b", "e"))
        for snapshot in (turns, waiting):
            first, second = snapshot.markers
            forged = replace(snapshot, markers=(replace(first, holder="c"), second))
            with self.assertRaises(ValueError):
                forged.grant_extra("d")
            with self.assertRaises(ValueError):
                forged.end(2)
        moved = waiting.depart(("b",))
        self.assertEqual(moved.holders, ("c", "e"))
        self.assertEqual(turns.holders, ("a", "e"))

    def test_delayed_extra(self):
        turns = VariantSpec.resolve(Variant.GRAND_MELEE, tuple("abcdefghi")).melee_turns("a")
        waiting = turns.depart(("b",)).grant_extra("a").end(1)
        self.assertTrue(waiting.markers[0].waiting_extra)
        self.assertEqual(waiting.end(2).defenders(1), ("c",))
        first, second = waiting.markers
        with self.assertRaises(ValueError):
            replace(waiting, markers=(replace(first, normal_due=True), second)).depart(("i",))

    def test_repair286_scheme_MarkerTests_registration(self):
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, tuple("azby"), teams=tuple("XYYX"))
        config = SimpleNamespace(multiplayer=spec)
        players = dict.fromkeys("abzy")
        registered = TeamLedger.from_config(config, players)
        self.assertEqual(registered.alliances, (("y", "a"), ("z", "b")))
        self.assertEqual(registered, TeamLedger.read(SimpleNamespace(config=config, players=players)))
        with self.assertRaises(ValueError):
            TeamLedger.from_config(config, dict.fromkeys("abzx"))
