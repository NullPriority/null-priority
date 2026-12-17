"""Exercise the tap/choice boundary with the shared linked-result fixture."""

import unittest
from unittest.mock import patch

import test_enlist_rules as fixtures
from quorune.record import authoritative_state_hash
from quorune.rules import exert


class ExertTimingTests(unittest.TestCase):
    def test_tap_changes_eligibility_before_choice_and_failure_rolls_back(self):
        fixture = fixtures.ExertAttackRuntimeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        session = fixture.session(358024)
        source = fixture.add(session.engine, "Generic Exert Dual Result")
        source.acquired_control_turn_count = -1
        fixture.attacks(session)
        row, = session.packet("pilot:A", full=True)["decision"]["ctx"]["exert"]
        unavailable, retained = [option["value"] for option in row["options"]]
        fixture.checkpoint(session)
        original = exert.legal_exert_specs
        observed = []

        def effective_specs(host, card):
            specs = original(host, card)
            if card.object_id != source.object_id or not card.tapped:
                return specs
            observed.append(card.ref)
            return tuple(spec for spec in specs if spec.result_semantic_key == retained)

        def choose(key):
            return session.act("pilot:A", {
                "action_id": "attack", "attackers": {source.ref: "B"}, "exert": {source.ref: [key]},
            })

        before = authoritative_state_hash(session.state)
        with patch.object(exert, "legal_exert_specs", effective_specs):
            rejected = choose(unavailable)
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertIn(source.ref, observed)
            self.assertEqual(before, authoritative_state_hash(session.state))
            accepted = choose(retained)
            self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([retained], [item.semantic_key for item in session.state.stack])
        fixture.replay(session, load=True)
