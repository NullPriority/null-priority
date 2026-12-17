import unittest
from types import SimpleNamespace

from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets
from quorune.rules.variant_spec import Attack, Variant, VariantSpec


class AttackLimits(unittest.TestCase):
    seats = tuple("abcdef")

    def host(self, variant=Variant.FREE_FOR_ALL, **options):
        spec = VariantSpec.resolve(variant, self.seats, **options)
        state = SimpleNamespace(
            config=SimpleNamespace(multiplayer=spec), cards={}, continuous_effects=(),
            players={s: SimpleNamespace(in_game=True) for s in self.seats},
            influence_snapshot=spec.turn_start(self.seats).influence,
        )
        return SimpleNamespace(state=state, active_seats=self.seats)

    def targets(self, host):
        return attack_declaration_targets(
            host, "a",
            [{"id": "wb", "controller": "b"}, {"id": "wd", "controller": "d"}],
            [{"id": "bf", "controller": "d", "protector": "f"},
             {"id": "bd", "controller": "b", "protector": "d"}],
        )

    def test_multiple_and_direction(self):
        host = self.host()
        self.assertEqual(self.targets(host), ["b", "c", "d", "e", "f", "wb", "wd", "bf", "bd"])
        host.state.config.multiplayer = self.host(attack=Attack.RIGHT).state.config.multiplayer
        self.assertEqual(self.targets(host), ["f", "bf"])

    def test_frozen_reach(self):
        host = self.host(radius=1)
        self.assertEqual(self.targets(host), ["b", "f", "wb", "bf"])
        host.active_seats = tuple("acde")
        self.assertEqual(self.targets(host), [])
        host.state.influence_snapshot = None
        with self.assertRaises(ValueError):
            self.targets(host)

    def test_alternating(self):
        host = self.host(Variant.ALTERNATING_TEAMS, teams=tuple("xyxyxy"), radius=None)
        self.assertEqual(self.targets(host), ["b", "f", "wb", "bf"])
        host.active_seats = tuple("edca")
        self.assertEqual(self.targets(host), [])
        host.active_seats = tuple("eda")
        self.assertEqual(self.targets(host), ["d", "wd", "bd"])

    def test_melee(self):
        host = self.host(Variant.GRAND_MELEE)
        self.assertEqual(self.targets(host), ["b", "wb"])
        host.state.config.multiplayer = None
        self.assertEqual(self.targets(host), ["b", "wb"])
        host.active_seats = tuple("acdef")
        self.assertEqual(self.targets(host), [])
