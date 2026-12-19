import unittest
from tests.test_closure273_20_storage import stored_finish
from dataclasses import replace
from unittest.mock import Mock, patch

from tests import test_stored_dice as fixtures
from quorune.rules import retained_die_roll as retained
from quorune.rules.die_roll_occurrence import (
    DieModifier, ModifierDecision, ModifierPlan, PlanarRoll, numeric_results, publish_roll_event,
)
from quorune.rules.night_shift_dice import PendingModifiers
from quorune.rules.random_selection import CoinDecision, RandomMethodAgreement, RollPlan, bind_coin_receipt
from quorune.rules.stored_dice import LinkedRollProgram
from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution


class LuckTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.StoredDiceTests()
        self.f.setUp()
        self.f.command("S1")
        self.host = self.f.host
        self.item = self.host.state.stack[-1]
        self.host._dispatch_semantic_event = Mock()
        self.host._semantic_event_sources = Mock(return_value=())
        self.host.state.turn_sequence = 1

    def test_repair282_luck_LuckTests_coin(self):
        method = RandomMethodAgreement(tuple("ABCD"), ("heads", "tails"), (1, 1))
        choice = CoinDecision("S1", "B", "B", "tails", method, forced_winner="D")
        sample = Mock(return_value=True)

        def bind(first):
            return bind_coin_receipt(self.host, self.item, "flip", sampler=sample,
                                     first_step=first, decision=choice)

        self.assertEqual(bind(True).winner, "D")
        for field, value in (("face", "heads"), ("winner", "B"), ("loser", "C")):
            with patch.dict(self.item.context["flip"], {field: value}), self.assertRaises(ValueError):
                bind(False)
        sample.assert_called_once()
        self.assertIsNone(bind(False).flipper_won)
        self.assertEqual(len(self.f.events), 1)

    def test_locked_repeat(self):
        @retained.with_retained_die_choice
        def bind(host, item, effect, *, instruction_pointer):
            return RollPlan(effect["sides"]).resolve(
                host, item, instruction_pointer=instruction_pointer, ordinal=effect["ordinal"])

        with (patch.object(retained, "_active_dice_sources", return_value=(1, ())),
              patch("quorune.rules.night_shift_dice._available_adjustments", return_value=()),
              patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=1) as draw):
            offer = bind(self.host, self.item, dict(sides=6, ordinal=2), instruction_pointer=3)
            branch = offer["then_by_choice"]["die:2"][0]
            for change in (dict(sides=8), dict(ordinal=3)):
                with self.assertRaises(ValueError):
                    bind(self.host, self.item, {**branch, **change})
            self.assertEqual(draw.call_count, 2)
            self.assertFalse(self.f.events)
            roll = bind(self.host, self.item, branch)
            self.assertEqual((roll.instruction_key, roll.ignored_indices), ("S1|3|roll:2", (0,)))

    def test_repair282_luck_LuckTests_pair(self):
        method = RandomMethodAgreement(tuple("ABCD"), (1,), (1,))
        plan = RollPlan(1, 2, 1)
        with (patch.object(retained, "_active_dice_sources", return_value=(0, ())),
              patch("quorune.rules.night_shift_dice._available_adjustments", return_value=())):
            with self.assertRaises(ValueError):
                plan.resolve(self.host, self.item, instruction_pointer=0,
                             agreement=replace(method, approvals=("B",)))
            self.assertFalse(self.f.events)
            pair = plan.resolve(self.host, self.item, instruction_pointer=0, ordinal=2, agreement=method)
            self.assertTrue(pair.rolled_doubles)
            self.assertEqual(pair.results, (2, 2))
            self.assertFalse(replace(pair, results=(1, 2)).rolled_doubles)
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})
        self.host._dispatch_semantic_event.reset_mock()
        symbol = PlanarRoll("B", "blank")
        publish_roll_event(self.host, symbol)
        self.assertEqual(numeric_results(symbol), ())
        self.host._dispatch_semantic_event.assert_called_once_with("random.dice.rolled", {"player": "B"})

    def test_repair282_luck_LuckTests_price(self):
        roll = RollPlan(6).publish_occurrence(self.host, controller="B", stack_ref="S1", instruction_pointer=2)
        self.host.pay_life_intent = Mock()
        plan = ModifierPlan(roll, (DieModifier("again", 0, None, life=1),), 4611)
        pending = PendingModifiers(plan, 1)
        decision = ModifierDecision("again", True)
        with patch("quorune.rules.night_shift_dice.available_life_for_payment", return_value=3):
            with (patch("quorune.rules.die_roll_occurrence.roll_fixed_die", return_value=0),
                  self.assertRaises(ValueError)):
                pending.resume(self.host, self.item, 2, "B", decision)
            self.host.pay_life_intent.assert_not_called()
            result = pending.resume(self.host, self.item, 2, "B", decision)
            with self.assertRaises(ValueError):
                result.resume(self.host, self.item, 2, "B", decision)
            self.host.pay_life_intent.assert_called_once()

    def test_repair282_luck_LuckTests_slots(self):
        effect = dict(op="store_dice", ability_pair="private-pair", kinds=[6, 8, 6])
        prepare_source_bound_resolution(self.host, self.item, effect, 2)
        before = self.f.read()
        command = self.f.command("S2")
        item = self.host.state.stack[-1]
        answer = dict(instruction=command.to_dict(), actor="B", selected=[0, 1])
        item.context["stored_dice_answer"] = answer
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        program = LinkedRollProgram.compile(self.host, item, effect, 2)
        rolls = program.sample(self.host)
        answer["selected"] = [2, 1]
        with self.assertRaises(ValueError):
            program.commit(self.host, rolls)
        self.assertEqual(before, self.f.read())
        self.assertEqual(len(self.f.events), 3)
        answer["selected"] = [1, 0]
        self.assertEqual(program.sample(self.host), rolls)
        del item.context["stored_dice_answer"]
        finish = stored_finish(self.host, item, effect, answer["selected"])
        prepare_source_bound_resolution(self.host, item, finish, 2)
        self.assertEqual(self.f.read().slots[2], before.slots[2])
        self.assertFalse(self.f.read("other").slots)
        self.assertEqual([row.sides for row in self.f.read().slots], [6, 8, 6])
