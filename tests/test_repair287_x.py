import scenario_protocol_fixture as scenario
import unittest

from common import ROOT  # noqa: F401
from tests.test_impl247_13 import _ProposalFixture
from quorune.record import authoritative_state_hash
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.action_proposals import thaw_json


class VariableTests(_ProposalFixture, unittest.TestCase):
    fixtures = ("announced-x-activation-cards.json", "announced-x-additional-cost-cards.json")

    def test_repair287_x_VariableTests_prices(self):
        game = self.session(2871301)
        host = game.engine
        source = self.add(host, "Drana, Kalastria Bloodchief")
        spell = self.add(host, "Hatred", zone="hand")
        target = self.add(host, "Generic Bound Body")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 2})
        ability = next(a for a in host._activated_abilities(source) if a.chooses_activation_x)
        before = authoritative_state_hash(game.state)
        for activation in (True, False):
            if activation:
                data = {"source": source.ref, "ability": ability.ability_id}
                request, error = ActivationProposalRequest, ActivationProposalError
            else:
                data = {"card": spell.ref}
                request, error = CastProposalRequest, CastProposalError
            data.update(pay="auto", targets=[target.ref], x=3)

            def quote(**extra):
                req = request.from_submission("A", {**data, **extra})
                if activation:
                    return build_activation_proposal(host, req, record_optimization=False)
                return self.inspect_cast(host, req)

            for bad in ({"y": 2}, {"y": 0}, {"y_value": None}):
                with self.assertRaises(error) as rejected:
                    quote(**bad)
                self.assertEqual("unsupported_activation_variable" if activation else
                                 "unsupported_spell_variable", rejected.exception.reason)
            details = thaw_json(quote().details)
            self.assertEqual(3, details["announced_x"] if activation else
                             details["selected_cost_option"]["announced_additional_x"])
            self.assertEqual(details, thaw_json(quote().details))
            self.assertEqual(before, authoritative_state_hash(game.state))
