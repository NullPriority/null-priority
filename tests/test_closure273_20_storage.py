import unittest

from tests import test_stored_dice as fixtures
from quorune.rules.stored_dice import LinkedRollProgram
from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution


def stored_finish(host, item, effect, selected):
    _, offer = prepare_source_bound_resolution(host, item, effect, 2)
    for slot in selected:
        branch, = offer["then_by_choice"][str(slot)]
        _, offer = prepare_source_bound_resolution(host, item, branch, 2)
    finish, = offer["then_by_choice"]["finish"]
    return finish


class LinkedTests(unittest.TestCase):
    def test_resolution(self):
        f = fixtures.StoredDiceTests()
        f.setUp()
        f.command("S1")
        effect = dict(op="store_dice", ability_pair="private-pair", kinds=[6, 6, 8])
        prepare_source_bound_resolution(f.host, f.host.state.stack[-1], effect, 2)
        before = f.read()
        self.assertEqual([6, 6, 8], [s.sides for s in before.slots])
        self.assertFalse(f.read("other").slots)
        command = f.command("S2")
        self.assertIsNone(command.offer(f.host, viewer="C"))
        item = f.host.state.stack[-1]
        effect = dict(op="reroll_stored_dice", ability_pair="private-pair")
        answer = dict(instruction=command.to_dict(), actor="B", selected=[0, 2])
        item.context["stored_dice_answer"] = answer
        first = LinkedRollProgram.compile(f.host, item, effect, 2).sample(f.host)
        answer["selected"] = [1, 2]
        second = LinkedRollProgram.compile(f.host, item, effect, 2)
        with self.assertRaises(ValueError):
            second.commit(f.host, first)
        self.assertEqual(before, f.read())
        self.assertEqual(3, len(f.events))
        rolls = second.sample(f.host)
        del item.context["stored_dice_answer"]
        finish = stored_finish(f.host, item, effect, answer["selected"])
        prepare_source_bound_resolution(f.host, item, finish, 2)
        self.assertEqual(before.slots[0], f.read().slots[0])
        self.assertEqual([r.results[0] for r in rolls], [s.value for s in f.read().slots[1:]])
        self.assertEqual(5, len(f.events))
