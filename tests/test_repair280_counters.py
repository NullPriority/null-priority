import unittest
from unittest.mock import patch

from tests import test_repair275_integrated_opening as opening
from quorune.effect_runtime.player_life_exchange import resolve_life_redistribution
from quorune.life_gain_permission import temporary_controller_life_total_prohibition_effect
from quorune.life_state import (
    LifeStateError, available_life_for_payment, commit_life_payments,
    pay_life_costs, prepare_life_payment,
)
from quorune.rules.player_life_exchange import redistribution_candidates
from quorune.semantic_runtime.life_prohibitions import apply_temporary_life_gain_prohibition
from quorune.team import TeamLedger


class SharedLife(unittest.TestCase):
    setUp = opening.PrivateOpening.setUp
    start = opening.PrivateOpening.start

    def test_repair280_counters_SharedLife_batch(self):
        engine = self.start().engine
        pay_life_costs(engine, (("A", 25),))
        before = engine.state.event_sequence
        with patch("quorune.player_result_events.dispatch_life_loss_events") as dispatch:
            with self.assertRaises(LifeStateError):
                pay_life_costs(engine, (("A", 3), ("B", 3)))
            dispatch.assert_not_called()
            self.assertEqual(before, engine.state.event_sequence)
            events = pay_life_costs(engine, (("A", 2), ("B", 3)))
            self.assertEqual([3, 0], [event.after for event in events])
            dispatch.assert_called_once()
            self.assertEqual(2, len(dispatch.call_args.args[1]))

    def test_veto(self):
        engine = self.start().engine
        payments = tuple(prepare_life_payment(engine, s, 1) for s in "CB")
        effect = temporary_controller_life_total_prohibition_effect()
        effect["source"] = "shield"
        apply_temporary_life_gain_prohibition(engine, "A", effect)
        self.assertEqual(0, available_life_for_payment(engine, "B"))
        self.assertEqual(30, available_life_for_payment(engine, "C"))
        with self.assertRaises(LifeStateError):
            commit_life_payments(engine, payments)
        self.assertEqual(30, engine.state.players["C"].life)
        pay_life_costs(engine, (("B", 0), ("C", 1)))
        self.assertEqual([30, 30, 29, 29], [engine.state.players[s].life for s in "ABCD"])

    def test_repair280_counters_SharedLife_permutation(self):
        engine = self.start().engine
        pay_life_costs(engine, (("B", 4),))
        lives = {s: engine.state.players[s].life for s in "ABCD"}
        ledger = TeamLedger.read(engine.state)
        self.assertEqual((), redistribution_candidates(lives, "A", ledger=ledger))
        self.assertEqual(("C", "D"), redistribution_candidates(lives, ("A",), ledger=ledger))

        def resolve(rows):
            return resolve_life_redistribution(engine, rows, effect={}, actor="C", reason="exchange")

        self.assertIsNone(resolve((("A", "A"), ("B", "C"), ("C", "B"))))
        self.assertEqual(lives, {s: engine.state.players[s].life for s in "ABCD"})
        self.assertEqual({"B": 30, "C": 26}, resolve((("B", "C"), ("C", "B"))))
        self.assertEqual([30, 30, 26, 26], [engine.state.players[s].life for s in "ABCD"])
