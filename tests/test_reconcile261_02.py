"""CR 713.1b and 713.2. A mana value sum cannot identify a combined face."""
from dataclasses import replace
import unittest

import test_meld_pair as meld
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.meld_entry import commit_meld_entry, prepare_meld_entry
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class CatalogMeldTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(meld.MeldPairTests.setUpClass.__func__)

    def setUp(self):
        self.engine = self.session(713_261).engine
        self.a = self.add(self.engine, meld.SOURCE, zone="exile")
        self.b = self.add(self.engine, meld.PARTNER, zone="exile")
        self.result = self.db.lookup(meld.RESULT, fuzzy=False)

    def test_exact_result(self):
        before = authoritative_state_hash(self.engine.state)
        for result in (replace(self.result, name="Chittering Host"),
                       replace(self.result, oracle_id=self.a.oracle_id)):
            with self.assertRaises(GameRuleError):
                prepare_meld_entry(self.engine, self.a, self.b, result, actor="A")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_live_fronts_and_order(self):
        entry = prepare_meld_entry(self.engine, self.a, self.b, self.result, actor="A")
        stale = replace(self.a), replace(self.b)
        self.a.oracle_id, self.b.oracle_id = self.b.oracle_id, self.a.oracle_id
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            commit_meld_entry(ZoneTransitionOwner(self.engine), entry, reason="swapped fronts")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.b.oracle_id = self.a.oracle_id
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(GameRuleError):
            prepare_meld_entry(self.engine, *stale, self.result, actor="A")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))

    def test_rederive_before_arrival(self):
        entry = prepare_meld_entry(self.engine, self.b, self.a, self.result, actor="A")
        owner = ZoneTransitionOwner(self.engine)
        before = authoritative_state_hash(self.engine.state)
        forged = replace(entry, face_values={**entry.face_values, "name": "Chittering Host"})
        with self.assertRaises(GameRuleError):
            commit_meld_entry(owner, forged, reason="substitution")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.assertEqual(1, len(commit_meld_entry(owner, entry, reason="actual pair")))
