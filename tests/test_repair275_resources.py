import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.counter_state import CounterStateError, player_counter_snapshot
from quorune.life_change import (
    LifeChangeError, LifeChangeRequest, commit_life_change_batch,
    prepare_life_change_batch, validate_life_change_batch,
)
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.modular import modular_counter_count, modular_counter_snapshot
from quorune.rules.departure_counter_transfer import departure_counter_snapshot
from tests.test_life_effect_runtime import _Host


class ResourceTests(unittest.TestCase):
    def test_prohibited_replay(self):
        for delta in (3, -3):
            host = _Host()
            requests = (LifeChangeRequest("evt", "A", delta),)
            allowed = prepare_life_change_batch(host, requests)
            denied = prepare_life_change_batch(
                host, requests, gain_permissions=LifeGainPermissionSnapshot(
                    ("A",) if delta > 0 else (), ("A",) if delta < 0 else (),
                ),
            )
            validate_life_change_batch(host, allowed)
            validate_life_change_batch(host, denied)
            empty = prepare_life_change_batch(host, ())
            for forged in (replace(denied, records=allowed.records),
                           replace(denied, plan=allowed.plan),
                           replace(empty, plan=allowed.plan)):
                with self.assertRaises(LifeChangeError):
                    commit_life_change_batch(host, forged)
                self.assertEqual(host.state.players["A"].life, 40)
                self.assertFalse(host.logs)

    def test_poison_snapshot(self):
        player = SimpleNamespace(energy=0, poison=0, counters={})
        for n in (0, 1, 9, 10):
            player.poison = n
            self.assertEqual(player_counter_snapshot(player), {"poison": n} if n else {})
        for invalid in (True, "10", -1, 1.9):
            player.poison = invalid
            with self.assertRaises(CounterStateError):
                player_counter_snapshot(player)
        player.poison = 1
        for counts in ({"rad": 0, " RAD ": 2}, {" RAD ": 2, "rad": 0}):
            player.counters = counts
            with self.assertRaises(CounterStateError):
                player_counter_snapshot(player)

    def test_departure_kinds(self):
        counters = {"charge": 2, "lore": 1}
        all_kinds = departure_counter_snapshot(counters)
        modular = modular_counter_snapshot(counters)
        counters.clear()
        self.assertEqual(dict(all_kinds), {"charge": 2, "lore": 1})
        self.assertEqual(modular_counter_count(modular), 0)
        self.assertEqual(modular_counter_count({**all_kinds, "+1/+1": 3}), 3)
