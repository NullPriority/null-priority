import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_repair275_integrated_opening as opening
from quorune import damage
from quorune.counter_permission import CounterPermissionSnapshot, CounterProhibitionRule, FixedCounterProhibitionSpec
from quorune.counter_placement import CounterPlacementRequest, place_counters
from quorune.effect_runtime.life_effects import LifeTotalSnapshot
from quorune.life_gain_permission import LifeGainPermissionSnapshot
from quorune.life_state import LifeStateError, available_life_for_payment, pay_life_costs
from quorune.rules.live_modifier_quantities import CharacteristicQuantityScope, current_modifier_quantity
from quorune.rules.player_life_exchange import plan_life_redistribution, redistribution_candidates


class GiantResults(unittest.TestCase):
    setUp = opening.PrivateOpening.setUp
    start = opening.PrivateOpening.start

    def test_repair279_damage_GiantResults_poison(self):
        engine = self.start().engine
        spec = FixedCounterProhibitionSpec("player", "you", "poison")
        permissions = CounterPermissionSnapshot((CounterProhibitionRule(spec, "source", "A"),))
        requests = tuple(CounterPlacementRequest("player", s, "poison", n, "C")
                         for s, n in (("B", 4), ("C", 3), ("D", 4)))
        with patch("quorune.semantic_runtime.counter_permissions.collect_counter_permissions",
                   return_value=permissions):
            place_counters(engine, requests, reason="poison")
        self.assertEqual([0, 0, 7, 7], [engine.state.players[s].poison for s in "ABCD"])
        scope = CharacteristicQuantityScope.OPPONENT_POISON_COUNTERS
        self.assertEqual(7, current_modifier_quantity(
            engine, SimpleNamespace(controller="B"), SimpleNamespace(scope=scope)))

    def test_repair279_damage_GiantResults_prices(self):
        engine = self.start().engine
        seq = engine.state.event_sequence
        with self.assertRaises(LifeStateError):
            pay_life_costs(engine, (("A", 15), ("B", 16)))
        self.assertEqual(seq, engine.state.event_sequence)
        self.assertEqual(30, available_life_for_payment(engine, "B"))
        events = pay_life_costs(engine, (("A", 15), ("B", 15)))
        self.assertEqual(["A", "B"], [e.player for e in events])
        totals = dict(LifeTotalSnapshot.read(engine).totals)
        self.assertEqual(dict(A=0, B=0, C=30, D=30), totals)
        pay_life_costs(engine, (("B", 0),))

    def test_repair279_damage_GiantResults_snapshot(self):
        engine = self.start().engine
        event = SimpleNamespace(affected_player="B", payload={"life_before": 30})
        prepared = SimpleNamespace(result_events=(event,))
        damage._validate_damage_result_life_snapshot(engine, prepared)
        engine.state.players["A"].life = 29
        with self.assertRaises(damage.DamageError):
            damage._validate_damage_result_life_snapshot(engine, prepared)
        with self.assertRaises(LifeStateError):
            available_life_for_payment(engine, "B")

    def test_permutation(self):
        engine = self.start().engine
        pay_life_costs(engine, (("A", 5),))
        snap = LifeTotalSnapshot.read(engine)
        lives = dict(snap.totals)
        def plan(permission, seats=("B", "C")):
            x, y = seats
            return plan_life_redistribution(((x, y), (y, x)), lives, permission, ledger=snap.ledger)
        self.assertEqual(("C", "D"), redistribution_candidates(lives, ("A",), ledger=snap.ledger))
        self.assertIsNone(plan(LifeGainPermissionSnapshot(), ("A", "B")))
        self.assertIsNone(plan(LifeGainPermissionSnapshot(("A",))))
        self.assertIsNone(plan(LifeGainPermissionSnapshot((), ("D",))))
        self.assertEqual([5, -5], [c.amount for c in plan(LifeGainPermissionSnapshot())])
