import unittest

from common import make_rules_fixture_session
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from tests import test_clash


class WindowTests(unittest.TestCase):
    def setUp(self):
        fixture = test_clash.ClashTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        self.session = make_rules_fixture_session(
            *fixture.assets, players=4, seed=301, prepared_rules_by_players=fixture.prepared,
        )
        for seat, name in (("B", "Seedborn Muse"), ("D", "Arcane Signet")):
            fixture.place(self.session.engine, seat, name)
        self.before = authoritative_state_hash(self.session.state)

    def play(self, **kwargs):
        return self.session._resolve_private_clash("Clash with an opponent.", "D", **kwargs)

    def test_repair282_integrated_window_WindowTests_window(self):
        session = self.session
        calls = []
        winners = []
        top = session.state.players["B"].zones["library"][-1]

        def request(principal, prompt):
            calls.append(principal)
            with self.assertRaises(GameRuleError):
                session.pending_principals()
            if isinstance(prompt, tuple):
                self.assertIn("B", prompt)
                return principal, "B"
            self.assertFalse(hasattr(prompt, "private_state"))
            self.assertEqual(tuple(r.player for r in prompt.revealed), ("B", "D"))
            self.assertEqual(prompt.earlier_choices, () if prompt.player == "B" else (("B", True),))
            self.assertEqual(session.state.players["B"].zones["library"][-1], top)
            return principal, True

        outcome = self.play(request=request, finish=lambda result: winners.append(result.winner))
        self.assertEqual(calls, ["pilot:D", "pilot:B", "pilot:D"])
        self.assertEqual(winners, ["B"])
        self.assertEqual(session.state.players["B"].zones["library"][0], top)
        self.assertEqual([e.code for e in session.state.events[-2:]], ["clash.reveal", "clash.result"])
        self.assertEqual(outcome.placements, (("B", True), ("D", True)))

    def test_reject_and_replay(self):
        def request(principal, prompt):
            if isinstance(prompt, tuple):
                return principal, "B"
            return ("pilot:A" if prompt.player == "D" else principal), True

        with self.assertRaises(GameRuleError):
            self.play(request=request, finish=self.fail)
        self.assertEqual(self.before, authoritative_state_hash(self.session.state))
        records = []

        def abort(result):
            records.append(result.record())
            raise GameRuleError("failed winner effect")

        with self.assertRaisesRegex(GameRuleError, "winner effect"):
            self.play(request=lambda p, q: (p, "B" if isinstance(q, tuple) else True), finish=abort)
        self.assertEqual(self.before, authoritative_state_hash(self.session.state))
        self.assertIs(self.session.projector.state, self.session.state)
        self.assertEqual(self.play(replay=records[0], finish=lambda _: None).record(), records[0])
