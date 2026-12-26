"""Controller configuration contracts, exercised against the real route adapter."""

from copy import deepcopy
import json
import unittest

from campaign_config import decode_config, explain_config, resolve_config
from provider_adapter import default_profile, default_reviewer_route


class CampaignConfigTests(unittest.TestCase):
    def setUp(self):
        self.request = {"identity": {"campaign_id": "campaign-1", "run_id": "run-2", "role": "author"}}
        self.authority = {"author_cap": 12}
        self.capacity = {"author_cap": 8}

    def resolve(self, **options):
        return resolve_config(self.request, authority=self.authority, capacity=self.capacity, **options)

    def test_defaults_record_identity_without_claiming_an_observation(self):
        result = self.resolve()
        self.assertEqual(self.request["identity"], result["identity"])
        values = result["effective"]
        self.assertEqual((3, 6, 6, 10, 20, 1, 40, 600, 900, 1.0, 0.5), tuple(values[k] for k in (
            "initial_authors", "author_cap", "available_authors", "proven_batch_target",
            "proven_batch_max", "canary_size", "owner_lookahead_ids", "idle_coalesce_max_seconds",
            "ready_age_soft_limit_seconds", "ready_service_high_cycles", "ready_service_low_cycles",
        )))
        self.assertEqual(default_reviewer_route(), values["reviewer_route"])
        self.assertFalse(values["runtime"]["available"])
        self.assertIsNone(values["runtime"]["tier"])
        self.assertIsNone(result["observed"])
        self.assertIsNone(result["observed_matches_route"])
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))

    def test_each_override_wins_only_its_fields(self):
        self.request["identity"]["assignment_id"] = "batch-3"
        layers = ("profile", "campaign", "run", "role", "assignment")
        for value, name in enumerate(layers, start=11):
            with self.subTest(layer=name):
                self.request[name] = {"proven_batch_target": value}
                result = self.resolve()
                self.assertEqual(value, result["requested"]["proven_batch_target"])
                self.assertEqual(value, result["effective"]["proven_batch_target"])
                for section in ("requested", "effective"):
                    self.assertEqual(name, result["provenance"][section]["proven_batch_target"])
                self.assertEqual("defaults", result["provenance"]["effective"]["author_cap"])
        self.request["campaign"]["proven_batch_max"] = 24
        self.request["run"]["cohort_target"] = 48
        self.request["assignment"]["proven_batch_target"] = 22
        result = self.resolve()
        self.assertEqual(24, result["effective"]["proven_batch_max"])
        self.assertEqual(48, result["effective"]["cohort_target"])
        self.assertEqual(22, result["effective"]["proven_batch_target"])

    def test_authority_and_capacity_limit_the_request_without_rewriting_it(self):
        self.request["run"] = {"initial_authors": 8, "author_cap": 9}
        self.authority["author_cap"] = 4
        self.capacity["active_authors"] = 3
        for capacity, cap, free, source in (
            (7, 4, 1, "authority.author_cap"),
            (3, 3, 0, "capacity.author_cap"),
            (1, 1, 0, "capacity.author_cap"),
            (0, 0, 0, "capacity.author_cap"),
        ):
            with self.subTest(capacity=capacity):
                self.capacity["author_cap"] = capacity
                result = self.resolve()
                self.assertEqual(9, result["requested"]["author_cap"])
                self.assertEqual(8, result["requested"]["initial_authors"])
                self.assertEqual(cap, result["effective"]["author_cap"])
                self.assertEqual(cap, result["effective"]["initial_authors"])
                self.assertEqual(free, result["effective"]["available_authors"])
                self.assertEqual(source, result["provenance"]["effective"]["author_cap"])
                self.assertEqual(self.capacity, result["provenance"]["capacity"])
        self.authority["author_cap"] = 0
        self.capacity["author_cap"] = 12
        self.assertEqual(0, self.resolve()["effective"]["available_authors"])

    def test_missing_or_malformed_identity_and_constraints_fail_closed(self):
        for request in ({}, [], {"identity": {}}, {"identity": dict(self.request["identity"], run_id=" ")},
                        dict(self.request, assignment={"author_cap": 1}), dict(self.request, roles={})):
            with self.subTest(request=request), self.assertRaises(ValueError):
                resolve_config(request, authority=self.authority, capacity=self.capacity)
        for key, value in (("capacity", {}), ("capacity", {"author_cap": True}),
                           ("capacity", {"author_cap": 3, "active_authors": -1}),
                           ("authority", {}), ("authority", {"author_cap": 4, "publish": True}),
                           ("authority", {"author_cap": 4, "allow_reviewer_override": 1})):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                inputs = {"authority": self.authority, "capacity": self.capacity, key: value}
                resolve_config(self.request, **inputs)

    def test_shadowed_invalid_layers_and_authority_injection_are_rejected(self):
        self.request["run"] = {"author_cap": 3}
        for value in (None, [], {"author_cap": True}, {"author_cap": -1}, {"author_cap": 3.0},
                      {"author_cap": "4"}, {"canary_size": 6}, {"ready_age_soft_limit_seconds": 0},
                      {"proven_batch_target": 0}, {"cohort_target": float("inf")},
                      {"publication_interval_minutes": float("nan")}, {"author_caps": 5},
                      {"authority": self.authority}, {"active_authors": 0}, {"observed": {}},
                      {"allow_reviewer_override": True}, {"sealed": {}}, {"reviewer_route": None}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.request["profile"] = value
                self.resolve()

    def test_invalid_cross_layer_handoff_bounds(self):
        self.request["profile"] = {"proven_batch_max": 12}
        self.request["role"] = {"proven_batch_target": 13}
        with self.assertRaises(ValueError):
            self.resolve()
        self.request["campaign"] = {"proven_batch_max": 13}
        self.assertEqual(13, self.resolve()["effective"]["proven_batch_target"])
        self.request["role"] = {"proven_batch_target": 2, "proven_batch_max": 2, "canary_size": 3}
        with self.assertRaises(ValueError):
            self.resolve()

    def test_sealed_settings_survive_defaults_but_cannot_be_reopened_or_clamped(self):
        locked = {"proven_batch_target": 7, "author_cap": 5, "reviewer_route": default_reviewer_route()}
        original = deepcopy(locked)
        result = self.resolve(sealed=locked)
        self.assertEqual(7, result["effective"]["proven_batch_target"])
        self.assertEqual("sealed", result["provenance"]["effective"]["author_cap"])
        self.request["role"] = {"proven_batch_target": 9}
        with self.assertRaises(ValueError):
            self.resolve(sealed=locked)
        self.request["role"] = {"proven_batch_target": 7}
        self.capacity["author_cap"] = 4
        with self.assertRaises(ValueError):
            self.resolve(sealed=locked)
        self.assertEqual(original, locked)
        for invalid in ({}, {"author_cap": True}, {"available_authors": 4}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.resolve(sealed=invalid)

    def test_route_mismatch_is_recorded_without_substituting_an_observation(self):
        route = default_reviewer_route()
        self.request["identity"]["role"] = "certifier"
        self.request["profile"] = {"reviewer_route": route}
        actual = dict(route, effort="different")
        result = self.resolve(observed=actual)
        self.assertFalse(result["observed_matches_route"])
        self.assertEqual(route, result["effective"]["reviewer_route"])
        self.assertEqual(actual, result["observed"])
        self.assertTrue(self.resolve(observed=route)["observed_matches_route"])
        for invalid in ({}, dict(route, effort=""), dict(route, qualified=True)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.resolve(observed=invalid)

    def test_explicit_permission_cannot_qualify_an_unknown_route_or_change_a_seal(self):
        route = default_reviewer_route()
        self.authority["allow_reviewer_override"] = True
        self.request["run"] = {"reviewer_route": dict(route, model_id="unqualified-model")}
        with self.assertRaises(ValueError):
            self.resolve()
        with self.assertRaises(ValueError):
            self.resolve(sealed={"reviewer_route": route})

    def test_results_are_deterministic_and_detached(self):
        route = default_reviewer_route()
        self.request["run"] = {"reviewer_route": route}
        inputs = deepcopy((self.request, self.authority, self.capacity))
        result = self.resolve(observed=route)
        self.assertEqual(result, self.resolve(observed=route))
        result["identity"]["role"] = "changed"
        result["effective"]["reviewer_route"]["effort"] = "changed"
        self.assertEqual(route, result["requested"]["reviewer_route"])
        result["requested"]["reviewer_route"]["effort"] = "changed"
        result["observed"]["effort"] = "changed"
        self.assertEqual(inputs, (self.request, self.authority, self.capacity))

    def test_strict_json_rejects_duplicates_nan_and_overflow(self):
        for text in ('{"run":{},"run":{}}', '{"role":{"tier":"x","tier":"y"}}',
                     '{"run":{"author_cap":NaN}}', '{"value":1e500}', '{"unknown":Infinity}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                decode_config(text)
        self.assertEqual({"a": {"b": None}}, decode_config(b'{"a":{"b":null}}'))

    def test_explain_cli_reads_limits_from_a_separate_document(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from campaign_config import main

        with TemporaryDirectory() as directory:
            request = Path(directory) / "role.json"
            context = Path(directory) / "limits.json"
            request.write_text(json.dumps(self.request), encoding="utf-8")
            context.write_text(json.dumps({"authority": self.authority, "capacity": self.capacity}),
                               encoding="utf-8")
            output = StringIO()
            argv = ["campaign_config.py", "explain", str(request), "--context", str(context)]
            with patch("sys.argv", argv), redirect_stdout(output):
                main()
            self.assertEqual(explain_config(self.resolve()), json.loads(output.getvalue()))

    def test_explicit_null_clears_preferences_but_not_current_authority(self):
        self.request["campaign"] = {
            "max_uncached_input_tokens": 300, "max_output_tokens": 50,
            "deadline_utc": "2026-12-26T12:00:00Z",
        }
        self.assertEqual(50, self.resolve()["effective"]["max_output_tokens"])
        self.request["run"] = {"max_output_tokens": None, "deadline_utc": None}
        self.assertIsNone(self.resolve()["effective"]["max_output_tokens"])
        self.authority.update(max_output_tokens=0, deadline_utc="2026-12-26T11:59:00Z")
        result = self.resolve()
        self.assertIsNone(result["requested"]["deadline_utc"])
        self.assertEqual(0, result["effective"]["max_output_tokens"])
        self.assertEqual("2026-12-26T11:59:00Z", result["effective"]["deadline_utc"])
        self.assertEqual("authority.deadline_utc", result["provenance"]["effective"]["deadline_utc"])
        self.request["run"]["deadline_utc"] = "2026-12-26T11:55:00+00:00"
        self.assertEqual("run", self.resolve()["provenance"]["effective"]["deadline_utc"])
        with self.assertRaises(ValueError):
            self.resolve(sealed={"max_output_tokens": None})

    def test_invariants_and_deadline_format(self):
        for bad in ({"frozen_candidates": 2}, {"successor_assemblies": True},
                    {"reserve_independent_review_capacity": False}, {"reuse_policy": "unchecked"},
                    {"ready_service_high_cycles": 0.5}, {"ready_service_low_cycles": -0.2},
                    {"ready_service_low_cycles": True}, {"ready_service_high_cycles": float("inf")},
                    {"max_output_tokens": False}, {"max_uncached_input_tokens": -2},
                    {"deadline_utc": "2026-02-30T10:00:00Z"}, {"deadline_utc": "tomorrow"},
                    {"deadline_utc": "2026-02-01T10:00:00"}, {"generation_mode": "skip"},
                    {"expected_critical_path_seconds": -1}, {"coalesce_in_successor": 1},
                    {"delta_packet_soft_chars": 0}, {"control_packet_soft_chars": None},
                    {"progress_interval_seconds": 1.5}, {"ready_age_override_reason": " "}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.request["run"] = bad
                self.resolve()

    def test_generation_limits_and_scheduling_only_changes(self):
        self.request["campaign"] = {
            "generation_mode": "cold", "expected_critical_path_seconds": 3600,
            "max_heavy_producers": 3, "completion_reserve_seconds": 1200,
            "ready_age_override_reason": "existing producer", "ready_service_low_cycles": 0.25,
        }
        self.capacity["max_heavy_producers"] = 1
        first = self.resolve()
        self.assertEqual(1, first["effective"]["max_heavy_producers"])
        self.assertEqual(1200, first["effective"]["completion_reserve_seconds"])
        self.assertEqual(first, self.resolve())
        self.request["run"] = {"progress_interval_seconds": 300}
        second = self.resolve()
        self.assertNotEqual(first["snapshot_id"], second["snapshot_id"])
        self.assertEqual(first["evidence_policy"], second["evidence_policy"])
        self.assertEqual("run", explain_config(second)["sources"]["progress_interval_seconds"])
        self.assertNotIn("capabilities", explain_config(second))

    def _inventory(self):
        model = default_reviewer_route()["model_id"]
        return {"profile": default_profile(),
                "models": {model: {"efforts": ["medium", "high"], "tiers": ["standard"]}}}

    def test_run_wide_instruction_supersedes_stale_role_and_yields_to_explicit_assignment(self):
        model = default_reviewer_route()["model_id"]
        self.request["campaign"] = {
            "roles": {"author": {"alias": "profile-bounded", "model_id": model, "effort": "medium"}}
        }
        self.request["run"] = {"all_roles": {"effort": "high", "tier": "standard"}}
        result = self.resolve(capabilities=self._inventory())
        role = result["effective"]["runtime"]
        self.assertTrue(role["available"])
        self.assertEqual((model, "high", "standard"), (role["model_id"], role["effort"], role["tier"]))
        self.assertEqual("run.all_roles", result["provenance"]["effective"]["runtime"]["effort"])
        self.request["identity"]["assignment_id"] = "piece-1"
        self.request["assignment"] = {"runtime": {"effort": "medium"}}
        result = self.resolve(capabilities=self._inventory())
        self.assertEqual("medium", result["effective"]["runtime"]["effort"])
        self.assertEqual("assignment.runtime", result["provenance"]["effective"]["runtime"]["effort"])
        with self.assertRaises(ValueError):
            self.resolve(capabilities=self._inventory(), sealed={"runtime": {"effort": "high"}})

    def test_all_roles_cannot_replace_signed_independent_review(self):
        route = default_reviewer_route()
        self.request["identity"]["role"] = "certifier"
        self.request["run"] = {"all_roles": {"effort": "high"}}
        result = self.resolve(capabilities=self._inventory(), sealed={"reviewer_route": route})
        self.assertEqual(route["effort"], result["effective"]["runtime"]["effort"])
        self.request["role"] = {"runtime": {"effort": "high"}}
        with self.assertRaises(ValueError):
            self.resolve(capabilities=self._inventory(), sealed={"reviewer_route": route})

    def test_unavailable_and_unresolved_roles_fail_closed(self):
        self.request["profile"] = {"runtime": {"model_id": default_reviewer_route()["model_id"]}}
        for bad in ({"profile_id": "unknown"}, {"roles": {"invented": {}}},
                    {"runtime": {"alias": "missing"}}, {"roles": {"author": {"tier": None}}},
                    {"runtime": {"model_id": "unsupported"}}, {"all_roles": {"effort": "unknown"}},
                    {"runtime": {"tier": "unavailable"}}, {"runtime": {"available": True}},
                    {"capabilities": self._inventory()}):
            with self.subTest(policy=bad), self.assertRaises(ValueError):
                self.request["run"] = bad
                self.resolve(capabilities=self._inventory())
        self.request["run"] = {"runtime": {"model_id": default_reviewer_route()["model_id"]}}
        self.assertFalse(self.resolve()["effective"]["runtime"]["available"])
        self.assertNotEqual(self.resolve()["snapshot_id"],
                            self.resolve(capabilities=self._inventory())["snapshot_id"])

    def test_current_session_observation_does_not_pretend_to_change_effort(self):
        self.request["identity"]["role"] = "coordinator"
        self.request["run"] = {"runtime": {"effort": "high"}}
        actual = default_reviewer_route()
        inventory = self._inventory()
        inventory["current"] = {k: actual[k] for k in ("model_id", "effort")}
        result = self.resolve(capabilities=inventory, observed=actual)
        self.assertEqual("high", result["requested"]["runtime"]["effort"])
        self.assertFalse(result["effective"]["runtime"]["available"])
        self.assertEqual(actual["effort"], result["observed"]["effort"])
        self.assertIsNone(result["effective"]["runtime"]["tier"])


if __name__ == "__main__":
    unittest.main()
