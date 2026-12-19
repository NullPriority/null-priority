import unittest
from unittest.mock import patch

import test_closure273_activation as channel
import test_suspend_rules as suspend
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.casting.proposal import AnnouncementRole
from quorune.suspend import commit_suspend


class ChannelTests(unittest.TestCase):
    fixture = channel.AnnouncementTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    _owned_named = staticmethod(fixture._owned_named)
    _priority_for = staticmethod(fixture._priority_for)
    channel = fixture.channel

    def test_blink_before_payment(self):
        engine, card, proposal, response = self.channel()
        ring = self._owned_named(engine, "A", "Sol Ring")
        engine.move_card(ring.object_id, "exile", log=False)
        engine.move_card(ring.object_id, "battlefield", controller="A", log=False)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ActivationProposalError) as rejected:
            commit_activation(engine, proposal, response)
        self.assertEqual(rejected.exception.reason, "stale_activation_target")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(card.zone, "hand")

    def test_delegated_channel(self):
        engine, card, _, response = self.channel()
        targets = response.pop("targets")
        request = ActivationProposalRequest.from_submission("B", response)
        role = AnnouncementRole.begin(request, card, "channel", ("A",), (("targets", False), ("targets", True)))
        with self.assertRaises(ValueError):
            role.answer("A", role.cursor, engine.active_seats, "targets", targets)
        role = role.answer("B", role.cursor, engine.active_seats, "targets", [])
        role = role.answer("A", role.cursor, engine.active_seats, "targets", targets)
        with patch.object(engine, "pending_announcement", create=True, return_value=(role, "channel")) as lookup:
            proposal = build_activation_proposal(engine, request)
            before = authoritative_state_hash(engine.state)
            lookup.return_value = None
            with self.assertRaises(ActivationProposalError):
                commit_activation(engine, proposal, response)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            lookup.return_value = (role, "channel")
            commit_activation(engine, proposal, response)
        self.assertEqual(card.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].mana_pool["G"], 0)
        self.assertEqual(list(engine.state.stack[-1].targets), targets)


class SuspendTests(unittest.TestCase):
    fixture = suspend.SuspendRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    prepare_priority = staticmethod(fixture.prepare_priority)
    suspend_action = staticmethod(fixture.suspend_action)
    commit_suspend_action = fixture.commit_suspend_action

    def test_fixed_offer(self):
        session = self.session(7026255)
        engine = session.engine
        card = self.add_card(session, name="Suspend Creature Fixture", ref="FIXED")
        engine.state.players["A"].mana_pool.update({"U": 1})
        self.prepare_priority(session)
        action = self.suspend_action(session, card)
        before = authoritative_state_hash(engine.state)
        payload = {"card": card.ref, "ability": action["ability"]}
        with patch.object(engine, "_resolve_object", side_effect=AssertionError("private read")):
            with self.assertRaisesRegex(GameRuleError, "no X choice"):
                commit_suspend(engine, seat="A", response=dict(payload, x=0))
        for invalid in ({"expiry_revision": engine.state.revision}, {"proposal_fingerprint": None}):
            with self.assertRaisesRegex(GameRuleError, "stale"):
                commit_suspend(engine, seat="A", response=payload | invalid)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.commit_suspend_action(session, card)
        self.assertEqual(card.zone, "exile")
