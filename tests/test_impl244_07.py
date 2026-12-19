"""CR 119.7, 119.8, 701.12a and 701.12c. Direction is set by observed totals, never target order."""

import unittest
from itertools import permutations, product

from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.life_state import LifeChange
from quorune.rules.player_life_exchange import plan_life_redistribution, plan_player_life_exchange


class ExchangePreflightTests(unittest.TestCase):
    def test_reciprocal_locks_in_both_orders(self):
        lives = {"A": -2, "B": 7, "C": 36, "D": 12}
        for gain_a, gain_b, loss_a, loss_b in product((False, True), repeat=4):
            # D is locked in both directions but is never a participant.
            permissions = LifeGainPermissionSnapshot(
                tuple(p for p, denied in zip("ABD", (gain_a, gain_b, True), strict=True) if denied),
                tuple(p for p, denied in zip("ABD", (loss_a, loss_b, True), strict=True) if denied),
            )
            for first, second in (("A", "B"), ("B", "A")):
                with self.subTest(first=first, permissions=permissions):
                    result = plan_player_life_exchange(first, second, lives, permissions)
                    if gain_a or loss_b:
                        self.assertIsNone(result)
                    else:
                        expected = (LifeChange("A", 9), LifeChange("B", -9))
                        self.assertEqual(expected if first == "A" else expected[::-1], result)
        self.assertEqual({"A": -2, "B": 7, "C": 36, "D": 12}, lives)

    def test_redistribution_rejects_only_the_forbidden_assignment(self):
        lives = {"A": 6, "B": 12, "C": 18, "D": 12}
        # A gains 6, B gains 6, C loses 12, D remains unchanged.
        assignment = (("D", "D"), ("A", "B"), ("B", "C"), ("C", "A"))
        permissions = LifeGainPermissionSnapshot(("C", "D"), ("A", "B", "D"))
        self.assertEqual(
            (LifeChange("A", 6), LifeChange("B", 6), LifeChange("C", -12)),
            plan_life_redistribution(assignment, lives, permissions),
        )
        for denied in (LifeGainPermissionSnapshot(("B",)), LifeGainPermissionSnapshot((), ("C",))):
            with self.subTest(denied=denied):
                self.assertIsNone(plan_life_redistribution(assignment, lives, denied))
                # Equal totals can trade even with restrictions on either seat.
                self.assertEqual((), plan_life_redistribution((("B", "D"), ("D", "B")), lives, denied))

    def test_permutations_preserve_source_multiplicity_and_instruction_order(self):
        lives = {"A": 10, "B": 20, "C": 20, "D": 30}
        permissions = LifeGainPermissionSnapshot(("B",), ("C",))
        legal = []
        for sources in permutations("ABCD"):
            assignment = tuple(zip("ABCD", sources, strict=True))
            expected = {seat: lives[source] for seat, source in assignment}
            result = plan_life_redistribution(assignment, lives, permissions)
            with self.subTest(sources=sources):
                if expected["B"] > 20 or expected["C"] < 20:
                    self.assertIsNone(result)
                    continue
                legal.append(sources)
                self.assertIsNotNone(result)
                projected = lives.copy()
                for change in result:
                    self.assertNotEqual(0, change.amount)
                    projected[change.player] += change.amount
                self.assertEqual(expected, projected)
                self.assertEqual(result[::-1], plan_life_redistribution(assignment[::-1], lives, permissions))
        # Six give B the 30, six give C the 10, two do both.
        self.assertEqual(14, len(legal))

    def test_missing_and_reused_seats_are_not_a_permutation(self):
        lives = {"A": 9, "B": 12, "C": 12}
        permissions = LifeGainPermissionSnapshot()
        for assignment in (
            (("A", "D"), ("D", "A")),
            (("A", "B"), ("B", "B")),
            (("A", "B"), ("A", "C")),
            (("A", "B"), ("C", "A")),
            (),
        ):
            with self.subTest(assignment=assignment):
                self.assertIsNone(plan_life_redistribution(assignment, lives, permissions))
        self.assertIsNone(plan_player_life_exchange("B", "B", lives, permissions))
        self.assertIsNone(plan_player_life_exchange("", "B", {"": 4, "B": 4}, permissions))
        with self.assertRaises(ValueError):
            plan_player_life_exchange("A", "B", {"A": True, "B": 1}, permissions)
        with self.assertRaises(ValueError):
            permissions.allows_delta("A", False)
