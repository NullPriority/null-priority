import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.rules.die_roll_occurrence import (
    DieModifier, ModifierDecision, ModifierPlan, PlanarRoll, publish_roll_event,
)
from quorune.rules.night_shift_dice import PendingModifiers, roll_adjusted_game_die
from quorune.rules.random_selection import RandomMethodAgreement


class RollTests(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.host.state = SimpleNamespace(config=SimpleNamespace(seed=13), players=dict.fromkeys("ABCD"),
                                          turn_sequence=2)
        self.host._semantic_event_sources.return_value = ()
        self.item = SimpleNamespace(ref="s", controller="A", context={})

    def roll(self, **kwargs):
        with patch("quorune.rules.night_shift_dice.available_life_for_payment", return_value=0):
            return roll_adjusted_game_die(self.host, self.item, sides=6, instruction_pointer=1, **kwargs)

    def test_pair(self):
        agreement = RandomMethodAgreement(tuple("ABCD"), tuple(range(1, 7)), (1,) * 6)
        with patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=(6, 5, 2, 2)) as draw:
            with self.assertRaises(ValueError):
                self.roll(agreement=RandomMethodAgreement(("A",), agreement.outcomes, agreement.weights))
            with self.assertRaises(ValueError):
                self.roll(count=True)
            draw.assert_not_called()
            first = self.roll(count=2, adjustment=1, agreement=agreement)
            again = self.roll(count=2, adjustment=1, ordinal=2)
        self.assertEqual(first.samples, (6, 5))
        self.assertEqual(first.results, (7, 6))
        self.assertFalse(first.rolled_doubles)
        self.assertEqual(again.results, (3, 3))
        self.assertTrue(again.rolled_doubles)
        self.assertEqual([c.kwargs["instruction_key"] for c in draw.call_args_list],
                         ["s|1", "s|1|die:2", "s|1|roll:2", "s|1|roll:2|die:2"])

    def test_priority(self):
        pending = PendingModifiers(ModifierPlan(self.roll(), (
            DieModifier("mana", 0, 1, True, generic_mana=1),
            DieModifier("one", 0, None), DieModifier("two", 0, None),
        ), 13), 2)
        for actor, name in (("A", "mana"), ("B", "two")):
            with self.assertRaises(ValueError):
                pending.resume(self.host, self.item, 1, actor, ModifierDecision(name, True))
        for name in ("two", "one"):
            pending = pending.resume(self.host, self.item, 1, "A", ModifierDecision(name, True))
        with self.assertRaises(ValueError):
            pending.resume(self.host, self.item, 1, "A", ModifierDecision("mana", True))
        self.assertEqual(pending.resume(self.host, self.item, 1, "A", ModifierDecision("mana", False))
                         .plan.finish(), pending.plan.occurrence)

    def test_symbol(self):
        publish_roll_event(self.host, PlanarRoll("B", "chaos"))
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})
        self.host._log.assert_not_called()
