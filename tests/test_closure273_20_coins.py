import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.rules.random_selection import CoinDecision, RandomMethodAgreement, bind_coin_receipt


class CoinCommitTests(unittest.TestCase):
    def setUp(self):
        seats = ("A", "B", "C", "D")
        self.host = SimpleNamespace(state=SimpleNamespace(
            players=dict.fromkeys(seats), config=SimpleNamespace(seed=7)), _log=Mock())
        self.item = SimpleNamespace(controller="C", context={}, ref="S1")
        self.method = RandomMethodAgreement(seats, ("heads", "tails"), (1, 1))
        self.choice = CoinDecision("S1", "C", "C", "tails", self.method)
        self.sample = Mock(return_value=True)

    def bind(self, choice, first=True, scored=True):
        return bind_coin_receipt(self.host, self.item, "flip", sampler=self.sample,
                                 first_step=first, decision=choice, scored=scored)

    def test_consent(self):
        for method in (None, replace(self.method, weights=(2, 1)),
                       replace(self.method, approvals=("A", "B", "C"))):
            with self.assertRaises(ValueError):
                self.bind(replace(self.choice, agreement=method))
        self.sample.assert_not_called()
        self.assertEqual({}, self.item.context)

    def test_call(self):
        for invalid in (dict(caller="D"), dict(stack="S2"), dict(call=None, caller=None)):
            with self.assertRaises(ValueError):
                self.bind(replace(self.choice, **invalid))
        self.sample.assert_not_called()
        self.assertEqual("C", self.bind(self.choice).winner)
        self.item.context = json.loads(json.dumps(self.item.context))
        self.assertEqual("C", self.bind(self.choice, False).winner)
        with self.assertRaises(ValueError):
            self.bind(replace(self.choice, agreement=replace(self.method, weights=(2, 2))), False)
        self.host._log.assert_called_once()

    def test_override(self):
        observation = replace(self.choice, caller=None, call=None)
        result = self.bind(observation, scored=False)
        self.assertEqual(("tails", None, None), (result.face, result.winner, result.loser))
        self.item.context.clear()
        forced = replace(observation, forced_face="heads", forced_winner="D")
        result = self.bind(forced, scored=False)
        self.assertEqual(("heads", "D", None), (result.face, result.winner, result.loser))
        self.assertNotIn("witness", self.host._log.call_args.args[3])
        with self.assertRaises(ValueError):
            self.bind(observation, False, False)
