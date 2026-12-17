import unittest
from dataclasses import replace
from unittest.mock import patch

from common import keep_all, make_session
import test_activated_abilities as fixtures
from quorune.record import authoritative_state_hash
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.model import ActivationProposalRequest, ActivationProposalError
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.action_proposals import freeze_json


class AnnouncementTests(unittest.TestCase):
    fixture = fixtures.ActivatedAbilityAndCostTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    _owned_named = staticmethod(fixture._owned_named)
    _priority_for = staticmethod(fixture._priority_for)

    def channel(self):
        session = make_session(self.db, self.mishra, self.zimone, seed=501)
        keep_all(session)
        engine = session.engine
        boseiju = self._owned_named(engine, "B", "Boseiju, Who Endures")
        if boseiju.zone != "hand":
            engine.move_card(boseiju.object_id, "hand", log=False)
        commander_id = engine.state.players["B"].zones["command"][0]
        engine.move_card(commander_id, "battlefield", controller="B", log=False)
        target = self._owned_named(engine, "A", "Sol Ring")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.state.players["B"].mana_pool["G"] = 1
        self._priority_for(session, "B")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None

        response = {"source": boseiju.ref, "from": "hand", "ability": "ab2",
                    "targets": [target.ref], "pay": "manual", "payment": {"G": 1}}
        plan = build_activation_proposal(engine, ActivationProposalRequest.from_submission("B", response))
        return engine, boseiju, plan, response

    def test_stale(self):
        engine, card, plan, response = self.channel()
        for altered, submission in (
            (plan, dict(response, modes=["other"])),
            (plan, dict(response, allocations=[-1])),
            (replace(plan, requirements=freeze_json({})), response),
            (replace(plan, incarnation="prior"), response),
        ):
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(ActivationProposalError):
                commit_activation(engine, altered, submission)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        card.owner = "A"
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ActivationProposalError):
            commit_activation(engine, plan, response)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_announcement(self):
        engine, card, plan, response = self.channel()
        others = [c for c in engine.state.cards.values() if c.zone == "hand" and c is not card]
        prior = [list(c.known_to) for c in others]
        from quorune.rules.activation import payment_commit

        pay = payment_commit.commit_activation_payments

        def inspect(*args, **kwargs):
            self.assertEqual("hand", card.zone)
            self.assertTrue(set(engine.seats).issubset(card.known_to))
            self.assertEqual(prior, [list(c.known_to) for c in others])
            self.assertEqual(card.object_id, engine.state.stack[-1].source_object_id)
            return pay(*args, **kwargs)

        with patch.object(payment_commit, "commit_activation_payments", side_effect=inspect) as checked:
            commit_activation(engine, plan, response)
            checked.assert_called_once()
        self.assertEqual("graveyard", card.zone)
        self.assertEqual(0, engine.state.players["B"].mana_pool["G"])
