from __future__ import annotations
import unittest
import common
import test_split_second_rules as fixtures
from unittest.mock import patch
from quorune.record import authoritative_state_hash
from quorune.semantic_runtime.static_cast_rules import STATIC_CAST_RULE_EVENT


class SplitSecondRuntimeTests(unittest.TestCase):
    setUpClass = fixtures.SplitSecondRuntimeTests.__dict__["setUpClass"]
    tearDownClass = fixtures.SplitSecondRuntimeTests.__dict__["tearDownClass"]
    session = fixtures.SplitSecondRuntimeTests.__dict__["session"]
    add = fixtures.SplitSecondRuntimeTests.__dict__["add"]
    ready = fixtures.SplitSecondRuntimeTests.__dict__["ready"]
    checkpoint = fixtures.SplitSecondRuntimeTests.__dict__["checkpoint"]
    replay = fixtures.SplitSecondRuntimeTests.__dict__["replay"]
    resolve = fixtures.SplitSecondRuntimeTests.__dict__["resolve"]

    def test_repeated_split_second_sources_preserve_mana_during_trigger_priority(self):
        from quorune.semantic_runtime.static_cast_rules import split_second_is_active

        s = self.session(70261110)
        e = s.engine
        self.add(e, "Generic Split Second Cast Observer")
        spell = self.add(e, "Sudden Shock", zone="hand")
        response = self.add(e, "Unsummon", seat="B", zone="hand")
        body = self.add(e, "Generic Bound Body", seat="B")
        land = self.add(e, "Island", seat="B")
        action = self.ready(s, spell, {"R": 1, "C": 1})
        s.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(s)
        self.assertFalse(split_second_is_active(e))
        accepted = s.act("pilot:A", {"action_id": action["id"], "targets": ["D"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(12):
            if s.pending_principals()[0] == "pilot:B":
                break
            self.assertTrue(s.act(s.pending_principals()[0], {"action_id": "pass"}).ok)
        self.assertEqual(s.pending_principals()[0], "pilot:B")
        self.assertEqual(s.state.stack[-1].kind, "triggered_ability")
        self.assertTrue(split_second_is_active(e))
        actual = e.semantics.runtime_handler_programs_for_oracle
        calls = []

        def repeated(*args, **kwargs):
            rows = tuple(actual(*args, **kwargs))
            if kwargs.get("event") == STATIC_CAST_RULE_EVENT:
                calls.append(len(rows))
                return (*rows, *rows)
            return rows

        with patch.object(e.semantics, "runtime_handler_programs_for_oracle", side_effect=repeated):
            self.assertTrue(split_second_is_active(e))
            self.assertTrue(any(calls))
            actions = s.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertFalse(any(row.get("card") == response.ref for row in actions))
            mana = next(row for row in actions if row["id"].startswith(f"activate:{land.ref}:"))
            before = authoritative_state_hash(s.state)
            self.assertFalse(s.act("pilot:B", {
                "action_id": "cast:" + response.ref, "targets": [body.ref], "pay": "auto",
            }).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        self.assertTrue(s.act("pilot:B", {"action_id": mana["id"]}).ok)
        self.assertTrue(s.state.cards[land.object_id].tapped)
        self.assertTrue(split_second_is_active(s.engine))
        self.resolve(s)
        self.assertFalse(split_second_is_active(s.engine))
        self.assertEqual(s.state.players["D"].life, 38)
        self.replay(s, load=True)
