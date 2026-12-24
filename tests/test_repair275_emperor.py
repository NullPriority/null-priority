import unittest
from types import SimpleNamespace

from quorune.rules.influence import emperor_layout
from quorune.rules.influence_snapshot import (
    InfluenceError, InfluenceSnapshot, decode_options, encode_options, influence_snapshot,
)
from quorune.rules.variant_spec import Variant, VariantSpec


class EmperorTests(unittest.TestCase):
    def test_repair275_emperor_EmperorTests_seating(self):
        seats = tuple("abcdef")
        standard = emperor_layout(seats, tuple("AAABBB"))
        self.assertEqual(standard.emperors, ("b", "e"))
        self.assertEqual(standard.radii, (1, 2, 1, 1, 2, 1))
        self.assertEqual(emperor_layout(tuple("cdefab"), tuple("ABBBAA")).emperors, ("e", "b"))
        for teams in ("AAA", "AAAABBB", "AAABAB", "AAAABBBB", "AAAAABBBB"):
            with self.subTest(teams=teams), self.assertRaises(ValueError):
                emperor_layout(tuple("abcdefghi"[:len(teams)]), tuple(teams))

    def test_preset(self):
        seats = tuple("abcdef")
        spec = VariantSpec.resolve(Variant.EMPEROR, seats, teams=tuple("AAABBB"))
        self.assertTrue(spec.deploy)
        self.assertEqual(spec.starting_candidates, ("b", "e"))
        self.assertEqual(decode_options(encode_options(spec)), spec)
        roster = spec.turn_start(seats)
        self.assertEqual(roster.attack_seats("a"), ("f",))
        self.assertEqual(roster.attack_seats("b"), ())
        self.assertTrue(roster.influence.reaches("b", "d"))
        self.assertFalse(roster.influence.reaches("b", "e"))
        self.assertFalse(roster.influence.reaches("a", "e"))
        for override in (dict(radii=[3]*6), dict(deploy=False)):
            with self.assertRaises(ValueError):
                decode_options(dict(encode_options(spec), **override))

    def test_extension(self):
        seats = tuple("abcdefghijklmno")
        spec = VariantSpec.resolve(Variant.EMPEROR, seats, teams=tuple("AAAAABBBBBCCCCC"))
        self.assertEqual(spec.radii, (1, 2, 3, 2, 1)*3)
        self.assertEqual(spec.turn_start(seats[1:]).influence.radii, spec.radii[1:])
        self.assertFalse(spec.turn_start(seats).influence.reaches("c", "h"))

    def test_scope_integrity(self):
        seats = tuple("abcdef")
        spec = VariantSpec.resolve(Variant.EMPEROR, seats, teams=tuple("AAABBB"))
        state = SimpleNamespace(config=SimpleNamespace(multiplayer=spec, format_name="emperor"),
                                active_seats=lambda: seats,
                                influence_snapshot=spec.turn_start(seats).influence)
        self.assertEqual(influence_snapshot(state).scope("b"), tuple("abcdf"))
        for stale in (spec.turn_start(seats[:-1]).influence,
                      InfluenceSnapshot(seats, spec.radii, planechase=True)):
            state.influence_snapshot = stale
            with self.assertRaises(InfluenceError):
                influence_snapshot(state)
            self.assertIs(state.influence_snapshot, stale)

    def test_world(self):
        from quorune.state_based_actions import PermanentSnapshot, evaluate_state_based_actions

        ring = InfluenceSnapshot(tuple("abcdef"), (1, 2, 1, 1, 2, 1))
        def verdict(order):
            rows = [PermanentSnapshot(k, controller=k, world=True, world_timestamp=n)
                    for k, n in order]
            return evaluate_state_based_actions(permanents=rows, objects=(), influence=ring).world_rule

        self.assertEqual(verdict([("b", 1), ("d", 2)]), ("b",))
        self.assertEqual(verdict([("d", 2), ("b", 1)]), ("b",))
        self.assertEqual(verdict([("d", 1), ("b", 2)]), ())
        self.assertEqual(verdict([("a", 1), ("d", 2)]), ())
        self.assertEqual(verdict([("a", 1), ("b", 1)]), ("a", "b"))

    def test_attachments(self):
        from quorune.attachments import player_attachment_target_id
        from quorune.state_based_actions import PermanentSnapshot, evaluate_state_based_actions

        ring = InfluenceSnapshot(tuple("abcdef"), (1, 2, 1, 1, 2, 1))
        def attached(key, kind, target):
            return PermanentSnapshot(key, controller="a", subtypes=frozenset({kind}),
                                     attached_to=target, attachment_legal=True)

        rows = [PermanentSnapshot("far", controller="d"), PermanentSnapshot("near", controller="b"),
                attached("aura", "aura", "far"), attached("good", "aura", "near"),
                attached("curse", "aura", player_attachment_target_id("d")),
                attached("gear", "equipment", "far"), attached("fort", "fortification", "far"),
                attached("local", "equipment", "near")]
        result = evaluate_state_based_actions(permanents=rows, objects=(), influence=ring)
        self.assertEqual(result.put_in_graveyard, ("aura", "curse"))
        self.assertEqual(result.detach, ("fort", "gear"))
        self.assertTrue(all(row.attachment_legal for row in rows[2:]))
