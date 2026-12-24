from __future__ import annotations
import unittest


class PaidEntryCopyCompilerTests(unittest.TestCase):
    def test_offspring_payment_identity_cannot_pool_instances_as_squad(self):
        from quorune.paid_entry_copy_model import MANA_KEYS, PaidEntryCopySpec
        from quorune.rules.casting.paid_entry_copy_costs import expand_paid_entry_copy_costs

        price = dict.fromkeys(MANA_KEYS, 0)
        price['G'] = 1
        first = PaidEntryCopySpec('front:n1', price)
        second = PaidEntryCopySpec('front:n2', price)
        self.assertNotEqual(first.payment_fact(), second.payment_fact())
        for count in (0, False, True, -1, 2, 1.0):
            with self.subTest(count=count), self.assertRaises(ValueError):
                first.payment_fact(count)
        with self.assertRaises(ValueError):
            PaidEntryCopySpec.from_dict({**first.to_dict(), 'keyword': ['offspring']})
        options = [{'id': 'normal', 'requirements': dict(price)}]
        response = {'squad_count': 2}
        self.assertEqual([], expand_paid_entry_copy_costs(
            options, {'paid_entry_copy': first.to_dict()}, response=response))
        squad = PaidEntryCopySpec('front:n3', price, 'squad')
        paid, = expand_paid_entry_copy_costs(options, {'paid_entry_copy': squad.to_dict()}, response=response)
        self.assertEqual((2, 3, 1), (paid['paid_entry_copy']['count'], paid['requirements']['G'], price['G']))
