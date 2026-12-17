import unittest
from unittest.mock import patch

import test_casting_spells_rules as fixtures
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.rules.casting.proposal import _submitted_choices


class Spell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.CastingSpellRuleTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def submit(self, change):
        helper = self.fixture()
        engine = helper.make_session(60103).engine
        island, ring = (helper.card(engine, "A", name) for name in ("Island", "Sol Ring"))
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        engine._issue_priority("A")
        token = engine.permissions.capability_for("pilot:A").token
        before = authoritative_state_hash(engine.state)
        original = commit._commit_cast_mana
        paid = []

        def pay(host, proposal, card, response, *args, **kwargs):
            result = original(host, proposal, card, response, *args, **kwargs)
            paid.append(True)
            if change:
                response.update(change)
            return result

        with patch.object(commit, "_commit_cast_mana", pay):
            result = engine.try_submit(token=token, principal="pilot:A", action="cast",
                                       payload={"card": ring.ref, "pay": "auto"})
        self.assertEqual(paid, [True])
        if change:
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertFalse(engine.permissions.capability_for("pilot:A").consumed)
        else:
            self.assertTrue(result.ok)
            self.assertEqual(engine.state.cards[ring.object_id].zone, "stack")

    def test_repair282_spell_Spell_payment(self):
        self.submit(None)
        for change in ({"y": 0}, {"replicate_count_2": 1}, {"targets": ["B"]},
                       {"modes": ["other"]}, {"damage_allocation": {"B": 1}}):
            with self.subTest(change=change):
                self.submit(change)

    def test_repair282_spell_Spell_counts(self):
        counts = {"replicate_count_1": 1, "replicate_count_2": 2}
        seal = _submitted_choices(counts)
        self.assertEqual(seal, _submitted_choices(dict(reversed(list(counts.items())))))
        for value in (True, 0, "1"):
            self.assertNotEqual(seal, _submitted_choices(dict(counts, replicate_count_1=value)))
