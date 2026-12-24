import scenario_protocol_fixture as scenario
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_mana_contribution_draw as native
from quorune import mana_payment_continuations as payments
from quorune.errors import GameRuleError
from quorune.replacement.ordering import ReplacementChoiceRequired


class PaymentTests(unittest.TestCase):
    def test_hybrid_retry(self):
        from tests import test_repair275_integrated_opening as opening
        owner = opening.PrivateOpening()
        owner.setUp()
        self.addCleanup(owner.doCleanups)
        host = owner.start().engine
        host.state.priority_player = "A"
        arm = {"kind": "hybrid", "id": "hybrid-1", "requirements": {"U": 1}}

        def suspend(seat, response):
            payments.bind_cast_payment_option(host, arm)
            raise ReplacementChoiceRequired(
                batch=None, effects=(), pending=SimpleNamespace(choice=SimpleNamespace(chooser=seat)),
            )

        with patch.object(host, "_cast", side_effect=suspend), patch.object(
            payments, "issue_mana_payment_replacement_choice",
        ) as issued:
            self.assertFalse(payments.execute_mana_choice_capable_priority_action(
                host, seat="A", action="cast", response={}, payment_id="choice",
            ))
        frozen = issued.call_args.kwargs["response"]
        with self.assertRaises(GameRuleError):
            payments.execute_mana_choice_capable_priority_action(
                host, seat="A", action="cast", response=frozen, payment_id="choice",
            )
        with patch.object(host, "_cast", side_effect=lambda seat, response:
                          payments.bind_cast_payment_option(host, arm)):
            arm["requirements"] = {"R": 1}
            with self.assertRaisesRegex(GameRuleError, "hybrid payment changed"):
                payments.resume_mana_choice_capable_priority_action(host, seat="A", action="cast", response=frozen)
            arm["requirements"] = {"U": 1}
            payments.resume_mana_choice_capable_priority_action(host, seat="A", action="cast", response=frozen)


class ContributionTests(native.ManaContributionDrawNativeTests):
    def test_equal_total_swap(self):
        session, _, _ = self.start(121608288, pools={"A": {"U": 1}, "B": {"R": 1}}, mana_sources=("B",))
        self.begin_resolution(session, "A")
        self.contribute(session, "A", 0)
        pool = session.state.players["B"].mana_pool
        pool.update(R=0, G=1)
        self.assert_rejected(session, "B", {"action_id": "choose", "x": 1}, pending_actor="B")
        session.state.players["B"].mana_pool.update(R=1, G=0)
        self.contribute(session, "B", 1)
        self.choice(session, "C")

    def test_replacement_pool_swap(self):
        session = self.session(121608289)
        spell = self.add(session.engine, "Minds Aglow", zone="hand")
        cantor = self.add(session.engine, "Wild Cantor", seat="B")
        for seat in "CD":
            self.add(session.engine, "Dauthi Voidwalker", seat=seat, ref=f"void-{seat}")
        self.prepare(session, mana={"U": 1, "W": 1})
        session.state.players["B"].mana_pool.update(R=1)
        self.checkpoint(session)
        self.cast_for(session, "A", spell)
        self.begin_resolution(session, "A")
        self.contribute(session, "A", 0)
        self.activate_mana(session, "B", self.mana_action(self.choice(session, "B"), symbol="{U}"))
        session = self.replay(session, load=True)
        options = session.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        session.state.players["B"].mana_pool.update(R=0, G=1)
        result = scenario.rejected_action_without_message(self, session.act, "pilot:B", command)
        self.assertFalse(result.state_changed)
        self.assertEqual("battlefield", session.state.cards[cantor.object_id].zone)
        session.state.players["B"].mana_pool.update(R=1, G=0)
        result = scenario.accepted_action(self, session.act, "pilot:B", command)
        self.assertEqual("exile", session.state.cards[cantor.object_id].zone)
        self.assertEqual(1, session.state.players["B"].mana_pool["U"])
        self.replay(session, load=True)
