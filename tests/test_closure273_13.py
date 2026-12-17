import unittest
from unittest.mock import patch

import test_announced_damage as fixtures
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from quorune.rules.casting import commit


class CastDivisionTests(unittest.TestCase):
    def test_changed_division_rolls_back_before_payment(self):
        case = fixtures.AnnouncedDamageTests
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        fixture = case()
        session = fixture.session(769013)
        source = fixture.add(session.engine, "Arc Lightning", zone="hand")
        fixture.prepare(session, mana={"R": 1, "C": 2})
        fixture.checkpoint(session)
        command = {
            "action_id": fixture.action(session, source)["id"], "targets": ["B", "D"],
            "damage_allocation": {"B": 1, "D": 2}, "pay": "auto",
        }
        original = commit._revalidate_cast_announcement

        def changed(host, proposal, response):
            return original(host, proposal, {**response, "damage_allocation": {"B": 2, "D": 1}})

        with patch.object(commit, "_revalidate_cast_announcement", side_effect=changed) as called:
            fixture.reject(session, command)
            self.assertTrue(called.called)
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(session.state.stack[-1].context[ANNOUNCED_DAMAGE_CONTEXT]["shares"], [1, 2])
