"""Exercise provider policy and the real parser with isolated synthetic fixtures."""
import json
from pathlib import Path
import tempfile
import unittest

import campaign_guard as guard
import provider_adapter as provider
from test_campaign_guard import Fixture
from test_report_adapter import rollout


class ProviderPolicyTests(unittest.TestCase):
    def test_default_is_exact_medium_and_not_shared_mutable_state(self):
        route = provider.default_reviewer_route()
        self.assertEqual(route, {"provider": "openai", "model_id": "gpt-6.3-astra",
                                 "effort": "medium"})
        observed = provider.resolve_reviewer_route(sealed_route=route)
        observed["effort"] = "high"
        self.assertEqual(provider.resolve_reviewer_route(), route)
        provider.validate_route_shape(observed)
        with self.assertRaises(ValueError):
            provider.resolve_reviewer_route(observed, allow_override=True)

    def test_requested_strings_or_asserted_capabilities_cannot_enable_a_lane(self):
        default = provider.default_reviewer_route()
        for route in ({}, [], dict(default, provider="unknown"), dict(default, qualified=True),
                      dict(default, family="astra"), dict(default, model_id=" gpt-6.3-astra"),
                      dict(default, effort="Medium"), dict(default, effort=None),
                      dict(default, observed=default), dict(default, second_reviewer=default)):
            with self.subTest(route=route), self.assertRaises(ValueError):
                provider.resolve_reviewer_route(route, allow_override=True)
        with self.assertRaises(ValueError):
            provider.resolve_reviewer_route(default, allow_override=1)

    def test_legacy_native_plan_shape_does_not_enable_live_certification(self):
        routes = (dict(provider="gemini", model_id="gemini-helium", effort="high"),
                  dict(provider="claude", family="opus", model_id="synthetic-resolved-opus",
                       effort="runtime_default"))
        for route in routes:
            with self.subTest(route=route):
                provider.validate_reviewer_route(route)
                with self.assertRaisesRegex(ValueError, "explicit authority"):
                    provider.resolve_reviewer_route(route)
                with self.assertRaisesRegex(ValueError, "unsupported runtime"):
                    provider.resolve_reviewer_route(route, allow_override=True)
                with self.assertRaisesRegex(ValueError, "cannot override"):
                    provider.resolve_reviewer_route(
                        route, sealed_route=provider.default_reviewer_route(), allow_override=True)
                with self.assertRaisesRegex(ValueError, "unsupported runtime"):
                    provider.resolve_reviewer_route(sealed_route=route)


class ProviderRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f = Fixture(Path(temp.name))
        base = self.f.seal()
        self.dispatch = {k: v for k, v in base.items() if k not in {"tests", "review", "runtime"}}
        self.dispatch.update(agent_id="reviewer", invocation_id=self.f.review["invocation_id"])
        self.stream = rollout(self.dispatch)

    def qualify(self, data=None):
        return provider.qualify_runtime(
            self.f.root, self.f.plan_ref, self.f.ref("dispatch.json", self.dispatch),
            self.f.ref("rollout.jsonl", self.stream if data is None else data))

    def test_observation_keeps_bound_turn_and_original_bytes(self):
        actual = self.qualify()
        self.assertEqual(actual, dict(self.dispatch, **self.f.plan["reviewer_route"],
                                      completed=True, rollout=actual["rollout"]))
        self.assertEqual(guard.artifact(self.f.root, actual["rollout"]), self.stream)

    def test_context_or_claim_without_independent_model_observation_fails(self):
        rows = self.stream.splitlines(keepends=True)
        for stream in (b"".join(r for r in rows if b"token_usage_record" not in r),
                       self.stream.replace(b"medium", b"high"),
                       self.stream.replace(b"gpt-6.3-astra", b"wrong-model"),
                       self.stream.replace(b"reviewer", b"foreign"),
                       b"".join(rows[:-1]), self.stream + rows[-1]):
            with self.subTest(stream=stream[:20]), self.assertRaises(ValueError):
                self.qualify(stream)

    def test_unrelated_or_stale_dispatch_fails(self):
        for field, value in (("agent_id", "worker-a"), ("agent_id", "hub"),
                             ("agent_id", "integrator"), ("cohort_id", "other"),
                             ("invocation_id", "other"), ("plan_sha256", "a" * 64)):
            previous = self.dispatch[field]
            self.dispatch[field] = value
            try:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.qualify(rollout(self.dispatch) if field == "agent_id" else self.stream)
            finally:
                self.dispatch[field] = previous

    def test_changed_artifact_and_foreign_provider_reject(self):
        ref = self.f.ref("dispatch.json", self.dispatch)
        evidence = self.f.ref("rollout.jsonl", self.stream)
        self.f.ref("rollout.jsonl", json.dumps({"qualified": True}).encode())
        with self.assertRaisesRegex(ValueError, "artifact changed"):
            provider.qualify_runtime(self.f.root, self.f.plan_ref, ref, evidence)
        self.f.plan["reviewer_route"] = dict(provider="gemini", model_id="gemini-helium",
                                             effort="high")
        self.dispatch["plan_sha256"] = self.f.seal()["plan_sha256"]
        with self.assertRaisesRegex(ValueError, "unsupported runtime"):
            self.qualify()


