import unittest

import test_stack_counter_rules as counter


def isolated_counter(case: unittest.TestCase) -> counter.StackCounterRuleTests:
    class LocalCounter(counter.StackCounterRuleTests):
        pass

    LocalCounter.setUpClass()
    case.addCleanup(LocalCounter.tearDownClass)
    return LocalCounter()
