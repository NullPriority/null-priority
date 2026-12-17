from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from quorune.rules.influence import ChoiceKind, InfluenceChoice, influence_at_turn_start
from quorune.rules.influence_snapshot import InfluenceError, influence_snapshot, in_scope
from quorune.rules.variant_spec import Attack, Variant, VariantSpec


class Distance(TestCase):
    seats = tuple("ABCDEF")
    radii = (1, 0, 2, 1, 1, 1)

    def test_turn(self):
        values = dict(zip(self.seats, self.radii))
        for i in range(6):
            order = self.seats[i:] + self.seats[:i]
            ring = influence_at_turn_start(order, 1, radii=values)
            self.assertEqual(ring.scope("A"), tuple(s for s in order if s in "ABF"))
            self.assertEqual(ring.scope("B"), ("B",))
            self.assertTrue(ring.reaches("C", "A"))
            self.assertFalse(ring.reaches("A", "C"))
        for bad in ({"A": 1}, dict(values, X=2), dict(values, C=True), dict(values, F=-1)):
            with self.assertRaises(InfluenceError):
                influence_at_turn_start(self.seats, 1, radii=bad)

    def test_departure(self):
        spec = replace(VariantSpec.resolve(Variant.FREE_FOR_ALL, self.seats, radius=1),
                       radii=self.radii)
        before = spec.turn_start(self.seats).influence
        state = SimpleNamespace(config=SimpleNamespace(multiplayer=spec), influence_snapshot=before)
        live = tuple("ACDEF")
        self.assertEqual(influence_snapshot(state).participants("A", live), ("A", "F"))
        after = spec.turn_start(live).influence
        self.assertEqual(after.radii, (1, 2, 1, 1, 1))
        self.assertEqual(after.scope("A"), ("A", "C", "F"))
        for stale in (None, replace(before, radii=(2,) * 6),
                      replace(before, seats=self.seats[::-1]), replace(before, grand_melee=True)):
            state.influence_snapshot = stale
            with self.assertRaises(InfluenceError):
                influence_snapshot(state)
            self.assertIs(state.influence_snapshot, stale)
        self.assertEqual(before, spec.turn_start(self.seats).influence)

    def test_protection(self):
        ring = influence_at_turn_start(self.seats, 1)
        obj = SimpleNamespace(controller="D", battle_protector="B", types=("battle",))
        choice = InfluenceChoice("A", "A", ChoiceKind.OBJECT)
        self.assertTrue(choice.authorize(ring, obj))
        obj.types = ("creature",)
        self.assertFalse(in_scope(obj, ring.scope("A")))
        self.assertFalse(choice.authorize(ring, obj))

    def test_directions(self):
        for direction, adjacent in ((Attack.LEFT, "B"), (Attack.RIGHT, "F")):
            spec = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, self.seats,
                                       teams=tuple("xyxyxy"), attack=direction)
            self.assertEqual(spec.turn_start(self.seats).attack_seats("A"), (adjacent,))
            live = tuple(s for s in self.seats if s != adjacent)
            self.assertEqual(spec.turn_start(live).attack_seats("A"), ())

    def test_scalar(self):
        state = SimpleNamespace(config=SimpleNamespace(range_of_influence=1),
                                influence_snapshot=influence_at_turn_start(self.seats, 1))
        self.assertEqual(influence_snapshot(state).scope("A"), tuple("ABF"))
        for bad in (True, -1, 2):
            state.config.range_of_influence = bad
            with self.assertRaises(InfluenceError):
                influence_snapshot(state)

    def test_damage_rejects_widened_ring(self):
        from tests.test_influence_effects import Host, SEATS, MASS, damage, FixedDamageSetError

        host = Host()
        spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, SEATS, radius=1)
        host.state.config = SimpleNamespace(multiplayer=spec)
        host.state.players = {s: SimpleNamespace(in_game=True) for s in SEATS}
        host.state.influence_snapshot = spec.turn_start(SEATS).influence
        batch = damage.snapshot_fixed_damage_set(host, actor="A", spec=MASS)
        self.assertEqual({r.controller for r in batch.recipients}, set("ABE"))
        host.state.influence_snapshot = influence_at_turn_start(SEATS, 2)
        with self.assertRaises(FixedDamageSetError):
            damage.snapshot_fixed_damage_set(host, actor="A", spec=MASS)
        self.assertEqual(host.logs, [])
