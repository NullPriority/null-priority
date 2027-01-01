"""Draw-step tests use the same seven cards with different rules."""
from fractions import Fraction
import unittest

from openings import evaluate, hit_probability, project


def hand(seats=2, first=True, action="Keep"):
    return dict(index=0, actor=0, seats=seats, first=first, lands=1, remaining=92, action=action)


class OpeningReview(unittest.TestCase):
    def test_two_and_four_seats_price_the_same_seven_differently(self):
        duel, = evaluate([hand()], [36])
        pod, = evaluate([hand(seats=4)], [36])
        second, = evaluate([hand(first=False)], [36])
        self.assertFalse(duel["next_redraw_free"])
        self.assertTrue(pod["next_redraw_free"])
        self.assertAlmostEqual(duel["land_by_turn_2"], 35 / 92, places=5)
        self.assertAlmostEqual(pod["land_by_turn_2"], 1 - 57 * 56 / (92 * 91), places=5)
        self.assertEqual(second["land_by_turn_2"], pod["land_by_turn_2"])
        custom, = evaluate([hand()], [36], free=1, first_draws=True)
        self.assertEqual(custom["land_by_turn_2"], pod["land_by_turn_2"])
        self.assertTrue(custom["next_redraw_free"])

    def test_first_multiplayer_redraw_is_free_then_one_card_is_due(self):
        choices = [hand(4, action="Mulligan"), hand(4, action="Mulligan"), hand(4)]
        rows = list(evaluate(choices, [36]))
        self.assertEqual([r["bottom_if_kept"] for r in rows], [0, 0, 1])
        self.assertEqual([r["next_redraw_free"] for r in rows], [True, False, False])
        with self.assertRaisesRegex(ValueError, "after keep"):
            list(evaluate([hand(), hand()], [36]))

    def test_impossible_or_certain_draws(self):
        self.assertEqual(hit_probability(92, 35, 0, 2, True), 0)
        self.assertEqual(hit_probability(92, 0, 3, 3, True), 1)
        self.assertEqual(hit_probability(10, 4, 0, 2, False), Fraction(6, 45))
        with self.assertRaises(ValueError):
            hit_probability(92, 93, 0, 2, False)

    def test_an_opponents_hand_is_never_an_input(self):
        record = dict(actor=0, chosen_index=0, offer_kinds=["Keep", "Mulligan"],
                      review=dict(position=dict(players=[dict(seat=1, hand=[{}])])))
        with self.assertRaisesRegex(ValueError, "foreign hand"):
            project({}, record)
