import unittest
from tests.test_closure273_20_storage import stored_finish
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_stored_dice as fixtures
from quorune.rules import retained_die_roll as retained
from quorune.rules.night_shift_dice import roll_adjusted_game_die
from quorune.rules.random_selection import CoinDecision, RandomMethodAgreement, RollPlan, bind_coin_receipt
from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution


class DiceTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StoredDiceTests()
        self.f.setUp()
        self.f.command("S1")
        self.host = self.f.host
        self.item = self.host.state.stack[-1]
        self.host._dispatch_semantic_event = Mock()

    def test_coin(self):
        method = RandomMethodAgreement(tuple("ABCD"), ("heads", "tails"), (1, 1))
        sampler = Mock(return_value=False)

        def bind(winner, initial):
            decision = CoinDecision("S1", "B", "B", "heads", method, forced_winner=winner)
            return bind_coin_receipt(self.host, self.item, "flip", sampler=sampler,
                                     first_step=initial, decision=decision)

        self.assertIsNone(bind("C", True).flipper_won)
        with self.assertRaises(ValueError):
            bind("B", False)
        sampler.assert_called_once()
        self.assertEqual(bind("C", False).winner, "C")
        self.assertEqual(len(self.f.events), 1)

    def test_repair278_dice_DiceTests_boundary(self):
        @retained.with_retained_die_choice
        def bind(host, item, effect, *, instruction_pointer):
            return roll_adjusted_game_die(host, item, instruction_pointer=instruction_pointer,
                                          sides=6, count=2, adjustment=1, ordinal=2)

        with (patch.object(retained, "_active_dice_sources", return_value=(2, ())),
              patch("quorune.rules.night_shift_dice._available_adjustments", return_value=()),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", side_effect=[2, 6, 2, 2] * 4)):
            offer = bind(self.host, self.item, {}, instruction_pointer=4)
            self.assertEqual(offer["player"], "B")
            branch = offer["then_by_choice"]["die:1"][0]
            again = bind(self.host, self.item, branch)
            self.assertEqual(set(again["then_by_choice"]), {"die:3", "die:4"})
            branch = again["then_by_choice"]["die:3"][0]
            bad = {retained.SELECTION_FIELD: dict(branch[retained.SELECTION_FIELD], ignored=[0, 1])}
            with self.assertRaises(ValueError):
                bind(self.host, self.item, bad)
            self.assertFalse(self.f.events)
            roll = bind(self.host, self.item, branch)
            self.assertEqual(roll.retained_natural_results, (6, 2))
            self.assertEqual(roll.results, (7, 3))
            self.assertEqual(roll.instruction_key, "S1|4|roll:2")
            self.assertFalse(roll.rolled_doubles)

    def test_repair278_dice_DiceTests_batch(self):
        roll = RollPlan(1, 2, 3).publish_occurrence(
            self.host, controller="B", stack_ref="S1", instruction_pointer=2)
        self.assertTrue(roll.rolled_doubles)
        self.assertEqual(roll.results, (4, 4))
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})

    def test_linked(self):
        effect = dict(op="store_dice", ability_pair="private-pair", kinds=[6, 8, 6])
        prepare_source_bound_resolution(self.host, self.item, effect, 2)
        before = self.f.read()
        self.assertFalse(self.f.read("other").slots)
        self.f.command("S2")
        item = self.host.state.stack[-1]
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        finish = stored_finish(self.host, item, effect, [])
        prepare_source_bound_resolution(self.host, item, finish, 2)
        self.assertEqual(before, self.f.read())
        self.assertNotIn("stored_dice_answer", item.context)
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})
