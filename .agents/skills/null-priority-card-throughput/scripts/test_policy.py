"""Synthetic factory allocation, precedence and context checks."""

import json
import unittest

from policy import resolve


class PolicyTests(unittest.TestCase):
    def test_authorized_profiles_supersede_advisory_preferences(self):
        for size, authors, scouts, testers in [(12, 8, 1, 1), (16, 10, 2, 2), (20, 13, 2, 3)]:
            with self.subTest(children=size):
                plan = resolve({"target_children": size}, {"saved_authors": 6})
                self.assertEqual(
                    (plan["authors"], plan["scouts"], plan["testers"]),
                    (authors, scouts, testers),
                )
                self.assertEqual((plan["consolidators"], plan["certifiers"]), (1, 1))
                self.assertEqual(plan["provenance"]["controls"]["saved_authors"], 6)
                self.assertEqual(plan["provenance"]["explicit"], ["target_children"])
                self.assertEqual(json.loads(json.dumps(plan)), plan)

    def test_startup_and_qualified_expansion_are_separate(self):
        plan = resolve({}, {})
        self.assertIsNone(plan["native_limit"])
        self.assertEqual((plan["target_children"], plan["max_children"]), (16, 20))
        self.assertEqual((plan["authors"], plan["expanded_authors"]), (10, 13))
        self.assertEqual((plan["portfolio_size"], plan["checkpoint_size"]), (30, 10))
        self.assertEqual(plan["session_minutes"], [20, 45])
        self.assertEqual(plan["refill_seconds"], 60)
        self.assertEqual(plan["watermarks"]["ready"], {"low": 30, "high": 60})

    def test_recorded_inputs_replay_without_unknown_managed_controls(self):
        plan = resolve({"target_children": 20}, {"native_limit": 16})
        recorded = json.loads(json.dumps(plan["provenance"]))
        request = {key: recorded["requested"][key] for key in recorded["explicit"]}
        self.assertEqual(resolve(request, recorded["controls"]), plan)

    def test_managed_author_cap_applies_even_after_rebalancing(self):
        controls = {"managed_limit": 15, "native_limit": 18, "managed_authors": 4}
        plan = resolve({"target_children": 20}, controls)
        self.assertEqual(plan["target_children"], 15)
        self.assertEqual(plan["max_children"], 15)
        self.assertEqual(plan["provenance"]["requested"]["target_children"], 20)
        for key in ("authors", "expanded_authors", "max_authors"):
            self.assertEqual(plan[key], 4)
        self.assertEqual(resolve({}, {"managed_authors": 0})["max_authors"], 0)

    def test_limited_capacity_never_borrows_reserved_roles(self):
        for limit in range(22):
            with self.subTest(limit=limit):
                plan = resolve({"max_children": 17}, {"native_limit": limit})
                self.assertEqual(plan["max_children"], min(17, limit))
                self.assertEqual(plan["target_children"], min(16, limit))
                reserved = plan["consolidators"] + plan["certifiers"]
                self.assertEqual(reserved, min(limit, 2))
                assigned = sum(plan[k] for k in ("authors", "scouts", "testers"))
                self.assertEqual(assigned + reserved, plan["target_children"])
                self.assertLessEqual(plan["max_authors"] + reserved, plan["max_children"])

    def test_context_uses_only_known_terms(self):
        self.assertEqual(resolve({}, {})["context_limit"], 500_000)
        limits = {"effective_window": 272_000}
        self.assertEqual(resolve({}, limits)["context_limit"], 190_400)
        limits["auto_compaction_limit"] = 150_000
        self.assertEqual(resolve({"headroom": 10_000}, limits)["context_limit"], 140_000)
        self.assertEqual(resolve({"context_limit": 90_000}, limits)["context_limit"], 90_000)
        self.assertEqual(resolve({}, {"effective_window": 872_000})["context_limit"], 500_000)

    def test_queue_overrides_do_not_mutate_defaults_or_inputs(self):
        override = {"ready": {"low": 0, "high": 4}}
        plan = resolve({"watermarks": override}, {})
        self.assertEqual(plan["watermarks"]["ready"], override["ready"])
        self.assertEqual(plan["watermarks"]["integration"]["high"], 120)
        override["ready"]["low"] = 2
        self.assertEqual(plan["watermarks"]["ready"]["low"], 0)
        self.assertEqual(resolve({}, {})["watermarks"]["ready"]["high"], 60)

    def test_no_authority_overrides_or_silent_type_coercion(self):
        for request in [
            {"certifiers": 0}, {"consolidators": 2}, {"managed_limit": 20},
            {"max_children": 21}, {"target_children": 11}, {"checkpoint_size": 4},
            {"session_minutes": [30, 10]}, {"portfolio_size": True},
            {"refill_seconds": 0}, {"context_limit": 500_001},
            {"context_fraction": float("nan")}, {"context_fraction": True},
            {"watermarks": {"test": {"low": 0, "high": 1}}},
            {"watermarks": {"ready": {"low": 4, "high": 4}}},
        ]:
            with self.subTest(request=request), self.assertRaises(ValueError):
                resolve(request, {})
        for controls in [
            {"managed_limit": None}, {"managed_authors": False}, {"native_limit": -1},
            {"native_limit": 16.0}, {"managed_limits": 3}, {"effective_window": "120000"},
            {"auto_compaction_limit": 10_000},
        ]:
            with self.subTest(controls=controls), self.assertRaises(ValueError):
                resolve({}, controls)


if __name__ == "__main__":
    unittest.main()