class SelectedHostTests(unittest.TestCase):
    def setUp(self):
        self.caps = {"profile": "openai-codex", "models": {
            "gpt-6.2-sol": {"efforts": ["medium", "high"]},
            "gpt-6.3-astra": {"efforts": ["medium"]}},
            "current": {"model_id": "gpt-6.3-astra", "effort": "high"}}

    def resolve(self, role, **settings):
        return provider.resolve_role(role, settings, capabilities=self.caps)

    def test_role_defaults_keep_current_session_and_one_sealed_reviewer(self):
        self.assertEqual("high", self.resolve("coordinator")["effort"])
        self.assertFalse(self.resolve("coordinator", effort="medium")["available"])
        for role in ("author", "bounded_author", "mapper", "hub"):
            resolved = self.resolve(role)
            self.assertEqual(("gpt-6.2-sol", "medium", None), (
                resolved["model_id"], resolved["effort"], resolved["tier"]))
        self.assertEqual("high", self.resolve("difficult_author")["effort"])
        self.assertEqual("deterministic-first", self.resolve("bookkeeping")["alias"])
        review = self.resolve("certifier", profile="gemini-native")
        self.assertEqual("openai", review["provider"])
        self.assertEqual("medium", review["effort"])
        with self.assertRaisesRegex(ValueError, "sealed reviewer"):
            self.resolve("certifier", effort="high")

    def test_unknown_capabilities_and_exposed_tier(self):
        self.assertFalse(provider.resolve_role("author", {})["available"])
        self.assertFalse(self.resolve("author", profile="gemini-native")["available"])
        with self.assertRaisesRegex(ValueError, "not exposed"):
            self.resolve("author", tier="synthetic-tier")
        self.caps["models"]["gpt-6.2-sol"]["tiers"] = ["synthetic-tier"]
        self.assertIsNone(self.resolve("author")["tier"])
        self.assertEqual("synthetic-tier", self.resolve("author", tier="synthetic-tier")["tier"])
        self.caps = {"profile": "gemini-native", "models": {"gemini-helium": {"efforts": ["high"]}}}
        self.assertFalse(self.resolve("certifier", profile="gemini-native")["available"])
        self.assertFalse(self.resolve("author", profile="gemini-native")["available"])

    def test_unresolved_alias_unknowns_nulls_and_reported_authority(self):
        for settings in (dict(alias="current-session"), dict(profile="unknown"),
                         dict(model_id="unknown"), dict(alias=None), dict(tier=True),
                         dict(effort="ultra"), dict(authorized=True), dict(qualified=True)):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.resolve("author", **settings)
        with self.assertRaises(ValueError):
            self.resolve("undocumented")
        for bad in (dict(self.caps, models=[]), dict(self.caps, qualified=True),
                    dict(self.caps, current={"effort": None}),
                    dict(self.caps, models={"default": {"efforts": ["medium"]}})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                provider.resolve_role("author", {}, capabilities=bad)


class ProspectivePolicyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.f = Fixture(Path(temp.name))
        self.next_plan = self.f.ref("next.json", dict(self.f.plan, cohort_id="new-cohort"))
        self.refs = dict.fromkeys(
            ("plan_ref", "assignment_ref", "dispatch_ref", "submissions_ref", "observations_ref"),
            self.f.plan_ref)
        self.policy = {"reviewer_route": provider.default_reviewer_route(),
                       "predecessor_sha256": self.f.plan_ref["sha256"],
                       "successor_sha256": self.next_plan["sha256"], "qualification": self.refs}

    def check(self, *, authority=None, successor=None):
        policy_ref = self.f.ref("policy.json", self.policy)
        if authority is None:
            authority = {"controller_id": self.f.plan["controller_id"],
                         "run_id": self.f.plan["run_id"],
                         "action": "authorize_prospective_reviewer",
                         "policy_sha256": policy_ref["sha256"]}
        return provider.verify_prospective_policy(
            self.f.root, authority_ref=self.f.ref("authority.json", authority),
            policy_ref=policy_ref, predecessor_ref=self.f.plan_ref,
            successor_ref=successor or self.next_plan, qualification=self.refs)

    def test_self_assertion_or_relabelled_seal_cannot_authorize(self):
        with self.assertRaisesRegex(ValueError, "controller authority"):
            self.check(authority={"authorized": True})
        with self.assertRaisesRegex(ValueError, "fresh prospective"):
            self.check(successor=self.f.plan_ref)
        self.policy["predecessor_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "policy binding"):
            self.check()

    def test_fresh_plan_cannot_qualify_itself(self):
        self.refs["plan_ref"] = self.next_plan
        with self.assertRaisesRegex(ValueError, "own evidence"):
            self.check()
