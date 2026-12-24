from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from quorune.loop_counter_token_outcome import _matches_placement, advance_counter_token_clock


class CounterClockTests(TestCase):
    def test_repeated_placements(self):
        for version, stamps in ((None, (6, 7)), (1, (6, 7)), (2, (7, 9))):
            engine, target = self.fixture(version)
            for stamp in stamps:
                before = deepcopy(engine.state)
                self.assertEqual(stamp, advance_counter_token_clock(engine, target))
                self.assertTrue(_matches_placement(before, before.cards["oak"], target, stamp))
            self.assertEqual({"+1/+1": 3}, target.counters)
            self.assertEqual({"+1/+1": 8} if version == 2 else {}, target.keyword_counter_timestamps)

    def test_missing_restamp(self):
        engine, target = self.fixture(2)
        latest = deepcopy(target)
        latest.counters["+1/+1"] += 1
        for stamp in (6, 7):
            self.assertFalse(_matches_placement(engine.state, target, latest, stamp))
        self.assertEqual(5, engine.state.timestamp_sequence)
        self.assertEqual(1, target.counters["+1/+1"])

    @staticmethod
    def fixture(version):
        target = SimpleNamespace(object_id="oak", logical_object_id="oak-1", zone="battlefield",
                                 counters={"+1/+1": 1},
                                 keyword_counter_timestamps={"+1/+1": 3} if version == 2 else {})
        state = SimpleNamespace(cards={"oak": target}, players={}, timestamp_sequence=5,
                                keyword_counter_timestamp_version=version)
        return SimpleNamespace(state=state), target
