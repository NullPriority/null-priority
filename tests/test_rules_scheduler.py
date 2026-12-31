from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardRecord
from common import minimal_card_record
from quorune.rules_corpus import (
    CORPUS_OPERATIONS,
    execute_rules_corpus_operation,
    rules_next,
)
from quorune.rules.capabilities import read_capability_registry_document
from quorune.rules_scheduler import (
    RulesSchedulerError,
    build_rules_dependency_queue,
    build_rules_dependency_queue_from_root,
    load_rules_dependency_queue,
    rules_dependency_queue_errors,
)
from quorune.work_selection import (
    _frontier_decision,
    _validate_candidate_context,
    WorkSelectionError,
    build_work_selection,
    load_work_selection_inputs,
    selected_work_candidate,
)
from quorune.work_selection_bundles import (
    bundle_measurement_fingerprint,
    bundle_measurement_decision,
    candidate_frontier_measurements,
    validated_candidate_frontier_measurements,
    validate_bundle_policy,
    WorkSelectionBundleError,
)
from quorune.work_selection_evidence import (
    ADMISSION_RECOVERY_IDS,
    _validate_cohort_row_shape,
    _validate_non_harvest_history,
    _validate_pending_transition,
    _validate_transition_measurements,
    non_harvest_metrics_are_conservative,
    validate_harvest_forecast_correction,
)
from quorune.work_selection_history_metrics import CATALOG_SNAPSHOT_CHANGE
from quorune.work_selection_common import (
    bundle_lowerable_abilities,
    transition_measurement_matches_policy,
)
from quorune.util import stable_json
from scripts.harvest_outcome_history import (
    _apply_forecast_corrections,
    _content_public_receipt,
    _content_entry,
    _durable_main_tip,
    _latest_semantic_receipt,
    _non_harvest_content_entry,
    _pending_non_harvest_declaration,
    _pending_transition,
    _refresh_content_entry,
    _reclassify_unlanded_content_entry,
    _replace_unlanded_content_entry,
    _receipt,
    _receipt_content_fingerprint,
    _require_landed_harvest_head,
    _semantic_blob_sha256,
    _semantic_outcome_state,
    _semantic_report_sha256,
    _transition_measurement_receipt,
    _validate_content_entry,
    _validate_non_harvest_content_entry,
    validated_semantic_transition_declaration,
    validate_semantic_transition_source_identity,
    build_harvest_outcome_history,
    HarvestOutcomeHistoryError,
)
from scripts.update_rules_scheduler import _compact_markdown
from scripts.update_work_selection_cohort_measurements import (
    _completed_transition_measurement_is_current,
    _remote_git_blob,
    _durable_main_frontier,
    _measurement_frontier_before_non_harvest_updates,
    _preserved_transition_is_current,
    _source_checkpoint_frontier,
    _transition_measurements,
    _transition_measurement_is_eligible,
)
from scripts.work_selection_cohort_measurements import (
    _attached_quoted_ability_grant_measurement,
    _characteristic_target_measurement,
    _fixed_activation_zone_change_predicate_measurement,
    _fixed_entry_return_requirement_measurement,
    _fixed_creature_power_damage_measurement,
    _fixed_public_damage_predicate_measurement,
    _fixed_mana_madness_measurement,
    _fixed_owner_zone_move_measurement,
    _fixed_single_object_reanimation_measurement,
    _fixed_source_characteristic_measurement,
    _fixed_static_declaration_composition_measurement,
    _fixed_targeted_return_closure_measurement,
    _is_fixed_owner_zone_move_candidate,
    _partner_with_measurement,
    _public_object_movement_closure_measurement,
    _public_query_characteristic_modifier_measurement,
    _public_cast_cost_modifier_closure_measurement,
    _public_event_binding_closure_measurement,
    _fixed_token_production_measurement,
    _typed_quoted_ability_grant_measurement,
    _trigger_ability_word_carrier_measurement,
    build_work_selection_cohort_measurements,
    _matches_probe,
    _matches_query_self_characteristic_probe,
    _matches_typed_public_state_characteristic_query,
    _source_combat_growth_trigger_measurement,
    _spell_history_transformation_measurement,
)


ROOT = Path(__file__).resolve().parents[1]


class SupportDeliveryPolicyTests(unittest.TestCase):
    def test_harvest_calibration_uses_each_probe_metric_and_preserves_raw_history(self):
        from quorune.work_selection_common import observed_harvest_card_gain
        from quorune.work_selection_evidence import _history_summary
        from unittest.mock import patch

        legacy = {'actual_complete_card_gain': 1, 'actual_capability_closed_card_gain': 5,
                  'expected_complete_card_gain': 1}
        current = {**legacy, 'measurement_probe_id': 'batched-card-support-current-census-v2',
                   'expected_complete_card_gain': 5}
        history = [legacy, current]
        before = deepcopy(history)
        def assert_calibrated():
            summary = _history_summary(history, 4)
            self.assertEqual(0, summary['card_gain_absolute_error'])
            self.assertEqual(1, summary['subthreshold_harvests'])
            self.assertEqual(0, summary['consecutive_subthreshold_harvests'])
        assert_calibrated()
        with patch('quorune.work_selection_evidence.observed_harvest_card_gain',
                   side_effect=lambda row: row['actual_complete_card_gain']):
            with self.assertRaises(AssertionError):assert_calibrated()
        self.assertEqual(before, history)
        self.assertEqual(-1, observed_harvest_card_gain({**current, 'actual_capability_closed_card_gain': -1}))
        for value in (None, True, '5'):
            with self.subTest(value=value), self.assertRaises(WorkSelectionError):
                observed_harvest_card_gain({**current, 'actual_capability_closed_card_gain': value})
        with self.assertRaises(WorkSelectionError):
            observed_harvest_card_gain({k:v for k,v in current.items() if k != 'actual_capability_closed_card_gain'})

    def test_legacy_measurement_upgrade_preserves_every_semantic_identity_field(self):
        from scripts.harvest_outcome_history import _declaration_upgrades_legacy_measurement
        identity = {'transition_id': 'fixture-legacy-upgrade', 'bundle_id': 'bundle:fixture-legacy-upgrade',
            'candidate_ids': ['compiler:fixture'], 'family_ids': ['effect_clause:fixture'],
            'capability_ids': ['effect.fixture']}
        legacy = {**identity, 'head_receipt': {'compiler_version': 'oracle-ir-v999'},
            'expected_complete_card_gain_basis': 'authoritative_source'}
        measured = {**identity, 'compiler_version': 'oracle-ir-v999', 'outcome_kind': 'harvest',
            'measurement_id': 'measurement:fixture-legacy-upgrade'}
        self.assertTrue(_declaration_upgrades_legacy_measurement(measured, legacy))
        for field in ('transition_id', 'bundle_id', 'compiler_version', 'candidate_ids', 'family_ids', 'capability_ids'):
            changed = {**measured, field: ['different'] if isinstance(measured[field], list) else 'different'}
            self.assertFalse(_declaration_upgrades_legacy_measurement(changed, legacy), field)
        self.assertFalse(_declaration_upgrades_legacy_measurement(
            {**measured, 'measurement_id': 'measurement:unrelated'}, legacy))
        self.assertFalse(_declaration_upgrades_legacy_measurement(measured,
            {**legacy, 'measurement_id': measured['measurement_id']}))
        self.assertFalse(_declaration_upgrades_legacy_measurement(measured,
            {**legacy, 'expected_complete_card_gain_basis': 'generated_transition_cohort'}))

    def test_landed_history_never_enters_the_legacy_measurement_upgrade_path(self):
        import scripts.harvest_outcome_history as owner
        work = _json('platform/rules-subsystems.json')['work_selection']
        with mock.patch.object(owner, '_content_transition_is_landed', return_value=True), mock.patch.object(
                owner, '_declaration_upgrades_legacy_measurement', side_effect=AssertionError('landed entries are immutable')) as upgrade:
            try:
                owner.build_harvest_outcome_history(ROOT, work['harvest_provenance'],
                    work['semantic_transition_declaration'], work.get('forecast_corrections'))
            except HarvestOutcomeHistoryError as error:
                self.assertRegex(str(error), 'stale before a content change')
            upgrade.assert_not_called()

    def test_pr_floor_is_separate_from_smaller_component_measurements(self):
        from quorune.work_selection import _validated_coverage_policy

        catalog = json.loads((ROOT / "platform/rules-subsystems.json").read_text(encoding="utf-8"))
        coverage = catalog["work_selection"]["coverage_family"]
        validated = _validated_coverage_policy(coverage)
        self.assertEqual(500, validated["minimum_pr_complete_card_gain"])
        self.assertLess(validated["minimum_complete_card_gain"], 500)
        for value in (200, 499, True, None):
            with self.subTest(value=value), self.assertRaises(WorkSelectionError):
                _validated_coverage_policy({**coverage, "minimum_pr_complete_card_gain": value})


class BundleFingerprintBatchTests(unittest.TestCase):
    def fixture(self):
        import quorune.work_selection_bundles as owner

        def ability(family, *, residual=False):
            return {
                "blockers": {"canonical_family_ids": [] if residual else [family]},
                "residuals": [{"family_ids": [family]}] if residual else [],
            }
        cards = [
            {"oracle_id": "same", "card_name": "Second Unicode \u00e9", "abilities": [ability("b"), ability("a", residual=True)]},
            {"oracle_id": "same", "card_name": "First", "abilities": [ability("a"), ability("b")]},
            {"oracle_id": "blockers-only", "minimum_known_blocker_set": ["a"], "abilities": []},
            {"oracle_id": "unrelated", "abilities": [ability("other")]},
        ]
        frontier = {"schema_version": 1, "cards": cards,
            "family_candidates": [{"family_id": "a"}, {"family_id": "b"}]}
        bundles = [
            {"bundle_id": "fixture:" + key, "member_family_ids": members,
             "measurement_probe_id": "fixture:probe", "shared_grammar": 'quoted "cards":[] grammar'}
            for key, members in (("a", ["a"]), ("b", ["b"]), ("both", ["b", "a"]), ("empty", ["missing"]))
        ]
        return owner, frontier, bundles

    def reference(self, owner, frontier, bundle):
        members = sorted(str(value) for value in bundle["member_family_ids"])
        projected = [owner._measurement_card_projection(card, set(members))
                     for card in frontier["cards"]]
        cards = sorted((card for card in projected if card is not None),
            key=lambda card: (str(card.get("oracle_id") or ""), stable_json(card)))
        families = {str(row.get("family_id") or ""): row
                    for row in frontier.get("family_candidates", [])}
        payload = {
            "schema_version": owner._MEASUREMENT_FINGERPRINT_SCHEMA,
            "measurement_method": owner._MEASUREMENT_METHOD,
            "frontier_contract": {field: frontier.get(field) for field in (
                "schema_version", "algorithm_version", "boundary", "profile",
                "commander_legal_only", "complete_snapshot_claimed")},
            "cohort_boundary": {field: bundle.get(field) for field in (
                "bundle_id", "member_family_ids", "canonical_owner_ids", "source_contexts",
                "normalized_literal_parameters", "shared_dependencies", "shared_grammar",
                "explicit_exclusions", "measurement_probe_id")},
            "family_rows": [families.get(member) for member in members], "cards": cards,
        }
        return hashlib.sha256(stable_json(payload).encode("utf-8")).hexdigest()

    def test_batch_matches_independent_canonical_payload_and_all_reference_paths(self):
        owner, frontier, bundles = self.fixture()
        actual = owner._bundle_measurement_fingerprints(frontier, bundles)
        for bundle in bundles:
            with self.subTest(bundle=bundle["bundle_id"]):
                expected = self.reference(owner, frontier, bundle)
                self.assertEqual(expected, actual[bundle["bundle_id"]])
                self.assertEqual(expected, bundle_measurement_fingerprint(frontier, bundle))
        reversed_frontier = {**frontier, "cards": list(reversed(frontier["cards"]))}
        self.assertEqual(actual, owner._bundle_measurement_fingerprints(reversed_frontier, bundles))

    def test_indexed_ranking_preserves_reports_and_skips_unrelated_gain_rows(self):
        owner, frontier, bundles = self.fixture()
        partial = {
            **bundles[0],
            "bundle_id": "fixture:partial",
            "member_family_ids": ["a", "missing"],
        }
        unmeasured = {
            **bundles[1],
            "bundle_id": "fixture:unmeasured",
            "measurement_probe_id": None,
        }
        policies = [
            {
                **bundle,
                "estimated_implementation_hours": 2,
                "estimated_generation_hours": 1,
            }
            for bundle in [*bundles, partial, unmeasured]
        ]
        weights = {
            "complete_card": 10,
            "exact_ability": 5,
            "material_residual": 3,
            "one_additional_blocker_card": 2,
            "two_additional_blocker_card": 1,
        }
        outcome = {
            "probe_id": partial["measurement_probe_id"],
            "cohort_fingerprint": self.reference(owner, frontier, partial),
            "decision": "retired_below_harvest_floor",
            "grants_gameplay_trust": False,
            "complete_card_gain": 0,
            "affected_commander_cards": 2,
            "exact_ability_gain": 1,
            "material_residual_reduction": 0,
            "one_additional_blocker_cards": 0,
            "two_additional_blocker_cards": 0,
        }
        measurements = {partial["bundle_id"]: outcome}
        expected = owner.candidate_frontier_measurements(
            frontier, policies, weights, measurements,
        )
        index = owner._index_frontier_families(frontier["cards"])
        fingerprints = owner._bundle_measurement_fingerprints(
            frontier, policies, family_index=index,
        )
        with mock.patch.object(
            owner, "_bundle_frontier_gains", wraps=owner._bundle_frontier_gains,
        ) as gains:
            actual = owner._candidate_frontier_measurements(
                frontier, policies, weights, measurements,
                completed_bundle_ids=(),
                indexed_families=index[0],
                validated_fingerprints=fingerprints,
            )
        self.assertEqual(expected, actual)
        self.assertEqual(len(actual), gains.call_count)
        for call in gains.call_args_list:
            scanned, _ = call.args
            self.assertTrue(scanned)
            self.assertTrue(all(card["oracle_id"] != "unrelated" for card in scanned))

    def test_next_batch_reads_relevant_mutations_and_ignores_unrelated_cards(self):
        owner, frontier, bundles = self.fixture()
        original = owner._bundle_measurement_fingerprints(frontier, bundles)
        frontier["cards"][-1]["card_name"] = "Changed unrelated card"
        self.assertEqual(original, owner._bundle_measurement_fingerprints(frontier, bundles))
        frontier["cards"][2]["hard_construction_failure"] = True
        changed = owner._bundle_measurement_fingerprints(frontier, bundles)
        self.assertNotEqual(original["fixture:a"], changed["fixture:a"])
        self.assertNotEqual(original["fixture:both"], changed["fixture:both"])
        self.assertEqual(original["fixture:b"], changed["fixture:b"])
        frontier["cards"].append({"oracle_id": "new", "abilities": [
            {"residuals": [{"family_ids": ["b"]}]}]})
        self.assertNotEqual(changed["fixture:b"], owner._bundle_measurement_fingerprints(frontier, bundles)["fixture:b"])
        with self.assertRaisesRegex(owner.WorkSelectionBundleError, "complete bundle"):
            owner._bundle_measurement_fingerprints({"cards": {}}, bundles)

    def test_overlapping_bundles_serialize_each_distinct_card_projection_once(self):
        owner, frontier, bundles = self.fixture()
        bundles.append({**bundles[0], 'bundle_id': 'fixture:alias'})
        serialized = []
        original = owner.stable_json
        def observe(value):
            if isinstance(value, dict) and 'oracle_id' in value and 'abilities' in value:
                serialized.append(original(value))
            return original(value)
        with mock.patch.object(owner, 'stable_json', side_effect=observe):
            actual = owner._bundle_measurement_fingerprints(frontier, bundles)
        self.assertEqual(len(set(serialized)), len(serialized))
        for bundle in bundles:
            self.assertEqual(self.reference(owner, frontier, bundle), actual[bundle['bundle_id']])


class RuleCapabilityIndexTests(unittest.TestCase):
    def test_registration_evidence_separates_citations_candidates_and_stale_ids(self):
        from scripts.audit_format_readiness import registration_evidence

        row = dict(capabilities=["direct"], joint_candidates=["lead"], owners=["owner"],
                   tests=["a.test", "b.test", "removed.test"])
        caps = {"lead": {"owners": ["owner"]}, "direct": {"owners": ["other"]}}
        bindings = {"direct": {"positive": {"other.test", "removed.test"}},
                    "lead": {"positive": {"a.test", "else.test"}, "replay": {"a.test"}}}
        known = {"a.test", "b.test", "other.test", "else.test"}
        result = registration_evidence(row, caps, bindings, known)
        self.assertEqual("cited", result["direct"]["relationship"])
        self.assertEqual([], result["direct"]["shared_tests"])
        self.assertEqual([], result["direct"]["shared_owners"])
        self.assertEqual(["removed.test"], result["direct"]["unresolved_tests"])
        self.assertEqual("candidate", result["lead"]["relationship"])
        self.assertEqual(["owner"], result["lead"]["shared_owners"])
        self.assertEqual(["a.test"], result["lead"]["shared_tests"])
        self.assertEqual({"positive": ["a.test"], "replay": ["a.test"]},
                         result["lead"]["shared_by_class"])
        self.assertEqual(["b.test", "removed.test"], result["lead"]["case_tests_without_binding"])
        self.assertEqual(3, result["lead"]["declaration_count"])
        self.assertEqual(1, result["lead"]["other_declared_test_count"])
        self.assertEqual(["direct"], row["capabilities"])
        self.assertEqual(result, registration_evidence(
            {**row, "tests": row["tests"][::-1]}, caps, bindings, known))
        self.assertFalse(registration_evidence(row, caps, {}, known)["direct"]["shared_tests"])
        self.assertEqual({}, registration_evidence(
            {**row, "capabilities": [], "joint_candidates": []}, caps, bindings, known))

    def test_scheduler_rejects_helper_or_duplicate_test_identity(self):
        from quorune.rules_scheduler import _test_id_resolves

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "tests/test_gate.py"
            path.parent.mkdir()
            source = (
                "def test_module(): pass\n"
                "class Case:\n"
                "    def helper(self): pass\n"
                "    async def test_async(self): pass\n"
            )
            path.write_text(source, encoding="utf-8")
            self.assertTrue(_test_id_resolves("tests.test_gate.test_module", root))
            key = "tests.test_gate.Case.test_async"
            self.assertTrue(_test_id_resolves(key, root))
            for bad in ("tests.test_gate.Case.helper", "tests..Case.test_async", key + ".other"):
                self.assertFalse(_test_id_resolves(bad, root))
            path.write_text(source + "    def test_async(self): pass\n", encoding="utf-8")
            self.assertFalse(_test_id_resolves(key, root))

    def test_registration_triage(self):
        from scripts.audit_format_readiness import registration_triage
        for o,t,r,label,j,a in [
            ("ba","ab","abc","same_capability","ab","c"),
            ("a","b","ab","disjoint","",""),
            ("","","ba","related_only","","ab"),
            ("a","","","owner_only","",""),
            ("","b","","test_only","",""),
            ("","","","unmapped","",""),
        ]:
            self.assertEqual(registration_triage(dict(shared_owner_candidates=list(o),
                shared_test_candidates=list(t), related_rule_candidates=list(r))),
                dict(registration_lead=label, joint_candidates=list(j),
                     ancestry_only_candidates=list(a)))

    def test_rule_mapping_preserves_dotted_ancestry_duplicates_and_current_inputs(self):
        import quorune.rules_scheduler as owner
        rules = ['100', '100.1', '100.1a', '100.1.a', '100.10', '200', '200.1', 'other']
        rows = [
            {'id': 'z', 'official_rules': ['100.1', '200.1']},
            {'id': 'a', 'official_rules': ['100', '100.1.a']},
            {'id': 'a', 'official_rules': ['100.1a']},
            {'id': '', 'official_rules': ['100']},
            {'id': 'empty', 'official_rules': []},
        ]
        def reference():
            return {rule: sorted(str(row['id']) for row in rows if row.get('id') and any(
                rule == official or rule.startswith(official + '.') or official.startswith(rule + '.')
                for official in row['official_rules'])) for rule in rules}
        registry = {'capabilities': rows}
        self.assertEqual(reference(), owner._capability_ids_by_rule(rules, registry))
        rows[0]['official_rules'] = ['other.child']
        self.assertEqual(reference(), owner._capability_ids_by_rule(rules, registry))

    def test_rule_mapping_avoids_rule_capability_cross_product(self):
        import quorune.rules_scheduler as owner
        rules = [f'{chapter}.{section}' for chapter in range(10) for section in range(10)]
        registry = {'capabilities': [{'id': f'cap:{chapter}', 'official_rules': [str(chapter)]}
            for chapter in range(10)]}
        with mock.patch.object(owner, '_rules_related', wraps=owner._rules_related) as related:
            result = owner._capability_ids_by_rule(rules, registry)
        self.assertEqual({rule: ['cap:' + rule.split('.')[0]] for rule in rules}, result)
        self.assertLessEqual(related.call_count, len(rules) + len(registry['capabilities']))


_HISTORY_FIXTURE_CARD_IDS = (
    "00000000-0000-4000-8000-000000000001",
    "00000000-0000-4000-8000-000000000002",
    "00000000-0000-4000-8000-000000000003",
)


def _synthetic_history_receipt():
    from scripts.harvest_outcome_history import _report_specs

    recovered, unresolved, retained = _HISTORY_FIXTURE_CARD_IDS
    return {
        "compiler_version": "oracle-ir-v1",
        "card_program_schema_version": 1,
        "card_data_snapshot": {"oracle_source_sha256": "a" * 64},
        "cards_considered": 3,
        "blobs": {
            path: {"git_blob_oid": "a" * 40, "raw_sha256": "a" * 64}
            for path, _ in _report_specs()
        },
        "oracle_status_counts": {"exact": 3},
        "card_program_status_counts": {"untrusted": 2, "trusted": 1},
        "trusted_programs": 1,
        "capability_closed_programs": 1,
        "oracle_exact_ability_nodes": 3,
        "card_program_ability_records": 3,
        "oracle_material_residuals": 0,
        "card_program_material_residuals": 0,
        "failed_programs": 0,
        "hard_construction_failures": 0,
        "interaction_assurance": {},
        "architecture": {},
        "_card_states": {
            recovered: ("exact", "untrusted", "unresolved"),
            unresolved: ("exact", "untrusted", "unresolved"),
            retained: ("exact", "trusted", "capability_closed"),
        },
        "_ability_carriers": {
            (oracle_id, "front", "spell:1"): ("exact", "existing-result", "spell", True)
            for oracle_id in _HISTORY_FIXTURE_CARD_IDS
        },
    }


class HistoricalSemanticProjectionCacheTests(unittest.TestCase):
    def setUp(self):
        from scripts import harvest_outcome_history as owner

        self.owner = owner
        self.repository = Path(self.enterContext(tempfile.TemporaryDirectory()))
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        self.raw = stable_json({
            "compiler_version": "oracle-ir-v1",
            "status_counts": {"exact": 1},
            "capability_evidence_fingerprint": "a" * 64,
        }).encode("utf-8")
        self.identity = self.store_blob(self.raw)

    def store_blob(self, raw, *, repository=None):
        oid = subprocess.check_output(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=repository or self.repository, input=raw,
        ).decode("ascii").strip()
        return {"git_blob_oid": oid, "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "semantic_sha256": "f" * 64}

    def policy_fixture(self):
        receipt = _synthetic_history_receipt()
        for path in self.owner._SEMANTIC_REPORT_PATHS:
            receipt["blobs"][path] = dict(self.identity)
        receipt = self.owner._public_receipt(receipt)
        history = {
            "entries": [{"transition_id": "prior-harvest", "head_receipt": receipt}],
            "non_harvest_transitions": [{
                "transition_id": f"prior-non-harvest-{number}",
                "compiler_version": "oracle-ir-v1", "non_harvest_reason": "Fixture owner reuse.",
                "base_receipt": deepcopy(receipt), "head_receipt": deepcopy(receipt),
            } for number in range(3)],
        }
        declaration = {
            "transition_id": "next-owner-reuse", "compiler_version": "oracle-ir-v2",
            "bundle_id": None, "candidate_ids": [], "family_ids": [], "capability_ids": [],
            "expected_complete_card_gain": None, "non_harvest_reason": "Reuse the fixture owner.",
        }
        return declaration, history

    def test_successful_projection_is_reused_only_inside_one_scope(self):
        owner = self.owner
        path = owner._PROGRAM_PATH
        expected = owner._semantic_report_sha256(path, self.raw, json.loads(self.raw))
        with mock.patch.object(owner, "_git", wraps=owner._git) as read, mock.patch.object(
            owner, "_semantic_report_sha256", wraps=owner._semantic_report_sha256,
        ) as project:
            with owner._historical_semantic_projection_scope():
                for _ in range(3):
                    self.assertEqual(expected, owner._semantic_blob_sha256(
                        path, self.identity, repository=self.repository,
                    ))
            self.assertEqual(1, read.call_count)
            self.assertEqual(1, project.call_count)
            with owner._historical_semantic_projection_scope():
                owner._semantic_blob_sha256(path, self.identity, repository=self.repository)
            for _ in range(2):
                owner._semantic_blob_sha256(path, self.identity, repository=self.repository)
            self.assertEqual(4, read.call_count)
            self.assertEqual(4, project.call_count)

    def test_cache_separates_repository_blob_report_kind_and_projection_version(self):
        owner = self.owner
        other_repository = self.repository / "other"
        subprocess.run(["git", "init", "-q", str(other_repository)], check=True)
        self.store_blob(self.raw, repository=other_repository)
        changed = self.store_blob(stable_json({
            **json.loads(self.raw), "status_counts": {"exact": 2},
        }).encode("utf-8"))
        with owner._historical_semantic_projection_scope(), mock.patch.object(
            owner, "_git", wraps=owner._git,
        ) as read:
            original = owner._semantic_blob_sha256(owner._PROGRAM_PATH, self.identity, repository=self.repository)
            self.assertEqual(original, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, self.identity, repository=other_repository,
            ))
            self.assertNotEqual(original, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, changed, repository=self.repository,
            ))
            self.assertNotEqual(original, owner._semantic_blob_sha256(
                owner._ORACLE_PATH, self.identity, repository=self.repository,
            ))
            with mock.patch.object(owner, "_SEMANTIC_REPORT_PROJECTION_VERSION", 2):
                self.assertNotEqual(original, owner._semantic_blob_sha256(
                    owner._PROGRAM_PATH, self.identity, repository=self.repository,
                ))
            self.assertEqual(original, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, self.identity, repository=self.repository,
            ))
            self.assertEqual(5, read.call_count)

    def test_bounded_cache_leaves_uncached_results_unchanged(self):
        owner = self.owner
        with owner._historical_semantic_projection_scope(), mock.patch.object(
            owner, "_MAX_SEMANTIC_PROJECTIONS", 1,
        ), mock.patch.object(owner, "_git", wraps=owner._git) as read:
            first = owner._semantic_blob_sha256(owner._PROGRAM_PATH, self.identity, repository=self.repository)
            other = owner._semantic_blob_sha256(owner._ORACLE_PATH, self.identity, repository=self.repository)
            self.assertEqual(other, owner._semantic_blob_sha256(
                owner._ORACLE_PATH, self.identity, repository=self.repository,
            ))
            self.assertEqual(first, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, self.identity, repository=self.repository,
            ))
            self.assertEqual(3, read.call_count)

    def test_missing_blob_fallback_is_not_cached_or_allowed_without_a_receipt(self):
        owner = self.owner
        identity = {**self.identity, "git_blob_oid": "0" * 40}
        with owner._historical_semantic_projection_scope(), mock.patch.object(
            owner, "_git", wraps=owner._git,
        ) as read:
            self.assertEqual("f" * 64, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, identity, repository=self.repository,
            ))
            identity["semantic_sha256"] = "e" * 64
            self.assertEqual("e" * 64, owner._semantic_blob_sha256(
                owner._PROGRAM_PATH, identity, repository=self.repository,
            ))
            del identity["semantic_sha256"]
            with self.assertRaises(HarvestOutcomeHistoryError):
                owner._semantic_blob_sha256(owner._PROGRAM_PATH, identity, repository=self.repository)
            self.assertEqual(3, read.call_count)

    def test_invalid_blob_identity_still_fails_before_git(self):
        owner = self.owner
        with owner._historical_semantic_projection_scope(), mock.patch.object(owner, "_git") as read:
            with self.assertRaisesRegex(HarvestOutcomeHistoryError, "canonical Git blob"):
                owner._semantic_blob_sha256(
                    owner._PROGRAM_PATH, {**self.identity, "git_blob_oid": "invalid"},
                    repository=self.repository,
                )
            read.assert_not_called()

    def test_unavailable_cache_identity_preserves_uncached_projection(self):
        owner = self.owner
        expected = owner._semantic_report_sha256(owner._PROGRAM_PATH, self.raw, json.loads(self.raw))
        with owner._historical_semantic_projection_scope(), mock.patch.object(
            Path, "resolve", side_effect=OSError("Fixture path identity unavailable"),
        ), mock.patch.object(owner, "_git", wraps=owner._git) as read:
            for _ in range(2):
                self.assertEqual(expected, owner._semantic_blob_sha256(
                    owner._PROGRAM_PATH, self.identity, repository=self.repository,
                ))
            self.assertEqual(2, read.call_count)

    def test_malformed_reports_and_projection_failures_are_never_cached(self):
        owner = self.owner
        cases = [(owner._PROGRAM_PATH, b"["), (owner._ORACLE_PATH, b"[]"),
                 (owner._FRONTIER_PATH, gzip.compress(b"{}"))]
        for path, raw in cases:
            identity = self.store_blob(raw)
            identity.pop("semantic_sha256")
            with self.subTest(path=path, raw=raw), owner._historical_semantic_projection_scope(), mock.patch.object(
                owner, "_git", wraps=owner._git,
            ) as read:
                for _ in range(2):
                    with self.assertRaises(HarvestOutcomeHistoryError):
                        owner._semantic_blob_sha256(path, identity, repository=self.repository)
                self.assertEqual(2, read.call_count)

    def test_scope_is_discarded_after_an_exception(self):
        owner = self.owner
        with mock.patch.object(owner, "_git", wraps=owner._git) as read:
            with self.assertRaisesRegex(RuntimeError, "fixture stopped"):
                with owner._historical_semantic_projection_scope():
                    owner._semantic_blob_sha256(owner._PROGRAM_PATH, self.identity, repository=self.repository)
                    raise RuntimeError("fixture stopped")
            self.assertIsNone(owner._SEMANTIC_PROJECTIONS.get())
            owner._semantic_blob_sha256(owner._PROGRAM_PATH, self.identity, repository=self.repository)
            self.assertEqual(2, read.call_count)

    def test_validate_policy_command_reuses_projections_and_starts_fresh_each_call(self):
        from scripts import update_rules_scheduler

        owner = self.owner
        declaration, history = self.policy_fixture()
        catalog = _json("platform/rules-subsystems.json")
        catalog["work_selection"]["semantic_transition_declaration"] = declaration
        for relative, value in ((owner._RULES_SUBSYSTEMS_PATH, catalog), (owner._HISTORY_PATH, history)):
            destination = self.repository / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(stable_json(value), encoding="utf-8")
        with mock.patch.object(update_rules_scheduler, "ROOT", self.repository), mock.patch.object(
            update_rules_scheduler, "ORACLE_COMPILER_VERSION", declaration["compiler_version"],
        ), mock.patch("sys.argv", ["update_rules_scheduler.py", "--validate-policy"]), mock.patch.object(
            owner, "_git", wraps=owner._git,
        ) as read:
            self.assertEqual(0, update_rules_scheduler.main())
            self.assertEqual(2, read.call_count)
            self.assertEqual(0, update_rules_scheduler.main())
            self.assertEqual(4, read.call_count)
            self.assertIsNone(owner._SEMANTIC_PROJECTIONS.get())

    def test_public_validation_scopes_are_isolated_between_threads(self):
        from concurrent.futures import ThreadPoolExecutor

        owner = self.owner
        declaration, history = self.policy_fixture()

        def validate(_):
            owner.validate_semantic_transition_source_identity(declaration, history, repository=self.repository)
            return owner._SEMANTIC_PROJECTIONS.get()

        with mock.patch.object(owner, "_git", wraps=owner._git) as read, ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual([None, None], list(pool.map(validate, range(2))))
            self.assertEqual(4, read.call_count)

    def test_full_history_build_reuses_projections_without_changing_the_payload(self):
        owner = self.owner
        receipt = _synthetic_history_receipt()
        for path in owner._SEMANTIC_REPORT_PATHS:
            receipt["blobs"][path] = dict(self.identity)
        provenance = {
            "bundle_id": "bundle:projection-fixture", "candidate_ids": ["candidate:fixture"],
            "expected_complete_card_gain": None, "base_commit": "a" * 40, "head_commit": "b" * 40,
        }
        ledger = {"schema_version": owner.HARVEST_HISTORY_SCHEMA_VERSION,
                  "entries": [{**provenance, "head_receipt": owner._public_receipt(receipt)}],
                  "non_harvest_transitions": []}
        ledger["fingerprint"] = owner._hash(ledger)
        with mock.patch.object(owner, "_read_tracked_history", return_value=ledger), mock.patch.object(
            owner, "_worktree_receipt", return_value=receipt,
        ), mock.patch.object(owner, "_git", wraps=owner._git) as read:
            expected = owner.build_harvest_outcome_history.__wrapped__(self.repository, [provenance])
            self.assertEqual(4, read.call_count)
            read.reset_mock()
            actual = owner.build_harvest_outcome_history(self.repository, [provenance])
            self.assertEqual(2, read.call_count)
            self.assertEqual(expected, actual)
            self.assertEqual("current", actual["semantic_outcome_status"])
            self.assertIsNone(actual["pending_transition"])
            self.assertEqual(owner.HARVEST_HISTORY_ALGORITHM_VERSION, actual["algorithm_version"])


class TrackedHistorySnapshotTests(unittest.TestCase):
    def test_history_build_rejects_non_object_json_at_the_read_boundary(self):
        from scripts import harvest_outcome_history as owner

        for value in (None, [], "history", 1, True):
            with (
                self.subTest(value=value),
                mock.patch.object(Path, "read_text", return_value=json.dumps(value)),
                self.assertRaisesRegex(
                    HarvestOutcomeHistoryError, "Tracked harvest outcome history must be an object",
                ),
            ):
                owner.build_harvest_outcome_history(ROOT, [])

    def test_history_build_reuses_the_ledger_and_current_receipt(self):
        from scripts import harvest_outcome_history as owner

        prior = _synthetic_history_receipt()
        for identity in prior["blobs"].values():
            identity["semantic_sha256"] = identity["raw_sha256"]
        provenance = {
            "bundle_id": "bundle:history-snapshot-fixture",
            "candidate_ids": ["candidate:fixture"],
            "expected_complete_card_gain": None,
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
        }
        entry = {**provenance, "head_receipt": owner._public_receipt(prior)}
        ledger = {
            "schema_version": owner.HARVEST_HISTORY_SCHEMA_VERSION,
            "entries": [entry],
            "non_harvest_transitions": [],
        }
        ledger_text = stable_json({**ledger, "fingerprint": owner._hash(ledger)})
        current = deepcopy(prior)
        current["blobs"]["coverage/oracle-coverage-commander.json"][
            "semantic_sha256"
        ] = "b" * 64

        with (
            mock.patch.object(Path, "read_text", autospec=True, return_value=ledger_text) as tracked,
            mock.patch.object(owner, "_worktree_receipt", return_value=current) as receipt,
            mock.patch.object(owner, "_git", side_effect=HarvestOutcomeHistoryError("Blob unavailable")),
        ):
            with self.assertRaisesRegex(HarvestOutcomeHistoryError, "requires one transition declaration"):
                owner.build_harvest_outcome_history(ROOT, [provenance])
            tracked.assert_called_once_with(ROOT / owner._HISTORY_PATH, encoding="utf-8")
            receipt.assert_called_once_with(ROOT)

    def test_pending_projection_preserves_counts_and_legacy_hash_fallback(self):
        from scripts import harvest_outcome_history as owner

        receipt = _synthetic_history_receipt()
        for identity in receipt["blobs"].values():
            identity["semantic_sha256"] = identity["raw_sha256"]
        state = owner._worktree_semantic_state(ROOT, receipt=receipt)
        self.assertEqual(
            {
                "oracle_exact_cards": 3,
                "trusted_card_programs": 1,
                "capability_closed_card_programs": 1,
                "oracle_material_residuals": 0,
                "card_program_material_residuals": 0,
                "card_program_ability_records": 3,
                "hard_construction_failures": 0,
            },
            state["support_counts"],
        )
        frontier = "coverage/card-unlock-frontier.json.gz"
        del receipt["blobs"][frontier]["semantic_sha256"]
        self.assertTrue(owner._pending_matches_receipt(state, receipt))
        state["support_counts"]["trusted_card_programs"] += 1
        self.assertFalse(owner._pending_matches_receipt(state, receipt))
        self.assertEqual(1, receipt["trusted_programs"])


class NonHarvestSupersessionTests(unittest.TestCase):
    def proposals(self):
        base = _synthetic_history_receipt()

        def proposal(previous, identity, marker):
            head = deepcopy(previous)
            head["compiler_version"] = "oracle-ir-v" + str(identity)
            for path in ("coverage/card-program-coverage-commander.json", "coverage/oracle-coverage-commander.json"):
                head["blobs"][path]["raw_sha256"] = marker*64
                head["blobs"][path]["semantic_sha256"] = marker*64
            declaration = validated_semantic_transition_declaration({
                "transition_id":"fixture-unpublished-"+str(identity),
                "compiler_version":head["compiler_version"], "bundle_id":None,
                "candidate_ids":[],"family_ids":[],"capability_ids":[],
                "expected_complete_card_gain":None,
                "non_harvest_reason":"Revise one unpublished compiler proposal without increasing support.",
            })
            return head, _non_harvest_content_entry(declaration, base=previous, head=head)
        first, row1 = proposal(base, 990, "b")
        second, row2 = proposal(first, 991, "c")
        return base, first, second, row1, row2

    def test_only_checkpoint_bound_unpublished_chain_can_be_superseded(self):
        from scripts.harvest_outcome_history import _superseded_non_harvest_ids

        base, first, latest, row1, row2 = self.proposals()
        result = _superseded_non_harvest_ids([row1,row2], latest=latest,
            durable=base, checkpoint=latest, landed_ids=set())
        self.assertEqual({row1["transition_id"],row2["transition_id"]}, result)
        self.assertEqual(set(), _superseded_non_harvest_ids([row1,row2],
            latest=base, durable=base, checkpoint=latest, landed_ids=set()))
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "source checkpoint"):
            _superseded_non_harvest_ids([row1,row2], latest=latest,
                durable=base, checkpoint=first, landed_ids=set())

    def test_landed_and_unanchored_receipts_remain_fail_closed(self):
        from scripts.harvest_outcome_history import _superseded_non_harvest_ids

        base, first, latest, row1, row2 = self.proposals()
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "durable main"):
            _superseded_non_harvest_ids([row1,row2], latest=latest,
                durable=base, checkpoint=latest, landed_ids={row1["transition_id"]})
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "durable main"):
            _superseded_non_harvest_ids([row2], latest=latest,
                durable=base, checkpoint=latest, landed_ids=set())


class AdmissionRecoveryHistoryTests(unittest.TestCase):
    recovered, unresolved, retained = _HISTORY_FIXTURE_CARD_IDS

    def setUp(self):
        self.base = _synthetic_history_receipt()
        self.head = deepcopy(self.base)
        self.head["compiler_version"] = "oracle-ir-v2"
        self.head["card_program_status_counts"] = {"untrusted": 1, "trusted": 2}
        self.head["trusted_programs"] = self.head["capability_closed_programs"] = 2
        self.head["_card_states"][self.recovered] = ("exact", "trusted", "capability_closed")
        self.frontier_path = "coverage/card-unlock-frontier.json.gz"
        self.head["blobs"][self.frontier_path] = {"git_blob_oid": "b" * 40, "raw_sha256": "b" * 64}
        self.declaration = {
            "transition_id": "fixture-admission-recovery",
            "compiler_version": "oracle-ir-v2",
            "bundle_id": None,
            "candidate_ids": [],
            "family_ids": [],
            "capability_ids": [],
            "expected_complete_card_gain": None,
            "non_harvest_reason": "Restore admission to a previously compiled exact program.",
            ADMISSION_RECOVERY_IDS: [self.recovered],
        }

    def test_existing_exact_program_recovery_binds_to_both_receipts(self):
        declaration = validated_semantic_transition_declaration(self.declaration)
        entry = _non_harvest_content_entry(declaration, base=self.base, head=self.head)
        self.assertEqual([self.recovered], entry[ADMISSION_RECOVERY_IDS])
        self.assertEqual(1, entry["actual_capability_closed_card_gain"])
        self.assertEqual(0, entry["actual_exact_ability_gain"])
        self.assertEqual(entry, _validate_non_harvest_content_entry(entry))
        _validate_non_harvest_history([entry])
        history = {
            "entries": [{"head_receipt": entry["base_receipt"]}],
            "non_harvest_transitions": [entry],
        }
        validate_semantic_transition_source_identity(self.declaration, history)
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "scope is immutable"):
            validate_semantic_transition_source_identity(
                {**self.declaration, ADMISSION_RECOVERY_IDS: [self.unresolved]}, history,
            )
        with mock.patch("scripts.tooling_io.subprocess.run") as read_blob:
            self.assertIsNone(_measurement_frontier_before_non_harvest_updates(
                history, outcome_base_oid="b" * 40, expected_fingerprint="original-prediction",
            ))
        read_blob.assert_not_called()

    def test_admission_recovery_rejects_other_changes_and_malformed_scope(self):
        for scope in ([], [self.recovered, self.recovered], ["not-an-oracle-id"]):
            with self.subTest(scope=scope), self.assertRaises(HarvestOutcomeHistoryError):
                validated_semantic_transition_declaration({**self.declaration, ADMISSION_RECOVERY_IDS: scope})
        with self.assertRaises(HarvestOutcomeHistoryError):
            validated_semantic_transition_declaration({**self.declaration, "bundle_id": "bundle:feature"})
        declaration = validated_semantic_transition_declaration(
            {**self.declaration, ADMISSION_RECOVERY_IDS: [self.unresolved]},
        )
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "exactly the declared"):
            _non_harvest_content_entry(declaration, base=self.base, head=self.head)
        declaration = validated_semantic_transition_declaration(self.declaration)
        changed_carriers = dict(self.head["_ability_carriers"])
        changed_carriers[(self.recovered, "front", "spell:1")] = ("exact", "new-result", "spell", True)
        lost_support = dict(self.head["_card_states"])
        lost_support[self.retained] = ("exact", "untrusted", "unresolved")
        incomplete_base = dict(self.base["_card_states"])
        incomplete_base[self.recovered] = ("partial", "untrusted", "unresolved")
        for change in (
            {"_ability_carriers": changed_carriers},
            {"_card_states": lost_support},
            {"oracle_material_residuals": 1},
            {"hard_construction_failures": 1},
            {"card_data_snapshot": {"oracle_source_sha256": "b" * 64}},
        ):
            with self.subTest(fields=tuple(change)), self.assertRaises(HarvestOutcomeHistoryError):
                _non_harvest_content_entry(declaration, base=self.base, head={**self.head, **change})
        with self.assertRaises(HarvestOutcomeHistoryError):
            _non_harvest_content_entry(
                declaration, base={**self.base, "_card_states": incomplete_base}, head=self.head,
            )

    def test_catalog_refresh_requires_both_pins_and_leaves_support_unscored(self):
        self.base["card_data_snapshot"]["rulings_source_sha256"] = "c" * 64
        self.head["card_data_snapshot"] = {
            "oracle_source_sha256": "b" * 64,
            "rulings_source_sha256": "d" * 64,
        }
        self.head["cards_considered"] += 1
        declaration = deepcopy(self.declaration)
        del declaration[ADMISSION_RECOVERY_IDS]
        declaration["non_harvest_reason"] = "Rebase coverage on the new pinned catalog."
        declaration[CATALOG_SNAPSHOT_CHANGE] = {
            "base": self.base["card_data_snapshot"],
            "head": self.head["card_data_snapshot"],
        }
        validated = validated_semantic_transition_declaration(declaration)
        entry = _non_harvest_content_entry(validated, base=self.base, head=self.head)
        self.assertIsNone(entry["actual_complete_card_gain"])
        self.assertIsNone(entry["executable_trust_transitions"])
        self.assertEqual(entry, _validate_non_harvest_content_entry(entry))
        _validate_non_harvest_history([entry])

        altered = {**entry, "actual_complete_card_gain": 3}
        altered["entry_fingerprint"] = hashlib.sha256(stable_json({
            key: value for key, value in altered.items() if key != "entry_fingerprint"
        }).encode("utf-8")).hexdigest()
        with self.assertRaises(WorkSelectionError):
            _validate_non_harvest_history([altered])

        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "both pinned source identities"):
            _non_harvest_content_entry(validated, base=self.head, head=self.base | {
                "compiler_version": self.head["compiler_version"],
            })
        with self.assertRaises(HarvestOutcomeHistoryError):
            validated_semantic_transition_declaration({**declaration, ADMISSION_RECOVERY_IDS: [self.recovered]})
        without_declaration = dict(declaration)
        del without_declaration[CATALOG_SNAPSHOT_CHANGE]
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "identity is inconsistent"):
            _non_harvest_content_entry(
                validated_semantic_transition_declaration(without_declaration),
                base=self.base, head=self.head,
            )

    def test_pending_admission_recovery_preserves_the_declared_scope(self):
        current = {
            "compiler_version": "oracle-ir-v2",
            "card_program_schema_version": 1,
            "semantic_receipt_sha256": {
                path: "a" * 64 for path in (
                    self.frontier_path,
                    "coverage/card-program-coverage-commander.json",
                    "coverage/oracle-coverage-commander.json",
                )
            },
            "support_counts": {
                "oracle_exact_cards": 3,
                "trusted_card_programs": 2,
                "capability_closed_card_programs": 2,
                "oracle_material_residuals": 0,
                "card_program_material_residuals": 0,
                "card_program_ability_records": 3,
                "hard_construction_failures": 0,
            },
        }
        pending = _pending_transition(self.declaration, current=current)
        _validate_pending_transition(pending)
        self.assertEqual(
            validated_semantic_transition_declaration(self.declaration),
            _pending_non_harvest_declaration(pending),
        )


class DurableReportReceiptTests(unittest.TestCase):
    def test_recorded_measurement_recovers_only_its_exact_artifact_only_frontier(self):
        import hashlib
        from scripts import harvest_outcome_history as history
        from scripts import update_work_selection_cohort_measurements as owner

        base, oid, fingerprint = "b" * 40, "a" * 40, "d" * 64
        raw = gzip.compress(json.dumps({"fingerprint": fingerprint}).encode(), mtime=0)
        path = "coverage/card-unlock-frontier.json.gz"
        blob = {"git_blob_oid": oid, "raw_sha256": hashlib.sha256(raw).hexdigest()}
        entry = {"transition_id": "measured", "measurement_frontier_fingerprint": fingerprint,
                 "base_receipt": {"blobs": {path: blob}}}
        absent = SimpleNamespace(returncode=1, stdout=b"")
        present = SimpleNamespace(returncode=0, stdout=b"")
        archive = Path("verified.zip")

        def recover(row, source, bundle=archive):
            with (
                _cohort_environment(HARVEST_HISTORY_BASE_SHA=base, GITHUB_REPOSITORY="org/repo"),
                mock.patch.object(owner, "read_json", return_value={"entries": [row]}),
                mock.patch.object(owner, "run_git", side_effect=[absent, present]),
                mock.patch.object(owner, "_remote_git_blob", return_value=None),
                mock.patch.object(history, "durable_report_blobs", return_value={path: source}) as read,
            ):
                result = owner._source_checkpoint_frontier("measured", base_bundle=bundle)
                read.assert_called_once_with(owner.ROOT, base, base_bundle=bundle)
                return result

        for bundle in (archive, None):
            self.assertEqual({"fingerprint": fingerprint}, recover(entry, (oid, raw), bundle))
        for different in (("c" * 40, raw), (oid, raw + b"changed")):
            with self.assertRaisesRegex(ValueError, "recorded base blob"):
                recover(entry, different)
        changed = {**entry, "measurement_frontier_fingerprint": "e" * 64}
        with self.assertRaisesRegex(ValueError, "base-frontier identity"):
            recover(changed, (oid, raw))

    def test_local_finalizer_archive_is_scoped_and_checked_by_the_standard_reader(self):
        from scripts import harvest_outcome_history as history
        from scripts.cloud_generated_artifacts import CloudGeneratedArtifactError

        base = "d" * 40
        blobs = {p: {"raw_sha256": "f" * 64} for p, _ in history._report_specs()}
        entry = {"head_receipt": {"blobs": blobs}}
        ledger = dict(schema_version=history.HARVEST_HISTORY_SCHEMA_VERSION,
                      algorithm_version=history.HARVEST_HISTORY_ALGORITHM_VERSION,
                      semantic_outcome_status="current", pending_transition=None,
                      entries=[entry], non_harvest_transitions=[])
        raw = stable_json({**ledger, "fingerprint": history._hash(ledger)}).encode()
        env = {"HARVEST_HISTORY_BASE_SHA": base, "HARVEST_HISTORY_BASE_BUNDLE": "local.zip"}
        with (
            mock.patch.object(history, "os", SimpleNamespace(environ=env)),
            mock.patch.object(history, "_git", side_effect=[b"", b"", raw, b"", raw]),
            mock.patch.object(history, "_validate_content_entry", return_value=entry),
            mock.patch("scripts.cloud_generated_artifacts.read_bundle_reports",
                       side_effect=CloudGeneratedArtifactError("invalid archive")) as read,
        ):
            with self.assertRaisesRegex(HarvestOutcomeHistoryError, "exact generated bundle"):
                history.durable_report_blobs(ROOT, "c" * 40, base_bundle=None)
            read.assert_not_called()
            for explicit in (None, Path("explicit.zip")):
                with self.assertRaisesRegex(HarvestOutcomeHistoryError, "invalid archive"):
                    history.durable_report_blobs(ROOT, base, base_bundle=explicit)
                self.assertEqual(read.call_args.kwargs["archive"], explicit or Path("local.zip"))
                self.assertEqual(read.call_args.kwargs["expected_commit"], base)
                self.assertIsNone(read.call_args.kwargs["repository"])

    def test_artifact_base_rejects_pending_or_unsupported_committed_history(self):
        from scripts import harvest_outcome_history as owner

        ledger = {
            "schema_version": owner.HARVEST_HISTORY_SCHEMA_VERSION,
            "algorithm_version": owner.HARVEST_HISTORY_ALGORITHM_VERSION,
            "semantic_outcome_status": "current",
            "pending_transition": None,
            "entries": [{}],
            "non_harvest_transitions": [],
        }
        for invalid in (
            {**ledger, "semantic_outcome_status": "pending"},
            {**ledger, "pending_transition": {}},
            {**ledger, "algorithm_version": "unsupported"},
            {key: value for key, value in ledger.items() if key != "pending_transition"},
        ):
            with (
                self.subTest(ledger=invalid),
                mock.patch.object(owner, "_git", side_effect=[
                    b"", stable_json({**invalid, "fingerprint": owner._hash(invalid)}).encode("utf-8"),
                ]),
                mock.patch("scripts.cloud_generated_artifacts.read_bundle_reports") as read_bundle,
            ):
                with self.assertRaisesRegex(HarvestOutcomeHistoryError, "malformed or pending"):
                    owner._durable_report_receipt(ROOT, "a" * 40, base_bundle=Path("unused.zip"))
                read_bundle.assert_not_called()

    def test_artifact_base_rejects_contradictory_tracked_report(self):
        from scripts import harvest_outcome_history as owner

        path = "coverage/card-program-coverage-commander.json"
        entry = {
            "head_receipt": {
                "blobs": {path: {"git_blob_oid": "a" * 40, "raw_sha256": "b" * 64}},
            },
        }
        ledger = {
            "schema_version": owner.HARVEST_HISTORY_SCHEMA_VERSION,
            "algorithm_version": owner.HARVEST_HISTORY_ALGORITHM_VERSION,
            "semantic_outcome_status": "current",
            "pending_transition": None,
            "entries": [entry],
            "non_harvest_transitions": [],
        }
        with (
            mock.patch.object(owner, "_git", side_effect=[
                (path + "\0").encode("utf-8"),
                stable_json({**ledger, "fingerprint": owner._hash(ledger)}).encode("utf-8"),
            ]),
            mock.patch.object(owner, "_validate_content_entry", return_value=entry) as validate,
            mock.patch.object(owner, "_blobs", return_value={path: ("c" * 40, b"mismatch")}),
            mock.patch("scripts.cloud_generated_artifacts.read_bundle_reports") as read_bundle,
        ):
            with self.assertRaisesRegex(HarvestOutcomeHistoryError, "contradicts the committed identity"):
                owner._durable_report_receipt(ROOT, "a" * 40, base_bundle=Path("unused.zip"))
            validate.assert_called_once_with(entry)
            read_bundle.assert_not_called()


class NonHarvestTransitionBaseTests(unittest.TestCase):
    def _history_bytes(self, owner):
        unsigned = {
            "schema_version": owner.HARVEST_HISTORY_SCHEMA_VERSION,
            "non_harvest_transitions": [],
        }
        return stable_json({**unsigned, "fingerprint": owner._hash(unsigned)}).encode("utf-8")

    def test_untracked_head_without_bundle_fails_closed(self):
        from scripts import harvest_outcome_history as owner

        tip = "b" * 40
        head = "c" * 40
        history_raw = self._history_bytes(owner)
        with (
            mock.patch.object(owner, "_semantic_receipts_match", return_value=False),
            mock.patch.object(owner, "_durable_main_tip", return_value=tip),
            mock.patch.object(owner, "_git", side_effect=[
                history_raw,
                (head + "\n").encode("utf-8"),
                b"",
            ]),
            mock.patch.object(owner, "_receipt") as receipt,
            mock.patch.object(owner, "_durable_report_receipt") as durable_receipt,
        ):
            with self.assertRaisesRegex(
                HarvestOutcomeHistoryError,
                r"untracked.*storage: artifact.*exact-HEAD bundle",
            ):
                owner._non_harvest_transition_base(
                    ROOT, latest={"id": "latest"}, durable={"id": "durable"}, rows=[],
                )
            receipt.assert_not_called()
            durable_receipt.assert_not_called()

    def test_tracked_head_uses_receipt_and_prunes_superseded_rows(self):
        from scripts import harvest_outcome_history as owner

        tip = "b" * 40
        head = "c" * 40
        paths = tuple(path for path, _compressed in owner._report_specs())
        ls_tree_out = ("\0".join(paths) + "\0").encode("utf-8")
        checkpoint = {"id": "checkpoint"}
        rows = [
            {"transition_id": "keep-1"},
            {"transition_id": "drop-1"},
        ]
        seen_rows = []

        def fake_superseded(arg_rows, **kwargs):
            seen_rows.append(list(arg_rows))
            self.assertEqual(
                {
                    "latest": {"id": "latest"},
                    "durable": durable,
                    "checkpoint": checkpoint,
                    "landed_ids": set(),
                    "repository": ROOT,
                },
                kwargs,
            )
            return {"drop-1"}

        durable = {"id": "durable"}
        with (
            mock.patch.object(owner, "_semantic_receipts_match", return_value=False),
            mock.patch.object(owner, "_durable_main_tip", return_value=tip),
            mock.patch.object(owner, "_git", side_effect=[
                self._history_bytes(owner),
                (head + "\n").encode("utf-8"),
                ls_tree_out,
            ]),
            mock.patch.object(owner, "_receipt", return_value=checkpoint) as receipt,
            mock.patch.object(owner, "_durable_report_receipt") as durable_receipt,
            mock.patch.object(
                owner, "_superseded_non_harvest_ids", side_effect=fake_superseded,
            ) as superseded,
        ):
            result = owner._non_harvest_transition_base(
                ROOT, latest={"id": "latest"}, durable=durable, rows=rows,
            )
            self.assertIs(durable, result)
            self.assertEqual([{"transition_id": "keep-1"}], rows)
            receipt.assert_called_once_with(ROOT, head)
            durable_receipt.assert_not_called()
            superseded.assert_called_once()
            self.assertEqual(
                [[{"transition_id": "keep-1"}, {"transition_id": "drop-1"}]],
                seen_rows,
            )

    def test_untracked_head_with_bundle_delegates_to_durable_report_receipt(self):
        from scripts import harvest_outcome_history as owner

        tip = "b" * 40
        head = "c" * 40
        bundle_path = Path("checkpoint-bundle.zip")
        checkpoint = {"id": "bundle-checkpoint"}
        rows = [{"transition_id": "drop-1"}]
        with (
            mock.patch.object(owner, "_semantic_receipts_match", return_value=False),
            mock.patch.object(owner, "_durable_main_tip", return_value=tip),
            mock.patch.object(owner, "_git", side_effect=[
                self._history_bytes(owner),
                (head + "\n").encode("utf-8"),
                b"",
            ]),
            mock.patch.object(owner, "_receipt") as receipt,
            mock.patch.object(
                owner, "_durable_report_receipt", return_value=checkpoint,
            ) as durable_receipt,
            mock.patch.object(
                owner, "_superseded_non_harvest_ids", return_value={"drop-1"},
            ) as superseded,
        ):
            durable = {"id": "durable"}
            result = owner._non_harvest_transition_base(
                ROOT,
                latest={"id": "latest"},
                durable=durable,
                rows=rows,
                checkpoint_bundle=bundle_path,
            )
            self.assertIs(durable, result)
            self.assertEqual([], rows)
            durable_receipt.assert_called_once_with(
                ROOT, head, base_bundle=bundle_path,
            )
            receipt.assert_not_called()
            superseded.assert_called_once()


class CohortPrefilterTests(unittest.TestCase):
    def test_cohort_record_lookup_preserves_falsey_records_and_missing_errors(self):
        from scripts import work_selection_cohort_measurements as measurements

        records = mock.Mock()
        records.get.return_value = {}
        self.assertIs(records.get.return_value,
                      measurements._pinned_cohort_record(records, "fixture:empty"))
        records.get.assert_called_once_with("fixture:empty")
        for records in ({}, {"fixture:missing": None}):
            with self.subTest(records=records), self.assertRaisesRegex(
                measurements.WorkSelectionCohortMeasurementError,
                "^Cohort measurement lacks pinned card fixture:missing$",
            ):
                measurements._pinned_cohort_record(records, "fixture:missing")

    def test_cohort_floor_preserves_threshold_order_and_disjunction(self):
        from scripts import work_selection_cohort_measurements as measurements

        fields = ("minimum_complete_card_gain", "minimum_exact_ability_gain",
                  "minimum_material_residual_reduction")
        limits = dict(zip(fields, ("5", "8", "13")))
        for gains, expected in (((5, 0, 0), True), ((0, 8, 0), True),
                                ((0, 0, 13), True), ((4, 7, 12), False)):
            with self.subTest(gains=gains):
                self.assertIs(expected, measurements._cohort_reaches_floor(limits, *gains))
        self.assertTrue(measurements._cohort_reaches_floor({fields[0]: "5"}, 5, 0, 0))
        self.assertTrue(measurements._cohort_reaches_floor(
            {fields[0]: "5", fields[1]: "8"}, 4, 8, 0))
        with self.assertRaises(KeyError) as error:
            measurements._cohort_reaches_floor({}, 99, 99, 99)
        self.assertEqual((fields[0],), error.exception.args)
        with self.assertRaises(ValueError):
            measurements._cohort_reaches_floor({fields[0]: "invalid"}, 99, 99, 99)

    def test_cohort_node_index_keeps_all_faces_last_duplicate_and_live_compiler(self):
        from scripts import work_selection_cohort_measurements as measurements

        first = SimpleNamespace(node_id="same", exact=True)
        unresolved = SimpleNamespace(node_id="unresolved", exact=False)
        last = SimpleNamespace(node_id="same", exact=False)
        compiled = SimpleNamespace(faces=(SimpleNamespace(nodes=(first, unresolved)),
                                          SimpleNamespace(nodes=(last,))))
        record, registry = object(), object()
        with mock.patch.object(measurements, "compile_oracle_card", return_value=compiled) as compile_card:
            actual, nodes = measurements._compile_cohort_nodes(record, registry)
            compile_card.assert_called_once_with(record, capability_registry=registry,
                                                 capability_profile="commander_review")
        self.assertIs(compiled, actual)
        self.assertEqual(["same", "unresolved"], list(nodes))
        self.assertIs(last, nodes["same"])
        self.assertIs(unresolved, nodes["unresolved"])
        error = RuntimeError("compile failed before indexing")
        with mock.patch.object(measurements, "compile_oracle_card", side_effect=error):
            with self.assertRaises(RuntimeError) as raised:
                measurements._compile_cohort_nodes(record, registry)
        self.assertIs(error, raised.exception)

    def record(self):
        return CardRecord(
            oracle_id="fixture:cohort-cache", name="Cohort Cache Witness",
            mana_cost="{R}", mana_value=1, type_line="Instant",
            oracle_text="Cohort Cache Witness deals 3 damage to any target.",
            power=None, toughness=None, loyalty=None, defense=None,
            colors=("R",), color_identity=("R",), keywords=(), produced_mana=(),
            layout="normal", released_at="2026-01-01", legalities={"commander":"legal"},
            faces=(), raw={},
        )

    def test_cohort_builder_validates_shared_inputs_once_and_refreshes_next_call(self):
        from scripts import work_selection_cohort_measurements as measurements
        from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
        from quorune.rules.evidence import _VALIDATION_REGISTRY

        record = self.record()
        arguments = dict(frontier={}, bundle_policies=[
            {"bundle_id": "bundle:first", "measurement_probe_id": "fixture"},
            {"bundle_id": "bundle:second", "measurement_probe_id": "fixture"},
        ], cards_by_oracle_id={}, coverage={}, cohort_fingerprints={
            "bundle:first": "first", "bundle:second": "second"})
        def measure(**kwargs):
            registry = load_default_capability_registry()
            return measurements.compile_oracle_card(record, capability_registry=registry,
                capability_profile="commander_review").to_dict()
        with mock.patch.object(measurements, "_measurement", side_effect=measure), mock.patch.object(
            CapabilityRegistry, "from_path", wraps=CapabilityRegistry.from_path
        ) as loader:
            first = measurements.build_work_selection_cohort_measurements(**arguments)
            self.assertEqual(first["measurements"][0], first["measurements"][1])
            self.assertEqual(1, loader.call_count)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            second = measurements.build_work_selection_cohort_measurements(**arguments)
            self.assertEqual(first, second)
            self.assertEqual(2, loader.call_count)
        self.assertIsNone(_VALIDATION_REGISTRY.get())

    def test_cohort_compilation_reuses_content_without_sharing_mutable_results(self):
        from scripts import cohort_compilation as compilation
        from quorune.rules.capabilities import load_default_capability_registry

        record = self.record()
        registry = load_default_capability_registry()
        arguments = dict(capability_registry=registry, capability_profile="commander_review")
        original = compilation._compile_oracle_card
        with mock.patch.object(compilation, "_compile_oracle_card", wraps=original) as compiler:
            with compilation.cohort_compilation_snapshot():
                first = compilation.compile_cohort_card(record, **arguments)
                expected = first.to_dict()
                first.faces[0].nodes[0].effects[0]["fixture_mutation"] = True
                second = compilation.compile_cohort_card(replace(record, raw={}), **arguments)
                self.assertEqual(expected, second.to_dict())
                with compilation.cohort_compilation_snapshot():
                    self.assertEqual(expected, compilation.compile_cohort_card(record, **arguments).to_dict())
                self.assertEqual(1, compiler.call_count)
            self.assertIsNone(compilation._COMPILATIONS.get())
            compilation.compile_cohort_card(record, **arguments)
            with compilation.cohort_compilation_snapshot():
                compilation.compile_cohort_card(record, **arguments)
            self.assertEqual(3, compiler.call_count)

    def test_cohort_compilation_distinguishes_source_registry_profile_and_mechanics(self):
        from scripts import cohort_compilation as compilation
        from quorune.rules.capabilities import load_default_capability_registry

        record = self.record()
        registry = load_default_capability_registry()
        other_registry = load_default_capability_registry()
        arguments = dict(capability_registry=registry, capability_profile="commander_review")
        original = compilation._compile_oracle_card
        with mock.patch.object(compilation, "_compile_oracle_card", wraps=original) as compiler:
            with compilation.cohort_compilation_snapshot():
                compilation.compile_cohort_card(record, **arguments)
                record.raw["new_input"] = "current"
                compilation.compile_cohort_card(record, **arguments)
                changed = replace(record, oracle_text="Draw a card.")
                compilation.compile_cohort_card(changed, **arguments)
                changed = replace(changed, faces=({"name": record.name, "type_line": "Instant",
                    "oracle_text": "You gain 2 life.", "mana_cost": "{R}"},))
                compilation.compile_cohort_card(changed, **arguments)
                compilation.compile_cohort_card(record, **{**arguments, "capability_profile": "traditional"})
                compilation.compile_cohort_card(record, **{**arguments, "capability_registry": other_registry})
                compilation.compile_cohort_card(record, trusted_mechanics=("cr-120-damage",), **arguments)
                self.assertEqual(7, compiler.call_count)
                with mock.patch.object(type(registry), "evidence_fingerprint",
                                       new_callable=mock.PropertyMock, return_value="0" * 64):
                    compilation.compile_cohort_card(record, **arguments)
                self.assertEqual(8, compiler.call_count)
                with mock.patch.object(compilation, "_compile_oracle_card", wraps=original) as changed_compiler:
                    compilation.compile_cohort_card(record, **arguments)
                    changed_compiler.assert_called_once()

    def test_cohort_compilation_failures_clear_scope_and_do_not_cache_failed_compiles(self):
        from scripts import cohort_compilation as compilation
        from scripts import work_selection_cohort_measurements as measurements
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.evidence import CapabilityEvidenceError, _VALIDATION_REGISTRY

        record = self.record()
        registry = load_default_capability_registry()
        arguments = dict(capability_registry=registry, capability_profile="commander_review")
        original = compilation._compile_oracle_card
        result = original(record, **arguments)
        with mock.patch.object(compilation, "_compile_oracle_card",
                               side_effect=[RuntimeError("compiler failed"), result]) as compiler:
            with compilation.cohort_compilation_snapshot():
                with self.assertRaisesRegex(RuntimeError, "compiler failed"):
                    compilation.compile_cohort_card(record, **arguments)
                self.assertEqual(result, compilation.compile_cohort_card(record, **arguments))
                self.assertEqual(2, compiler.call_count)
        builder_arguments = dict(frontier={}, bundle_policies=[{
            "bundle_id": "bundle:fixture", "measurement_probe_id": "fixture"}],
            cards_by_oracle_id={}, coverage={}, cohort_fingerprints={"bundle:fixture": "fixture"})
        with mock.patch.object(measurements, "_measurement", side_effect=RuntimeError("probe failed")):
            with self.assertRaisesRegex(RuntimeError, "probe failed"):
                measurements.build_work_selection_cohort_measurements(**builder_arguments)
        self.assertIsNone(compilation._COMPILATIONS.get())
        self.assertIsNone(_VALIDATION_REGISTRY.get())
        with mock.patch('quorune.rules.evidence.validate_capability_evidence_index',
                        side_effect=CapabilityEvidenceError("changed evidence")):
            with self.assertRaisesRegex(CapabilityEvidenceError, "changed evidence"):
                with compilation.cohort_compilation_snapshot():
                    load_default_capability_registry()
        self.assertIsNone(compilation._COMPILATIONS.get())
        self.assertIsNone(_VALIDATION_REGISTRY.get())
        with compilation.cohort_compilation_snapshot():
            self.assertEqual(result, compilation.compile_cohort_card(record, **{
                **arguments, "capability_registry": load_default_capability_registry()}))

    def test_source_pronoun_prefilter_skips_only_grammar_already_excluded(self):
        from scripts import work_selection_cohort_measurements as measurements

        record = replace(self.record(), oracle_text="When this creature enters, you gain 2 life.")
        ability = {"face_id":"front", "ability_id":"a1", "source_line":1,
                   "status":"unresolved", "blockers":{"canonical_family_ids":["fixture:family"]}}
        arguments = dict(frontier={"cards":[{"oracle_id":record.oracle_id,"abilities":[ability]}]},
            bundle_id="bundle:fixed-source-pronoun-damage-triggers",
            probe_id="fixed-source-pronoun-damage-trigger-existing-owner-v1",
            member_ids={"fixture:family"}, cards_by_oracle_id={record.oracle_id:record},
            coverage={"minimum_complete_card_gain":50,"minimum_exact_ability_gain":100,
                      "minimum_material_residual_reduction":100}, cohort_fingerprint="fixture")
        with mock.patch.object(measurements, "compile_oracle_card", side_effect=AssertionError("unneeded compilation")):
            self.assertEqual(0, measurements._fixed_source_pronoun_damage_trigger_measurement(**arguments)["exact_ability_gain"])
        accepted = replace(record, oracle_text="When this creature enters, it deals 1 damage to any target.")
        node = SimpleNamespace(node_id="a1", exact=True, event="permanent.enter.self")
        compiled = SimpleNamespace(faces=[SimpleNamespace(nodes=[node])], status="exact")
        with mock.patch.object(measurements, "compile_oracle_card", return_value=compiled) as compiler:
            measured = measurements._fixed_source_pronoun_damage_trigger_measurement(
                **{**arguments, "cards_by_oracle_id":{record.oracle_id:accepted}}
            )
            self.assertEqual(1, measured["complete_card_gain"])
            compiler.assert_called_once()

    def test_target_set_prefilter_retains_counts_contexts_faces_and_whitespace(self):
        from scripts import work_selection_cohort_measurements as measurements
        from quorune.compiler.fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template

        record = self.record()
        ability = {"face_id":"front", "ability_id":"a1", "status":"unresolved",
                   "blockers":{"canonical_family_ids":["fixture:family"]}}
        arguments = dict(frontier={"cards":[{"oracle_id":record.oracle_id,"abilities":[ability]}]},
            bundle_id="bundle:fixed-homogeneous-target-sets", probe_id="fixture",
            member_ids={"fixture:family"}, cards_by_oracle_id={record.oracle_id:record},
            coverage={"minimum_complete_card_gain":50,"minimum_exact_ability_gain":100,
                      "minimum_material_residual_reduction":100}, cohort_fingerprint="fixture")
        compiled = SimpleNamespace(faces=[], status="unresolved")
        with mock.patch.object(measurements, "compile_oracle_card", return_value=compiled) as compiler:
            for count in ("two", "three", "four", "five", "six", "up to two", "one or two"):
                body = f"Destroy {count} target creatures."
                self.assertIsNotNone(fixed_homogeneous_target_set_effect_template(body))
                for text in (body, "{T}: " + body, "When this creature enters, " + body,
                             body.replace(" target ", "\n target\t")):
                    compiler.reset_mock()
                    measurements._fixed_homogeneous_target_set_measurement(
                        **{**arguments, "cards_by_oracle_id":{record.oracle_id:replace(record, oracle_text=text)}}
                    )
                    compiler.assert_called_once()
            compiler.reset_mock()
            measurements._fixed_homogeneous_target_set_measurement(**arguments)
            compiler.assert_not_called()
            compiler.reset_mock()
            measurements._fixed_homogeneous_target_set_measurement(
                **{**arguments, "cards_by_oracle_id":{record.oracle_id:replace(record,
                    faces=({"oracle_text":"Untap two other target creatures."},))}}
            )
            compiler.assert_called_once()

    def test_controller_measurement_reuses_read_only_registry_and_preserves_full_binding(self):
        from scripts import controller_program_measurement as measurements
        from quorune.semantics import SemanticRegistry
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        records = tuple(replace(self.record(), oracle_id=f"fixture:controller-{i}", oracle_text=text)
            for i,text in enumerate(("Draw a card.", "You gain 2 life.", "Draw a card.\nThe moon remembers this spell.")))
        cards = []
        for record in records:
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
            cards.append({"oracle_id":record.oracle_id, "oracle_ir_status":"partial", "abilities":[
                {"face_id":face.face_id, "ability_id":node.node_id, "status":"lowerable_untrusted", "residuals":[]}
                for face in ir.faces for node in face.nodes
            ]})
        arguments = dict(frontier={"cards":cards}, bundle_id="bundle:controller-program-composition",
            probe_id=measurements.PROBE_ID, cards_by_oracle_id={r.oracle_id:r for r in records},
            coverage={"minimum_complete_card_gain":50,"minimum_exact_ability_gain":100,
                      "minimum_material_residual_reduction":100}, cohort_fingerprint="fixture",
            database=SimpleNamespace(rulings=lambda _record: ()))
        original = measurements.compile_best_available_card_program
        with mock.patch.object(measurements, "SemanticRegistry", wraps=SemanticRegistry) as factory, mock.patch.object(
            measurements, "compile_best_available_card_program", wraps=original
        ) as compiler:
            result = measurements.controller_program_measurement(**arguments)
            self.assertEqual(2, result["complete_card_gain"])
            self.assertFalse(result["grants_gameplay_trust"])
            factory.assert_called_once_with()
            first = compiler.call_args_list[0].kwargs["semantic_registry"]
            self.assertEqual(2, compiler.call_count)
            self.assertTrue(all(call.kwargs["semantic_registry"] is first for call in compiler.call_args_list))
            factory.reset_mock(); compiler.reset_mock()
            self.assertEqual(result, measurements.controller_program_measurement(**arguments))
            factory.assert_called_once_with()
            self.assertIsNot(first, compiler.call_args_list[0].kwargs["semantic_registry"])
        def fresh(*args, **kwargs):
            kwargs["semantic_registry"] = SemanticRegistry()
            return original(*args, **kwargs)
        with mock.patch.object(measurements, "compile_best_available_card_program", side_effect=fresh):
            self.assertEqual(result, measurements.controller_program_measurement(**arguments))
        with mock.patch.object(measurements, "SemanticRegistry") as factory:
            measurements.controller_program_measurement(**{**arguments,"frontier":{"cards":[]}})
            factory.assert_not_called()


def _json(relative: str):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def _refingerprint(value: dict) -> None:
    unsigned = dict(value)
    unsigned.pop("fingerprint", None)
    value["fingerprint"] = hashlib.sha256(
        stable_json(unsigned).encode("utf-8")
    ).hexdigest()


def _bounded_candidate_bundle_fixture():
    member_ids = [
        "keyword_dependency:fixture-a",
        "keyword_dependency:fixture-b",
    ]
    frontier = {
        "family_candidates": [
            {
                "family_id": family_id,
                "lowerable_untrusted_abilities": 1,
                "occurrences": 1,
                "prerequisites": [],
                "interaction_risk": "low",
            }
            for family_id in member_ids
        ],
        "cards": [
            {
                "minimum_known_blocker_set": [family_id],
                "abilities": [
                    {
                        "blockers": {
                            "canonical_family_ids": [family_id]
                        },
                        "residuals": [{"family_ids": [family_id]}],
                    }
                ],
            }
            for family_id in member_ids
        ],
    }
    policies = [
        {
            "bundle_id": "bundle:bounded-fixture",
            "member_family_ids": member_ids,
            "estimated_implementation_hours": 1,
            "estimated_probe_hours": 1,
            "estimated_generation_hours": 1,
            "measurement_status": "bounded_executable",
            "measurement_probe_id": None,
        }
    ]
    weights = {
        "complete_card": 1,
        "exact_ability": 1,
        "material_residual": 1,
        "one_additional_blocker_card": 0,
        "two_additional_blocker_card": 0,
    }
    return frontier, policies, weights


def _reviewed_frontier_comparisons(inputs):
    frontier = inputs["card_unlock_frontier"]["family_candidates"]
    frontier_family_ids = {
        str(row["family_id"])
        for row in frontier
    }
    family_ids = {"effect_clause:destroy-target"}
    bundle_member_ids = {
        member
        for bundle in _json("platform/rules-subsystems.json")[
            "work_selection"
        ]["coverage_family"]["candidate_bundles"]
        for member in bundle["member_family_ids"]
        if member in frontier_family_ids
    }
    family_ids.update(
        selected_over.removeprefix("frontier:")
        for row in _json("platform/rules-subsystems.json")[
            "work_selection"
        ]["reviewed_rerank_history"]
        if (selected_over := str(row["selected_over"])).startswith(
            "frontier:"
        )
    )
    family_ids.update(bundle_member_ids)
    comparisons = []
    for row in frontier:
        family_id = str(row["family_id"])
        if family_id not in family_ids:
            continue
        comparison = deepcopy(row)
        if (
            family_id != "effect_clause:destroy-target"
            and family_id not in bundle_member_ids
        ):
            comparison["prerequisites"] = [
                *comparison.get("prerequisites", []),
                "fixture:reviewed-rerank-context",
            ]
        comparisons.append(comparison)
    if {row["family_id"] for row in comparisons} != family_ids:
        raise AssertionError(
            "Synthetic scheduler inputs must preserve reviewed frontier "
            "comparisons"
        )
    return comparisons


def _without_pending_harvest_transition(inputs):
    updated = deepcopy(inputs)
    history = updated["harvest_outcome_history"]
    history["semantic_outcome_status"] = "current"
    history["pending_transition"] = None
    fingerprinted = dict(history)
    fingerprinted.pop("fingerprint")
    history["fingerprint"] = hashlib.sha256(
        stable_json(fingerprinted).encode("utf-8")
    ).hexdigest()
    return updated


def _satisfy_interaction_exit(owned_inputs):
    interaction = owned_inputs["reusable_piece_delta"]["interaction_coverage"]
    interaction["covered_high_risk_pairs"] = interaction["applicable_high_risk_pairs"]
    return owned_inputs


def _with_satisfied_interaction_exit(inputs):
    """Ranking fixtures control unrelated assurance debt explicitly."""
    return _satisfy_interaction_exit(deepcopy(inputs))


def _with_satisfied_exit_and_no_pending_transition(inputs):
    return _satisfy_interaction_exit(_without_pending_harvest_transition(inputs))


def _with_dependency_ready_compiler_harvest(inputs):
    updated = _with_satisfied_exit_and_no_pending_transition(inputs)
    updated["reusable_piece_interactions"]["pairs"] = [
        row
        for row in updated["reusable_piece_interactions"]["pairs"]
        if not (
            row.get("high_risk") is True
            and "fail_closed_runtime_admission"
            in row.get("evidence_assurance_kinds", [])
        )
    ]
    updated["card_unlock_frontier"]["family_candidates"] = [
        {
            "family_id": "effect_clause:fixture-harvest",
            "base_family": "effect_clause:fixture-harvest",
            "expected_exact_card_gain": 50,
            "estimated_effort": "medium",
            "prerequisites": [],
            "runtime_compiler_readiness": "missing_lowering",
            "affected_cards": 60,
            "sole_blocker_cards": 50,
            "one_additional_blocker_cards": 10,
            "two_additional_blocker_cards": 0,
            "expected_exact_ability_gain": 60,
            "expected_material_residual_gain": 60,
            "interaction_risk": "medium",
        },
        *_reviewed_frontier_comparisons(updated),
    ]
    return updated


def _with_large_ability_compiler_harvest(inputs):
    updated = _with_dependency_ready_compiler_harvest(inputs)
    updated["card_unlock_frontier"]["family_candidates"] = [
        {
            "family_id": "effect_clause:large-ability-fixture",
            "base_family": "effect_clause:large-ability-fixture",
            "expected_exact_card_gain": 21,
            "estimated_effort": "large",
            "prerequisites": [],
            "runtime_compiler_readiness": "missing_lowering",
            "affected_cards": 521,
            "sole_blocker_cards": 21,
            "one_additional_blocker_cards": 109,
            "two_additional_blocker_cards": 86,
            "expected_exact_ability_gain": 130,
            "expected_material_residual_gain": 130,
            "interaction_risk": "high",
        },
        *updated["card_unlock_frontier"]["family_candidates"],
    ]
    return updated


class RulesSchedulerSourcePolicyTests(unittest.TestCase):
    def test_pre_corpus_policy_rejects_relabelled_recorded_identity_and_allows_new_version(self):
        from scripts import update_rules_scheduler

        history = _json("coverage/harvest-outcome-history.json")
        recorded = history["non_harvest_transitions"][-1]
        version = recorded["compiler_version"]
        catalog = _json("platform/rules-subsystems.json")
        declaration = {
            "transition_id": recorded["transition_id"], "compiler_version": version,
            "bundle_id": None, "candidate_ids": [], "family_ids": [], "capability_ids": [],
            "expected_complete_card_gain": None,
            "non_harvest_reason": recorded["non_harvest_reason"],
        }
        for field in (ADMISSION_RECOVERY_IDS, CATALOG_SNAPSHOT_CHANGE):
            if field in recorded:
                declaration[field] = recorded[field]
        catalog["work_selection"]["semantic_transition_declaration"] = declaration
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "platform" / "rules-subsystems.json"
            source.parent.mkdir()
            ledger = root / "coverage" / "harvest-outcome-history.json"
            ledger.parent.mkdir()
            ledger.write_text(json.dumps({
                "entries": [{"transition_id": "fixture-previous-content", "head_receipt": recorded["base_receipt"]}],
                "non_harvest_transitions": [recorded],
            }), encoding="utf8")
            with mock.patch.object(update_rules_scheduler, "ROOT", root), mock.patch.object(
                update_rules_scheduler, "ORACLE_COMPILER_VERSION", version
            ), mock.patch("sys.argv", ["update_rules_scheduler.py", "--validate-policy"]), mock.patch.object(
                update_rules_scheduler, "build_harvest_outcome_history"
            ) as generate_history, mock.patch.object(
                update_rules_scheduler, "build_rules_dependency_queue_from_root"
            ) as generate_queue:
                source.write_text(json.dumps(catalog), encoding="utf8")
                self.assertEqual(0, update_rules_scheduler.main())
                declaration["transition_id"] = "fixture-renamed-recorded-transition"
                source.write_text(json.dumps(catalog), encoding="utf8")
                with self.assertRaisesRegex(HarvestOutcomeHistoryError, "already recorded.*stable"):
                    update_rules_scheduler.main()
                declaration["transition_id"] = recorded["transition_id"]
                declaration["non_harvest_reason"] = "Rewrite an already materialized rationale without a new identity."
                source.write_text(json.dumps(catalog), encoding="utf8")
                with self.assertRaisesRegex(HarvestOutcomeHistoryError, "rationale is immutable"):
                    update_rules_scheduler.main()
                declaration["compiler_version"] = "oracle-ir-v999999"
                with mock.patch.object(update_rules_scheduler, "ORACLE_COMPILER_VERSION", "oracle-ir-v999999"):
                    for used_id in (recorded["transition_id"], "fixture-previous-content"):
                        declaration["transition_id"] = used_id
                        source.write_text(json.dumps(catalog), encoding="utf8")
                        with self.assertRaisesRegex(HarvestOutcomeHistoryError, "already been materialized"):
                            update_rules_scheduler.main()
                    declaration["transition_id"] = "fixture-new-transition"
                    source.write_text(json.dumps(catalog), encoding="utf8")
                    self.assertEqual(0, update_rules_scheduler.main())
                generate_history.assert_not_called()
                generate_queue.assert_not_called()

    def test_pre_corpus_duplicate_guard_preserves_unlanded_harvest_changes(self):
        recorded = _json("coverage/harvest-outcome-history.json")["non_harvest_transitions"][-1]
        entry = {
            "transition_id": "fixture-unlanded-harvest",
            "receipt_identity_kind": "semantic_content",
            "bundle_id": "bundle:fixture-unlanded-harvest",
            "candidate_ids": ["compiler:fixture-unlanded-harvest"],
            "head_receipt": recorded["head_receipt"],
        }
        history = {"entries": [entry], "non_harvest_transitions": []}
        reclassified = {
            "transition_id": entry["transition_id"],
            "compiler_version": entry["head_receipt"]["compiler_version"],
            "bundle_id": None, "candidate_ids": [], "family_ids": [], "capability_ids": [],
            "expected_complete_card_gain": None,
            "non_harvest_reason": "Correct the outcome of an unpublished transition.",
        }
        revised = {
            **reclassified,
            "compiler_version": "oracle-ir-v999999",
            "bundle_id": entry["bundle_id"],
            "candidate_ids": entry["candidate_ids"],
            "family_ids": ["effect_clause:fixture-unlanded-harvest"],
            "capability_ids": ["effect.fixture_unlanded_harvest"],
            "expected_complete_card_gain": 1,
            "non_harvest_reason": None,
        }
        for declaration in (reclassified, revised):
            with self.subTest(declaration=declaration):
                with mock.patch("scripts.harvest_outcome_history._content_transition_is_landed", return_value=False):
                    validate_semantic_transition_source_identity(declaration, history, repository=ROOT)
                with mock.patch("scripts.harvest_outcome_history._content_transition_is_landed", return_value=True):
                    with self.assertRaisesRegex(HarvestOutcomeHistoryError, "already been materialized"):
                        validate_semantic_transition_source_identity(declaration, history, repository=ROOT)

    def test_pre_corpus_policy_validation_rejects_invalid_transition_metadata(self):
        from scripts import update_rules_scheduler

        catalog = _json("platform/rules-subsystems.json")
        declaration = {
            "transition_id": "fixture-non-harvest-source-policy",
            "compiler_version": update_rules_scheduler.ORACLE_COMPILER_VERSION,
            "bundle_id": None,
            "candidate_ids": [],
            "family_ids": [],
            "capability_ids": [],
            "expected_complete_card_gain": None,
            "non_harvest_reason": "Correct an existing runtime declaration without harvesting grammar.",
        }
        catalog["work_selection"]["semantic_transition_declaration"] = declaration
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "platform" / "rules-subsystems.json"
            source.parent.mkdir()
            source.write_text(json.dumps(catalog), encoding="utf-8")
            with mock.patch.object(update_rules_scheduler, "ROOT", root), mock.patch(
                "sys.argv", ["update_rules_scheduler.py", "--validate-policy"]
            ):
                self.assertEqual(0, update_rules_scheduler.main())
                invalid = deepcopy(catalog)
                invalid["work_selection"]["semantic_transition_declaration"]["compiler_version"] = "oracle-ir-v0"
                source.write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaisesRegex(HarvestOutcomeHistoryError, "does not match the source compiler"):
                    update_rules_scheduler.main()
                for field in ("candidate_ids", "family_ids", "capability_ids"):
                    with self.subTest(field=field):
                        invalid = deepcopy(catalog)
                        invalid["work_selection"]["semantic_transition_declaration"][field] = [
                            "unexpected-harvest-identity"
                        ]
                        source.write_text(json.dumps(invalid), encoding="utf-8")
                        with self.assertRaisesRegex(
                            HarvestOutcomeHistoryError,
                            "must identify one harvest",
                        ):
                            update_rules_scheduler.main()


class WorkSelectionFixtureIsolationTests(unittest.TestCase):
    def test_combined_harvest_fixture_copies_once_and_preserves_input(self):
        inputs = {
            "harvest_outcome_history": {
                "semantic_outcome_status": "pending",
                "pending_transition": {"destination": "fixture"},
                "fingerprint": "fixture",
            },
            "reusable_piece_delta": {
                "interaction_coverage": {
                    "covered_high_risk_pairs": 1,
                    "applicable_high_risk_pairs": 3,
                },
            },
            "card_unlock_frontier": {"family_candidates": [{"affected_cards": 4}]},
        }
        original = deepcopy(inputs)
        separate = _with_satisfied_interaction_exit(_without_pending_harvest_transition(inputs))
        with mock.patch(f"{__name__}.deepcopy", wraps=deepcopy) as clone:
            combined = _with_satisfied_exit_and_no_pending_transition(inputs)
        clone.assert_called_once_with(inputs)
        self.assertEqual(separate, combined)

        combined["harvest_outcome_history"]["semantic_outcome_status"] = "changed"
        combined["reusable_piece_delta"]["interaction_coverage"]["covered_high_risk_pairs"] = 0
        combined["card_unlock_frontier"]["family_candidates"][0]["affected_cards"] = 5
        self.assertEqual(original, inputs)
        self.assertEqual("current", separate["harvest_outcome_history"]["semantic_outcome_status"])


def _cohort_environment(**values):
    # Restoring the process environment can drop empty Git configuration
    # values on Windows. Isolate this module without mutating os.environ.
    return mock.patch(
        "scripts.update_work_selection_cohort_measurements.os",
        SimpleNamespace(environ=values),
    )


class RulesSchedulerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rule_index = _json("rules/rule-index.json")
        cls.conformance = _json("rules/conformance-cases.json")
        cls.catalog = _json("platform/rules-subsystems.json")
        cls.capabilities = read_capability_registry_document(
            ROOT / "quorune/rules/capability-registry.json"
        )
        cls.queue = load_rules_dependency_queue(ROOT)
        cls.work_inputs = load_work_selection_inputs(ROOT)

    def test_generated_queue_is_fresh_and_source_pinned(self):
        self.assertEqual([], rules_dependency_queue_errors(ROOT))
        self.assertEqual(
            self.queue,
            build_rules_dependency_queue_from_root(ROOT),
        )
        self.assertEqual(
            self.rule_index["source_sha256"],
            self.queue["source_sha256"],
        )
        self.assertEqual(
            len(self.rule_index["rules"]),
            self.queue["summary"]["total_rules"],
        )

    def test_every_untrusted_or_unclassified_candidate_is_queued_once(self):
        expected = {
            str(case["rule_id"])
            for case in self.conformance["cases"]
            if case["status"] in {"blocked", "unreviewed"}
            and case["classification"]
            in {"behavioral", "unclassified"}
        }
        queued = [
            str(rule["rule_id"])
            for subsystem in self.queue["subsystems"]
            for rule in subsystem["rules"]
        ]
        self.assertEqual(len(expected), len(queued))
        self.assertEqual(len(queued), len(set(queued)))
        self.assertEqual(expected, set(queued))
        reviewed_blocked = sum(
            case["status"] == "blocked"
            and case["classification"] == "behavioral"
            for case in self.conformance["cases"]
        )
        review_required = sum(
            case["status"] == "unreviewed"
            and case["classification"]
            in {"behavioral", "unclassified"}
            for case in self.conformance["cases"]
        )
        self.assertEqual(
            reviewed_blocked,
            self.queue["summary"]["reviewed_behavioral_blocked"],
        )
        self.assertEqual(
            review_required,
            self.queue["summary"]["behavioral_review_required"],
        )

    def test_subsystems_cover_every_section_once_in_dependency_order(self):
        indexed_sections = {
            str(rule["section"]["id"])
            for rule in self.rule_index["rules"]
        }
        scheduled_sections = [
            str(section_id)
            for subsystem in self.queue["subsystems"]
            for section_id in subsystem["section_ids"]
        ]
        self.assertEqual(148, len(scheduled_sections))
        owners = {section: row["subsystem_id"] for row in self.queue["subsystems"]
                  for section in row["section_ids"]}
        for section, subsystem in {
            "713": "alternate-card-forms", "723": "alternate-card-forms",
            "726": "designations-variants", "727": "designations-variants",
            "731": "alternate-card-forms", "734": "game-actions-state",
        }.items():
            self.assertEqual(subsystem, owners[section])
        self.assertEqual(
            len(scheduled_sections), len(set(scheduled_sections))
        )
        self.assertEqual(indexed_sections, set(scheduled_sections))
        positions = {
            subsystem["subsystem_id"]: subsystem["schedule_order"]
            for subsystem in self.queue["subsystems"]
        }
        for subsystem in self.queue["subsystems"]:
            for dependency in subsystem["depends_on_subsystems"]:
                self.assertLess(
                    positions[dependency],
                    positions[subsystem["subsystem_id"]],
                )

    def test_each_queue_item_carries_required_work_context(self):
        for subsystem in self.queue["subsystems"]:
            self.assertTrue(subsystem["compiler_impact"])
            for rule in subsystem["rules"]:
                self.assertTrue(rule["active_profiles"])
                self.assertTrue(rule["compiler_impact"])
                self.assertIn(
                    rule["work_state"],
                    {
                        "behavioral_review_required",
                        "blocked_by_queued_rule",
                        "reviewed_behavioral_blocked",
                    },
                )
                self.assertIsInstance(
                    rule["implementation_components"], list
                )
                self.assertIsInstance(rule["executable_test_ids"], list)
                self.assertIsInstance(rule["dependency_rule_ids"], list)
                self.assertNotIn("text", rule)
                self.assertNotIn("short_summary", rule)

    def test_selected_batch_is_dependency_ready_and_cli_next_uses_it(self):
        selected = self.queue["selected_batch"]
        self.assertEqual(
            "counter-producer-replacement-closure",
            selected["batch_id"],
        )
        self.assertEqual(
            "replacement-prevention", selected["subsystem_id"]
        )
        self.assertEqual(
            {"614.12"},
            set(selected["rule_ids"]),
        )
        self.assertTrue(
            all(
                rule["reviewed"]
                and rule["classification"] == "behavioral"
                and rule["conformance_status"] == "blocked"
                and rule["work_state"] == "reviewed_behavioral_blocked"
                for rule in selected["rules"]
            )
        )
        next_batch = rules_next(ROOT, limit=20)
        self.assertEqual(
            self.queue["fingerprint"],
            next_batch["scheduler_fingerprint"],
        )
        self.assertEqual(
            selected["rule_ids"],
            [rule["rule_id"] for rule in next_batch["next"]],
        )
        selected_work_id = self.queue["work_selection"][
            "selected_candidate_id"
        ]
        if selected_work_id is None:
            self.assertEqual(
                0,
                self.queue["work_selection"]["eligible_candidate_count"],
            )
            self.assertIsNone(next_batch["selected_work"])
        else:
            self.assertEqual(
                selected_work_id,
                next_batch["selected_work"]["candidate_id"],
            )
            self.assertNotIn(
                "reusable_piece_ids", next_batch["selected_work"]
            )
            selected_work = next(
                candidate
                for candidate in self.queue["work_selection"]["candidates"]
                if candidate["candidate_id"] == selected_work_id
            )
            self.assertEqual(
                len(selected_work["reusable_piece_ids"]),
                next_batch["selected_work"]["reusable_piece_count"],
            )
        self.assertIn("queue", CORPUS_OPERATIONS)
        self.assertEqual(
            self.queue["fingerprint"],
            execute_rules_corpus_operation(
                "queue", root=ROOT
            )["fingerprint"],
        )

    def test_catalog_rejects_duplicate_sections_dependency_cycles_and_bad_batch(self):
        duplicate = deepcopy(self.catalog)
        duplicate["subsystems"][1]["section_ids"].append("100")
        with self.assertRaisesRegex(
            RulesSchedulerError, "assigned more than once"
        ):
            build_rules_dependency_queue(
                self.rule_index,
                self.conformance,
                duplicate,
                self.capabilities,
            )

        # Cycling now passes conformance. Model a stale queue entry so the
        # completed-capability guard is reached after the rule-status guard.
        stale_conformance = deepcopy(self.conformance)
        for case in stale_conformance["cases"]:
            if case["rule_id"] == "702.29b":
                case["status"] = "blocked"
        completed_selection = deepcopy(self.catalog)
        completed_selection["selected_batch"] = {
            "batch_id": "typed-ordinary-cycling-activation",
            "subsystem_id": "keyword-abilities",
            "rule_ids": ["702.29b"],
            "target_capability_ids": ["activation.cycling.hand"],
            "exit_criteria": ["The bounded family is already complete."],
        }
        with self.assertRaisesRegex(
            RulesSchedulerError,
            "already complete",
        ):
            build_rules_dependency_queue(
                self.rule_index,
                stale_conformance,
                completed_selection,
                self.capabilities,
                repository_root=ROOT,
            )

        cycle = deepcopy(self.catalog)
        cycle["subsystems"][0]["depends_on"] = ["formats"]
        with self.assertRaisesRegex(RulesSchedulerError, "cycle"):
            build_rules_dependency_queue(
                self.rule_index,
                self.conformance,
                cycle,
                self.capabilities,
            )

        trusted_selection = deepcopy(self.catalog)
        trusted_selection["selected_batch"]["rule_ids"] = ["614.5"]
        with self.assertRaisesRegex(
            RulesSchedulerError,
            "trusted, definition-only, or unknown rule",
        ):
            build_rules_dependency_queue(
                self.rule_index,
                self.conformance,
                trusted_selection,
                self.capabilities,
            )

    def test_cross_program_selection_ranks_correctness_before_card_gain(self):
        inputs = _with_dependency_ready_compiler_harvest(self.work_inputs)
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        selected = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"] == work["selected_candidate_id"]
        )
        self.assertEqual(
            [
                "ci_correctness",
                "replay_privacy_defect",
                "prohibited_runtime_semantics",
                "architecture_owner_or_mutation_defect",
                "interaction_assurance",
                "rules_foundation",
                "compiler_harvest",
                "card_family",
            ],
            work["priority_classes"],
        )
        runtime_total = int(
            inputs["architecture_audit"]["architecture"]
            ["runtime_oracle_text_access"]
            ["prohibited_runtime_interpretation_count"]
        )
        if runtime_total == 0:
            self.assertFalse(
                any(
                    candidate["candidate_class"]
                    == "prohibited_runtime_semantics"
                    for candidate in work["candidates"]
                )
            )
            assurance = next(
                candidate
                for candidate in work["candidates"]
                if candidate["candidate_id"]
                == "assurance:critical-interaction-recovery"
            )
            debt = assurance["interaction_debt_introduced"]
            gate_open = (
                debt["uncovered_high_risk_pairs"]
                > debt["starting_uncovered_high_risk_pairs"]
            )
            card_candidates = [
                candidate
                for candidate in work["candidates"]
                if candidate["candidate_class"]
                in {"compiler_harvest", "card_family"}
                and candidate["eligible"]
            ]
            self.assertTrue(card_candidates)
            if gate_open:
                self.assertEqual(assurance, selected)
                self.assertTrue(
                    all(
                        selected["rank"] < candidate["rank"]
                        for candidate in card_candidates
                    )
                )
            else:
                self.assertFalse(assurance["eligible"])
                self.assertEqual(
                    "exit_gate_satisfied",
                    assurance["assurance_readiness"]["status"],
                )
                self.assertIn(
                    selected["candidate_class"],
                    {"compiler_harvest", "card_family"},
                )
            return
        self.assertEqual(
            "prohibited_runtime_semantics", selected["candidate_class"]
        )
        self.assertNotEqual(
            "cross_subsystem_runtime_semantics",
            selected["universal_subsystem"],
        )
        selected_runtime_count = int(
            selected["runtime_oracle_text_removal"]["expected_count"]
        )
        self.assertGreater(selected_runtime_count, 0)
        if (
            selected["candidate_id"]
            == "architecture:runtime-oracle-text-subsystem-attribution"
        ):
            self.assertEqual(runtime_total, selected_runtime_count)
            self.assertEqual(
                "not_applicable", selected["compiler_readiness"]["status"]
            )
            self.assertIn(
                "do not treat the remainder as one implementation batch",
                selected["reranking_reason"],
            )
        else:
            runtime_candidates = [
                candidate
                for candidate in work["candidates"]
                if candidate["candidate_class"]
                == "prohibited_runtime_semantics"
            ]
            if len(runtime_candidates) == 1:
                self.assertEqual(
                    selected["candidate_id"],
                    runtime_candidates[0]["candidate_id"],
                )
                self.assertEqual(runtime_total, selected_runtime_count)
            else:
                self.assertLess(selected_runtime_count, runtime_total)
        self.assertGreater(selected["priority_within_class"], 0)
        card_candidates = [
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_class"]
            in {"compiler_harvest", "card_family"}
            and candidate["eligible"]
        ]
        self.assertTrue(card_candidates)
        self.assertGreater(
            max(
                int(candidate["expected_complete_card_gain"] or 0)
                for candidate in card_candidates
            ),
            int(selected["expected_complete_card_gain"] or 0),
        )
        self.assertTrue(
            all(selected["rank"] < candidate["rank"] for candidate in card_candidates)
        )

    @staticmethod
    def _clear_runtime_debt(inputs):
        architecture = inputs["architecture_audit"]["architecture"]
        architecture["runtime_oracle_text_access"]["prohibited_runtime_interpretation_count"] = 0
        for capsule in architecture["subsystem_capsules"]:
            capsule["prohibited_runtime_oracle_text_accesses"] = 0

    def test_assurance_exit_gate_accepts_baseline_and_resumes_card_harvest(self):
        inputs = _with_dependency_ready_compiler_harvest(self.work_inputs)
        self._clear_runtime_debt(inputs)
        interaction = inputs["reusable_piece_delta"]["interaction_coverage"]
        baseline = self.catalog["work_selection"]["interaction_assurance"][
            "starting_uncovered_high_risk_pairs"
        ]
        self.assertEqual(0, baseline)
        interaction["covered_high_risk_pairs"] = (
            interaction["applicable_high_risk_pairs"] - baseline
        )

        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        assurance = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "assurance:critical-interaction-recovery"
        )
        selected = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"] == work["selected_candidate_id"]
        )

        self.assertFalse(assurance["eligible"])
        self.assertEqual(
            "exit_gate_satisfied",
            assurance["assurance_readiness"]["status"],
        )
        self.assertIn(
            "no uncovered high-risk interaction debt remains",
            assurance["reranking_reason"],
        )
        self.assertEqual("compiler_harvest", selected["candidate_class"])
        self.assertIn(
            selected["candidate_id"],
            {
                f"frontier:{row['family_id']}"
                for row in inputs["card_unlock_frontier"]["family_candidates"]
            },
        )

    def test_complete_card_gain_outranks_large_ability_only_harvest(self):
        inputs = _with_large_ability_compiler_harvest(self.work_inputs)
        self._clear_runtime_debt(inputs)
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        selected = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"] == work["selected_candidate_id"]
        )

        complete = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:fixture-harvest"
        )
        self.assertEqual("compiler_harvest", selected["candidate_class"])
        narrow = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:large-ability-fixture"
        )
        self.assertFalse(narrow["eligible"])
        self.assertEqual(
            "requires_broader_bundle",
            narrow["runtime_readiness"]["status"],
        )
        self.assertEqual(21, narrow["expected_complete_card_gain"])
        self.assertEqual(130, narrow["expected_exact_ability_gain"])
        self.assertTrue(complete["implementation_eligible"])
        self.assertEqual(50, complete["expected_complete_card_gain"])
        self.assertEqual(60, complete["expected_exact_ability_gain"])
        self.assertLess(complete["rank"], narrow["rank"])
        self.assertEqual(
            [
                "expected_complete_card_gain",
                "expected_exact_ability_gain",
                "expected_material_residual_reduction",
            ],
            work["selection_policy"]["coverage_rank_order"],
        )

    def test_ranking_fixture_controls_unrelated_live_interaction_debt(self):
        inputs = deepcopy(self.work_inputs)
        interaction = inputs["reusable_piece_delta"]["interaction_coverage"]
        interaction["applicable_high_risk_pairs"] = 17
        interaction["covered_high_risk_pairs"] = 3
        snapshot = deepcopy(inputs)
        isolated = _with_satisfied_interaction_exit(inputs)
        self.assertEqual(snapshot, inputs)
        self.assertEqual(17, isolated["reusable_piece_delta"]["interaction_coverage"]["covered_high_risk_pairs"])
        snapshot["reusable_piece_delta"]["interaction_coverage"]["covered_high_risk_pairs"] = 17
        self.assertEqual(snapshot, isolated)

    def test_prerequisite_exception_requires_measured_fanout_and_open_budget(self):
        from quorune.work_selection_common import observed_harvest_card_gain
        inputs = _with_large_ability_compiler_harvest(self.work_inputs)
        history = inputs["harvest_outcome_history"]
        latest_outcome = history["entries"][-1]
        latest_outcome["actual_complete_card_gain"] = 0
        latest_outcome["actual_capability_closed_card_gain"] = 0
        if "forecast_correction" in latest_outcome:
            latest_outcome["forecast_correction"][
                "certified_complete_card_lower_bound"
            ] = 0
        unsigned_outcome = dict(latest_outcome)
        unsigned_outcome.pop("entry_fingerprint")
        latest_outcome["entry_fingerprint"] = hashlib.sha256(
            stable_json(unsigned_outcome).encode("utf-8")
        ).hexdigest()
        _refingerprint(history)
        prerequisite = next(
            row
            for row in inputs["card_unlock_frontier"]["family_candidates"]
            if row["family_id"] == "effect_clause:large-ability-fixture"
        )
        prerequisite["expected_exact_ability_gain"] = 80
        prerequisite["expected_material_residual_gain"] = 80
        policy = deepcopy(self.catalog["work_selection"])
        minimum_gain = policy["coverage_family"][
            "minimum_complete_card_gain"
        ]
        open_budget = 1
        for outcome in reversed(history["entries"]):
            if observed_harvest_card_gain(outcome) >= minimum_gain:
                break
            open_budget += 1
        policy["coverage_family"][
            "maximum_consecutive_prerequisite_exceptions"
        ] = open_budget
        policy["coverage_family"]["approved_prerequisite_exceptions"] = [
            *policy["coverage_family"]["approved_prerequisite_exceptions"],
            {
                "candidate_id": "frontier:effect_clause:large-ability-fixture",
                "expected_downstream_complete_card_gain": 130,
                "reason": (
                    "The fixture represents a measured shared prerequisite for a "
                    "larger immediate card harvest."
                ),
            }
        ]
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=policy,
            inputs=inputs,
        )
        narrow = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:large-ability-fixture"
        )
        self.assertTrue(narrow["eligible"])
        self.assertEqual(
            "approved_prerequisite_exception",
            narrow["runtime_readiness"]["status"],
        )

        consecutive_subthreshold = work["selection_policy"][
            "consecutive_subthreshold_harvests"
        ]
        self.assertGreaterEqual(consecutive_subthreshold, 1)
        policy["coverage_family"][
            "maximum_consecutive_prerequisite_exceptions"
        ] = consecutive_subthreshold
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=policy,
            inputs=inputs,
        )
        narrow = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:large-ability-fixture"
        )
        self.assertFalse(narrow["eligible"])
        self.assertEqual(
            "requires_broader_bundle",
            narrow["runtime_readiness"]["status"],
        )

    def test_bundle_prerequisite_exception_uses_generated_fanout_measurement(self):
        coverage = deepcopy(
            self.catalog["work_selection"]["coverage_family"]
        )
        coverage["excluded_efforts"] = set(coverage["excluded_efforts"])
        coverage["consecutive_subthreshold_harvests"] = 0
        coverage["approved_prerequisite_exceptions"] = [
            {
                "candidate_id": "bundle:measured-prerequisite-fixture",
                "measurement_id": "measurement:measured-prerequisite-fixture",
                "reason": "The generated fixture proves the downstream fanout.",
            }
        ]
        readiness, eligible, _reason = _frontier_decision(
            candidate_id="bundle:measured-prerequisite-fixture",
            complete_gain=10,
            ability_gain=73,
            residual_gain=73,
            lowerable_untrusted_abilities=73,
            sole_blockers=10,
            prerequisites=(),
            effort="medium",
            policy=coverage,
            prerequisite_measurement_id=(
                "measurement:measured-prerequisite-fixture"
            ),
            prerequisite_downstream_gain=100,
        )
        self.assertEqual("approved_prerequisite_exception", readiness)
        self.assertTrue(eligible)
        self.assertEqual(
            ("bounded_prerequisite", None),
            bundle_measurement_decision(
                "generated_probe",
                False,
                {
                    "decision": "retired_below_harvest_floor",
                    "prerequisite_fanout": {
                        "downstream_complete_card_gain": 100,
                    },
                },
            ),
        )

        readiness, eligible, _reason = _frontier_decision(
            candidate_id="bundle:measured-prerequisite-fixture",
            complete_gain=10,
            ability_gain=73,
            residual_gain=73,
            lowerable_untrusted_abilities=73,
            sole_blockers=10,
            prerequisites=(),
            effort="medium",
            policy=coverage,
            prerequisite_measurement_id=(
                "measurement:measured-prerequisite-fixture"
            ),
            prerequisite_downstream_gain=99,
        )
        self.assertEqual("requires_broader_bundle", readiness)
        self.assertFalse(eligible)

    def test_transition_receipt_accepts_only_eligible_generated_prerequisite(self):
        coverage = deepcopy(
            self.catalog["work_selection"]["coverage_family"]
        )
        coverage["consecutive_subthreshold_harvests"] = 0
        coverage["approved_prerequisite_exceptions"] = [
            {
                "candidate_id": "bundle:measured-prerequisite-fixture",
                "measurement_id": "measurement:measured-prerequisite-fixture",
                "reason": "The generated fixture proves the downstream fanout.",
            }
        ]
        bundle = {
            "bundle_id": "bundle:measured-prerequisite-fixture",
            "measurement_status": "generated_probe",
        }
        measured = {
            "measurement_id": "measurement:measured-prerequisite-fixture",
            "bundle_id": "bundle:measured-prerequisite-fixture",
            "probe_id": "measured-prerequisite-fixture-v1",
            "cohort_fingerprint": "0" * 64,
            "affected_commander_cards": 10,
            "complete_card_gain": 10,
            "one_additional_blocker_cards": 0,
            "two_additional_blocker_cards": 0,
            "exact_ability_gain": 10,
            "material_residual_reduction": 10,
            "decision": "retired_below_harvest_floor",
            "grants_gameplay_trust": False,
            "prerequisite_fanout": {
                "downstream_complete_card_gain": 100,
                "family_ids": ["fixture"],
                "basis": "A generated test fixture.",
            },
        }
        bundle["measurement_probe_id"] = measured["probe_id"]
        self.assertTrue(
            _transition_measurement_is_eligible(
                measured,
                coverage=coverage,
                bundle=bundle,
            )
        )
        receipt = {
            "transition_id": "fixture-transition",
            "frontier_fingerprint": "1" * 64,
            "oracle_source_sha256": "2" * 64,
            "measurement": deepcopy(measured),
        }
        receipt["receipt_fingerprint"] = hashlib.sha256(
            stable_json(receipt).encode("utf-8")
        ).hexdigest()
        _validate_transition_measurements(
            [receipt],
            expected_bundles={bundle["bundle_id"]: bundle},
            coverage=coverage,
            metric_fields=(
                "affected_commander_cards",
                "complete_card_gain",
                "one_additional_blocker_cards",
                "two_additional_blocker_cards",
                "exact_ability_gain",
                "material_residual_reduction",
            ),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "coverage").mkdir()
            (root / "platform").mkdir()
            artifact = {"transition_measurements": [receipt]}
            artifact["fingerprint"] = hashlib.sha256(
                stable_json(artifact).encode("utf-8")
            ).hexdigest()
            (root / "coverage" / "work-selection-cohort-measurements.json").write_text(
                stable_json(artifact),
                encoding="utf-8",
            )
            (root / "platform" / "rules-subsystems.json").write_text(
                stable_json(
                    {
                        "work_selection": {
                            "coverage_family": {
                                "minimum_prerequisite_complete_card_gain": coverage[
                                    "minimum_prerequisite_complete_card_gain"
                                ],
                                "minimum_prerequisite_downstream_card_gain": coverage[
                                    "minimum_prerequisite_downstream_card_gain"
                                ],
                                "approved_prerequisite_exceptions": coverage[
                                    "approved_prerequisite_exceptions"
                                ],
                                "candidate_bundles": [bundle],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(
                receipt,
                _transition_measurement_receipt(
                    root,
                    {
                        "transition_id": receipt["transition_id"],
                        "measurement_id": measured["measurement_id"],
                        "bundle_id": measured["bundle_id"],
                    },
                ),
            )
        measured["prerequisite_fanout"][
            "downstream_complete_card_gain"
        ] = 99
        self.assertFalse(
            _transition_measurement_is_eligible(
                measured,
                coverage=coverage,
                bundle=bundle,
            )
        )

    def test_prerequisite_exception_can_retire_at_transition_fixed_point(self):
        candidate_id = "bundle:retired-prerequisite-fixture"
        validated = {
            "approved_prerequisite_exceptions": [
                {"candidate_id": candidate_id}
            ],
            "reviewed_rerank_history": [],
            "harvest_outcome_history": [],
            "pending_transition": {"bundle_id": candidate_id},
        }
        _validate_candidate_context([], validated)
        validated["pending_transition"] = None
        with self.assertRaisesRegex(
            WorkSelectionError,
            "current serious frontier candidate",
        ):
            _validate_candidate_context([], validated)
        validated["harvest_outcome_history"] = [
            {"bundle_id": candidate_id}
        ]
        _validate_candidate_context([], validated)

    def test_harvest_history_exposes_repeated_subthreshold_results(self):
        inputs = _with_dependency_ready_compiler_harvest(self.work_inputs)
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        calibration = work["selection_policy"]
        history = self.work_inputs["harvest_outcome_history"]["entries"]
        minimum_gain = self.catalog["work_selection"]["coverage_family"][
            "minimum_complete_card_gain"
        ]
        def expected_observed_gain(row):
            if row.get('measurement_probe_id') == 'batched-card-support-current-census-v2':
                return row['actual_capability_closed_card_gain']
            return row['actual_complete_card_gain']
        expected_subthreshold = sum(
            expected_observed_gain(row) < minimum_gain
            for row in history
        )
        expected_error = sum(
            abs(
                row["expected_complete_card_gain"]
                - expected_observed_gain(row)
            )
            for row in history
            if row["expected_complete_card_gain"] is not None
        )
        expected_consecutive = 0
        for row in reversed(history):
            if expected_observed_gain(row) >= minimum_gain:
                break
            expected_consecutive += 1

        self.assertEqual(
            len(history), calibration["observed_harvest_count"]
        )
        self.assertEqual(
            expected_subthreshold,
            calibration["observed_subthreshold_harvest_count"],
        )
        self.assertEqual(
            expected_error,
            calibration["observed_card_gain_absolute_error"],
        )
        self.assertEqual(
            expected_consecutive,
            calibration["consecutive_subthreshold_harvests"],
        )

    def test_harvest_history_is_derived_from_immutable_git_receipts(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        self.assertTrue(provenance)
        self.assertTrue(
            all(
                not any(str(field).startswith("actual_") for field in row)
                for row in provenance
            )
        )
        derived = build_harvest_outcome_history(
            ROOT,
            provenance,
            self.catalog["work_selection"].get(
                "semantic_transition_declaration"
            ),
            self.catalog["work_selection"].get("forecast_corrections"),
        )
        self.assertEqual(
            self.work_inputs["harvest_outcome_history"], derived
        )
        by_bundle = {
            entry["bundle_id"]: entry for entry in derived["entries"]
        }
        latest = by_bundle["bundle:fixed-source-event-triggers"]
        self.assertEqual(
            "bundle:fixed-source-event-triggers",
            latest["bundle_id"],
        )
        self.assertEqual(54, latest["actual_complete_card_gain"])
        self.assertEqual(90, latest["oracle_exact_ability_node_delta"])
        self.assertEqual(90, latest["card_program_ability_record_delta"])
        self.assertEqual(
            0,
            latest["architecture_delta"][
                "commander_engine_logical_lines"
            ],
        )
        self.assertNotEqual(
            latest["base_receipt"]["blobs"][
                "coverage/card-unlock-frontier.json.gz"
            ]["git_blob_oid"],
            latest["head_receipt"]["blobs"][
                "coverage/card-unlock-frontier.json.gz"
            ]["git_blob_oid"],
        )

        penultimate = by_bundle["bundle:fixed-combat-state-direct-targets"]
        self.assertEqual(
            "bundle:fixed-combat-state-direct-targets",
            penultimate["bundle_id"],
        )
        self.assertEqual(90, penultimate["actual_complete_card_gain"])
        self.assertEqual(104, penultimate["oracle_exact_ability_node_delta"])
        self.assertEqual(48, penultimate["card_program_ability_record_delta"])

        declaration = self.catalog["work_selection"][
            "semantic_transition_declaration"
        ]
        if declaration["bundle_id"] is None:
            pending = derived["pending_transition"]
            if derived["semantic_outcome_status"] == "pending":
                self.assertIsNotNone(pending)
                current = pending
            else:
                self.assertEqual("current", derived["semantic_outcome_status"])
                self.assertIsNone(pending)
                current = next(
                    row
                    for row in derived["non_harvest_transitions"]
                    if row["transition_id"] == declaration["transition_id"]
                )
            self.assertEqual("non_harvest", current["outcome_kind"])
            self.assertEqual(
                declaration["transition_id"], current["transition_id"]
            )
            self.assertEqual(
                declaration["non_harvest_reason"],
                current["non_harvest_reason"],
            )
            return
        current = by_bundle[declaration["bundle_id"]]
        self.assertEqual(
            declaration["transition_id"], current["transition_id"]
        )
        self.assertEqual(declaration["candidate_ids"], current["candidate_ids"])
        self.assertEqual(declaration["family_ids"], current["family_ids"])
        self.assertEqual(
            declaration["capability_ids"], current["capability_ids"]
        )
        # Historical complete-card totals include reviewed compatibility views;
        # the current delivery measurement counts capability-closed cards.
        self.assertEqual(
            current["head_receipt"]["trusted_programs"] - current["base_receipt"]["trusted_programs"],
            current["actual_complete_card_gain"],
        )
        self.assertEqual(
            current["head_receipt"]["capability_closed_programs"] - current["base_receipt"]["capability_closed_programs"],
            current["actual_capability_closed_card_gain"],
        )
        self.assertEqual("semantic_content", current["receipt_identity_kind"])
        if declaration.get("measurement_id") is None:
            self.assertIsNone(declaration["expected_complete_card_gain"])
            self.assertIsNone(current.get("measurement_id"))
            self.assertIsNone(current["expected_complete_card_gain"])
            self.assertIsNone(current.get("forecast_correction"))
            self.assertFalse(any(
                row["transition_id"] == declaration["transition_id"]
                for row in self.work_inputs["cohort_measurements"]["transition_measurements"]
            ))
        else:
            measurement_receipt = next(
                row
                for row in self.work_inputs["cohort_measurements"][
                    "transition_measurements"
                ]
                if row["transition_id"] == declaration["transition_id"]
            )
            measurement = measurement_receipt["measurement"]
            self.assertEqual(
                declaration["measurement_id"], current["measurement_id"]
            )
            self.assertEqual(
                measurement["complete_card_gain"],
                current["expected_complete_card_gain"],
            )
            current_correction = current.get("forecast_correction")
            complete_lower_bound = (
                current_correction["certified_complete_card_lower_bound"]
                if current_correction is not None
                else measurement["complete_card_gain"]
            )
            exact_ability_lower_bound = (
                current_correction["certified_exact_ability_lower_bound"]
                if current_correction is not None
                else measurement["exact_ability_gain"]
            )
            self.assertGreaterEqual(current["actual_capability_closed_card_gain"], complete_lower_bound)
            self.assertGreaterEqual(
                current["actual_exact_ability_gain"], exact_ability_lower_bound
            )
            if current_correction is not None:
                self.assertEqual(
                    measurement["complete_card_gain"],
                    current_correction["original_expected_complete_card_gain"],
                )

        corrected = by_bundle[
            "bundle:fixed-spell-cast-characteristic-triggers"
        ]
        correction = corrected["forecast_correction"]
        self.assertEqual(
            corrected["expected_complete_card_gain"],
            correction["original_expected_complete_card_gain"],
        )

        malformed_corrections = deepcopy(
            self.catalog["work_selection"]["forecast_corrections"]
        )
        malformed_corrections[0][
            "certified_complete_card_lower_bound"
        ] = 67
        with self.assertRaisesRegex(
            HarvestOutcomeHistoryError, "cannot disappear or mutate"
        ):
            build_harvest_outcome_history(
                ROOT,
                provenance,
                declaration,
                malformed_corrections,
            )

        malformed = deepcopy(provenance)
        malformed[-1]["actual_complete_card_gain"] = 37
        with self.assertRaisesRegex(
            HarvestOutcomeHistoryError, "invalid shape"
        ):
            build_harvest_outcome_history(ROOT, malformed)

    def test_cached_legacy_receipts_do_not_depend_on_old_graph_ancestry(self):
        work_selection = self.catalog["work_selection"]
        with mock.patch(
            "scripts.harvest_outcome_history._require_landed_harvest_head",
            side_effect=AssertionError("cached receipt must avoid ancestry"),
        ):
            derived = build_harvest_outcome_history(
                ROOT,
                work_selection["harvest_provenance"],
                work_selection.get("semantic_transition_declaration"),
                work_selection.get("forecast_corrections"),
            )

        self.assertEqual(
            self.work_inputs["harvest_outcome_history"],
            derived,
        )

    def test_forecast_correction_can_preserve_the_complete_card_bound(self):
        entry = {
            "transition_id": "oracle-ir-v999-secondary-metric-correction",
            "receipt_identity_kind": "semantic_content",
            "expected_complete_card_gain": 53,
            "actual_complete_card_gain": 53,
            "actual_exact_ability_gain": 84,
            "actual_material_residual_reduction": 116,
            "measurement_probe_id": "secondary-metric-probe-v1",
        }
        correction = {
            "transition_id": entry["transition_id"],
            "original_expected_complete_card_gain": 53,
            "certified_complete_card_lower_bound": 53,
            "certified_exact_ability_lower_bound": 84,
            "certified_material_residual_reduction_lower_bound": 84,
            "measurement_probe_id": "secondary-metric-probe-v2",
            "reason": (
                "The integrated v2 probe removes one structural ability-node "
                "false positive while preserving the complete-card bound."
            ),
        }

        _apply_forecast_corrections([entry], [correction])

        self.assertEqual(correction, entry["forecast_correction"])
        self.assertIn("entry_fingerprint", entry)
        self.assertEqual(
            correction,
            validate_harvest_forecast_correction(correction, outcome=entry),
        )
        same_probe = dict(correction)
        same_probe["measurement_probe_id"] = "secondary-metric-probe-v1"
        with self.assertRaisesRegex(
            HarvestOutcomeHistoryError, "contradicts its realized outcome"
        ):
            _apply_forecast_corrections(
                [
                    {
                        key: value
                        for key, value in entry.items()
                        if key not in {"forecast_correction", "entry_fingerprint"}
                    }
                ],
                [same_probe],
            )

    def test_durable_main_prefers_explicit_main_over_remote_head(self):
        main = "a" * 40
        misleading = "b" * 40
        calls = []

        def resolve(arguments, **_kwargs):
            calls.append(arguments)
            reference = arguments[-1]
            value = main if "origin/main" in reference else misleading
            return SimpleNamespace(returncode=0, stdout=(value + "\n").encode())

        with mock.patch(
            "scripts.tooling_io.subprocess.run",
            side_effect=resolve,
        ):
            self.assertEqual(main, _durable_main_tip(ROOT))

        self.assertIn("refs/remotes/origin/main", calls[0][-1])
        self.assertFalse(
            any("origin/HEAD" in call[-1] for call in calls)
        )

    def test_harvest_provenance_rejects_squash_discardable_feature_heads(self):
        with tempfile.TemporaryDirectory() as temporary:
            repository = Path(temporary)

            def git(*arguments: str) -> str:
                completed = subprocess.run(
                    ["git", *arguments],
                    cwd=repository,
                    check=True,
                    text=True,
                    encoding="utf-8",
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                return completed.stdout.strip()

            git("init", "--initial-branch=main")
            git("config", "user.email", "scheduler-test@example.invalid")
            git("config", "user.name", "Rules Scheduler Test")
            (repository / "receipt.txt").write_text("main\n", encoding="utf-8")
            git("add", "receipt.txt")
            git("commit", "-m", "test: seed landed receipt")
            landed = git("rev-parse", "HEAD")
            git("switch", "-c", "feature")
            (repository / "receipt.txt").write_text(
                "feature\n", encoding="utf-8"
            )
            git("commit", "-am", "test: add feature receipt")
            feature = git("rev-parse", "HEAD")

            _require_landed_harvest_head(repository, landed)
            with self.assertRaisesRegex(
                HarvestOutcomeHistoryError,
                "must be landed on durable main",
            ):
                _require_landed_harvest_head(repository, feature)

    def test_content_receipts_survive_squash_commit_identity_changes(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = provenance[-1]
        base = _receipt(ROOT, latest["base_commit"])
        head = _receipt(ROOT, latest["head_commit"])
        declaration = {
            "transition_id": "fixture-content-transition",
            "compiler_version": head["compiler_version"],
            "bundle_id": "bundle:fixture-content-transition",
            "candidate_ids": ["compiler:fixture-content-transition"],
            "family_ids": ["effect_clause:fixture-content-transition"],
            "capability_ids": ["effect.fixture_content_transition"],
            "expected_complete_card_gain": 1,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }

        entry = _content_entry(declaration, base=base, head=head)
        validated = _validate_content_entry(entry)

        self.assertEqual(entry, validated)
        self.assertNotIn("commit", entry["base_receipt"])
        self.assertNotIn("commit", entry["head_receipt"])
        self.assertEqual(declaration["family_ids"], entry["family_ids"])
        self.assertEqual(
            declaration["capability_ids"], entry["capability_ids"]
        )

    def test_frontier_semantic_receipt_ignores_database_location_provenance(self):
        first = {
            "schema_version": 1,
            "card_data_snapshot": {
                "schema_version": "2",
                "oracle_source_sha256": "a" * 64,
                "rulings_source_sha256": "b" * 64,
                "oracle_source": r"C:\\local\\oracle.jsonl.gz",
                "rulings_source": r"C:\\local\\rulings.jsonl.gz",
                "bulk_manifest_url": "https://api.scryfall.com/bulk-data",
            },
            "cards": [{"oracle_id": "fixture"}],
            "fingerprint": "c" * 64,
        }
        second = deepcopy(first)
        second["card_data_snapshot"].update(
            {
                "oracle_source": "/cloud/oracle.jsonl.gz",
                "rulings_source": "/cloud/rulings.jsonl.gz",
                "bulk_manifest_url": "rules/manifest.json",
            }
        )
        second["fingerprint"] = "d" * 64

        def encoded(value):
            return gzip.compress(stable_json(value).encode("utf-8"), mtime=0)

        first_identity = _semantic_report_sha256(
            "coverage/card-unlock-frontier.json.gz",
            encoded(first),
            first,
        )
        second_identity = _semantic_report_sha256(
            "coverage/card-unlock-frontier.json.gz",
            encoded(second),
            second,
        )
        changed = deepcopy(second)
        changed["cards"].append({"oracle_id": "semantic-change"})

        self.assertEqual(first_identity, second_identity)
        self.assertNotEqual(
            first_identity,
            _semantic_report_sha256(
                "coverage/card-unlock-frontier.json.gz",
                encoded(changed),
                changed,
            ),
        )

    def test_compiler_semantic_receipt_ignores_evidence_provenance(self):
        first = {
            "capability_evidence_fingerprint": "a" * 64,
            "status_counts": {"exact": 1, "partial": 0},
            "target_effect_corpus_assurance": {
                "capability_evidence_fingerprint": "a" * 64,
                "fingerprint": "b" * 64,
                "covered_effects": 1,
            },
        }
        second = deepcopy(first)
        second["capability_evidence_fingerprint"] = "c" * 64
        second["target_effect_corpus_assurance"].update(
            {
                "capability_evidence_fingerprint": "c" * 64,
                "fingerprint": "d" * 64,
            }
        )

        for path in (
            "coverage/card-program-coverage-commander.json",
            "coverage/oracle-coverage-commander.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    _semantic_report_sha256(path, b"", first),
                    _semantic_report_sha256(path, b"", second),
                )
                changed = deepcopy(second)
                changed["status_counts"]["exact"] = 2
                self.assertNotEqual(
                    _semantic_report_sha256(path, b"", first),
                    _semantic_report_sha256(path, b"", changed),
                )

    def _report_blob(self, raw):
        # Generated reports are CI artifacts and may never have existed at HEAD.
        repository = Path(self.enterContext(tempfile.TemporaryDirectory()))
        subprocess.run(["git", "init", "-q", str(repository)], check=True)
        oid = subprocess.check_output(
            ["git", "hash-object", "-w", "--stdin"], cwd=repository, input=raw,
        ).decode("ascii").strip()
        return repository, oid

    def test_historical_frontier_blob_upgrades_to_semantic_identity(self):
        from quorune.frontier_storage import unpack_frontier_document

        path = "coverage/card-unlock-frontier.json.gz"
        raw = (ROOT / path).read_bytes()
        repository, oid = self._report_blob(raw)
        value = unpack_frontier_document(json.loads(gzip.decompress(raw)))
        identity = {"git_blob_oid": oid, "raw_sha256": hashlib.sha256(raw).hexdigest()}
        self.assertEqual(
            _semantic_report_sha256(path, raw, value),
            _semantic_blob_sha256(path, identity, repository=repository),
        )

    def test_historical_compiler_blob_uses_current_semantic_projection(self):
        path = "coverage/card-program-coverage-commander.json"
        raw = (ROOT / path).read_bytes()
        value = json.loads(raw)
        repository, oid = self._report_blob(raw)
        expected = _semantic_report_sha256(path, raw, value)

        self.assertEqual(
            expected,
            _semantic_blob_sha256(
                path,
                {
                    "git_blob_oid": oid,
                    "raw_sha256": hashlib.sha256(raw).hexdigest(),
                    "semantic_sha256": "f" * 64,
                },
                repository=repository,
            ),
        )

    def test_measured_content_receipt_preserves_generated_cohort_identity(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = provenance[-1]
        base = _receipt(ROOT, latest["base_commit"])
        head = _receipt(ROOT, latest["head_commit"])
        declaration = {
            "transition_id": "fixture-measured-content-transition",
            "compiler_version": head["compiler_version"],
            "bundle_id": "bundle:fixture-measured-content-transition",
            "candidate_ids": [
                "compiler:fixture-measured-content-transition"
            ],
            "family_ids": [
                "effect_clause:fixture-measured-content-transition"
            ],
            "capability_ids": [
                "effect.fixture_measured_content_transition"
            ],
            "measurement_id": (
                "measurement:fixture-measured-content-transition"
            ),
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }
        measurement_receipt = {
            "transition_id": declaration["transition_id"],
            "frontier_fingerprint": "a" * 64,
            "oracle_source_sha256": "b" * 64,
            "measurement": {
                "measurement_id": declaration["measurement_id"],
                "bundle_id": declaration["bundle_id"],
                "probe_id": "fixture-existing-owner-v1",
                "complete_card_gain": 7,
            },
        }
        measurement_receipt["receipt_fingerprint"] = hashlib.sha256(
            stable_json(measurement_receipt).encode("utf-8")
        ).hexdigest()

        entry = _content_entry(
            declaration,
            base=base,
            head=head,
            measurement_receipt=measurement_receipt,
        )

        self.assertEqual(entry, _validate_content_entry(entry))
        self.assertEqual(7, entry["expected_complete_card_gain"])
        self.assertEqual(
            "generated_transition_cohort",
            entry["expected_complete_card_gain_basis"],
        )
        self.assertEqual(
            measurement_receipt["receipt_fingerprint"],
            entry["measurement_receipt_fingerprint"],
        )

    def test_content_receipts_allow_non_harvest_drift_between_transitions(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        penultimate = provenance[-2]
        latest = provenance[-1]
        previous_head = _receipt(ROOT, penultimate["head_commit"])
        base = _receipt(ROOT, latest["base_commit"])
        head = _receipt(ROOT, latest["head_commit"])
        declaration = {
            "transition_id": "fixture-independent-content-transition",
            "compiler_version": head["compiler_version"],
            "bundle_id": "bundle:fixture-independent-content-transition",
            "candidate_ids": [
                "compiler:fixture-independent-content-transition"
            ],
            "family_ids": [
                "effect_clause:fixture-independent-content-transition"
            ],
            "capability_ids": [
                "effect.fixture_independent_content_transition"
            ],
            "expected_complete_card_gain": 1,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }

        self.assertNotEqual(
            _receipt_content_fingerprint(previous_head),
            _receipt_content_fingerprint(base),
        )
        entry = _content_entry(declaration, base=base, head=head)

        self.assertEqual(entry, _validate_content_entry(entry))

    def test_non_harvest_transition_uses_squash_stable_content_identity(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        base = _receipt(ROOT, provenance[-1]["head_commit"])
        head = deepcopy(base)
        head["compiler_version"] = "oracle-ir-v999"
        path = "coverage/card-program-coverage-commander.json"
        head["blobs"][path]["semantic_sha256"] = "f" * 64
        declaration = validated_semantic_transition_declaration(
            {
                "transition_id": "oracle-ir-v999-fixture-non-harvest",
                "compiler_version": "oracle-ir-v999",
                "bundle_id": None,
                "candidate_ids": [],
                "family_ids": [],
                "capability_ids": [],
                "expected_complete_card_gain": None,
                "non_harvest_reason": (
                    "Advance compiler identity without changing supported cards."
                ),
            }
        )

        entry = _non_harvest_content_entry(
            declaration,
            base=base,
            head=head,
        )

        self.assertEqual(entry, _validate_non_harvest_content_entry(entry))
        self.assertNotIn("commit", entry["base_receipt"])
        self.assertNotIn("commit", entry["head_receipt"])
        self.assertNotEqual(
            entry["base_receipt"]["content_fingerprint"],
            entry["head_receipt"]["content_fingerprint"],
        )
        changed_support = deepcopy(head)
        changed_support["trusted_programs"] += 1
        with self.assertRaisesRegex(
            HarvestOutcomeHistoryError,
            "cannot increase card support",
        ):
            _non_harvest_content_entry(
                declaration,
                base=base,
                head=changed_support,
            )

        conservative = deepcopy(head)
        conservative["oracle_exact_ability_nodes"] -= 1
        conservative["card_program_ability_records"] += 1
        conservative["oracle_material_residuals"] += 1
        conservative["card_program_material_residuals"] += 1
        oracle_id = next(
            oracle_id
            for oracle_id, state in base["_card_states"].items()
            if state == ("partial", "residual", "unresolved")
            and any(
                key[0] == oracle_id and value[0] == "exact"
                for key, value in base["_ability_carriers"].items()
            )
        )
        conservative["_card_states"][oracle_id] = (
            "unresolved",
            "residual",
            "unresolved",
        )
        carrier = next(
            key
            for key, value in base["_ability_carriers"].items()
            if key[0] == oracle_id and value[0] == "exact"
        )
        before_carrier = conservative["_ability_carriers"][carrier]
        conservative["_ability_carriers"][carrier] = (
            "unresolved",
            before_carrier[1],
            before_carrier[2],
            False,
        )
        conservative_entry = _non_harvest_content_entry(
            declaration,
            base=base,
            head=conservative,
        )
        self.assertEqual(
            -1,
            conservative_entry["actual_exact_ability_gain"],
        )
        self.assertEqual(
            -1,
            conservative_entry["actual_material_residual_reduction"],
        )
        self.assertEqual(
            1,
            conservative_entry["card_program_ability_record_delta"],
        )
        self.assertEqual(
            1,
            conservative_entry["frontier_ability_carrier_delta"][
                "reclassifications"
            ],
        )
        self.assertEqual(
            conservative_entry,
            _validate_non_harvest_content_entry(conservative_entry),
        )
        self.assertTrue(
            non_harvest_metrics_are_conservative(conservative_entry)
        )
        _validate_non_harvest_history([conservative_entry])

    def test_non_harvest_transition_chains_across_nonsemantic_content(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = _receipt(ROOT, provenance[-1]["head_commit"])
        runtime_base = deepcopy(latest)
        interactions = "coverage/reusable-piece-interactions.json.gz"
        runtime_base["blobs"][interactions]["raw_sha256"] = "a" * 64
        runtime_base["blobs"][interactions]["semantic_sha256"] = "a" * 64
        head = deepcopy(runtime_base)
        head["compiler_version"] = "oracle-ir-v999"
        for path, value in (
            ("coverage/card-program-coverage-commander.json", "b"),
            ("coverage/oracle-coverage-commander.json", "c"),
        ):
            head["blobs"][path]["raw_sha256"] = value * 64
            head["blobs"][path]["semantic_sha256"] = value * 64
        declaration = validated_semantic_transition_declaration(
            {
                "transition_id": "oracle-ir-v999-runtime-gap",
                "compiler_version": "oracle-ir-v999",
                "bundle_id": None,
                "candidate_ids": [],
                "family_ids": [],
                "capability_ids": [],
                "expected_complete_card_gain": None,
                "non_harvest_reason": (
                    "Preserve a non-harvest transition across runtime-only output changes."
                ),
            }
        )
        transition = _non_harvest_content_entry(
            declaration,
            base=runtime_base,
            head=head,
        )
        entries = [{"head_receipt": _content_public_receipt(latest)}]

        self.assertNotEqual(
            entries[-1]["head_receipt"]["content_fingerprint"],
            transition["base_receipt"]["content_fingerprint"],
        )
        resolved = _latest_semantic_receipt(entries, [transition])
        self.assertEqual(
            transition["head_receipt"]["content_fingerprint"],
            resolved["content_fingerprint"],
        )

    def test_content_receipt_refreshes_downstream_assurance_at_fixed_point(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = provenance[-1]
        base = _receipt(ROOT, latest["base_commit"])
        head = _receipt(ROOT, latest["head_commit"])
        declaration = {
            "transition_id": "fixture-content-fixed-point",
            "compiler_version": head["compiler_version"],
            "bundle_id": "bundle:fixture-content-fixed-point",
            "candidate_ids": ["compiler:fixture-content-fixed-point"],
            "family_ids": ["effect_clause:fixture-content-fixed-point"],
            "capability_ids": ["effect.fixture_content_fixed_point"],
            "expected_complete_card_gain": 1,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }
        entry = _content_entry(declaration, base=base, head=head)
        corrected_head = deepcopy(head)
        corrected_head["interaction_assurance"]["uncovered_high_risk"] = (
            head["interaction_assurance"].get("uncovered_high_risk", 0) + 1
        )
        corrected_head["blobs"][
            "coverage/reusable-piece-interactions.json.gz"
        ]["raw_sha256"] = "a" * 64

        refreshed = _refresh_content_entry(
            entry,
            declaration=declaration,
            head=corrected_head,
        )

        self.assertEqual(refreshed, _validate_content_entry(refreshed))
        self.assertEqual(
            corrected_head["interaction_assurance"],
            refreshed["head_receipt"]["interaction_assurance"],
        )
        self.assertEqual(
            1,
            refreshed["interaction_assurance_delta"]["uncovered_high_risk"],
        )
        self.assertNotEqual(
            entry["entry_fingerprint"], refreshed["entry_fingerprint"]
        )

    def test_corrected_unlanded_transition_replaces_superseded_receipt(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = provenance[-1]
        base = _receipt(ROOT, latest["base_commit"])
        head = _receipt(ROOT, latest["head_commit"])
        declaration = {
            "transition_id": "fixture-corrected-unlanded-transition",
            "compiler_version": head["compiler_version"],
            "bundle_id": "bundle:fixture-corrected-unlanded-transition",
            "candidate_ids": [
                "compiler:fixture-corrected-unlanded-transition"
            ],
            "family_ids": [
                "effect_clause:fixture-corrected-unlanded-transition"
            ],
            "capability_ids": [
                "effect.fixture_corrected_unlanded_transition"
            ],
            "expected_complete_card_gain": 1,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }
        superseded = _content_entry(declaration, base=base, head=head)
        corrected_declaration = deepcopy(declaration)
        corrected_declaration["transition_id"] = "fixture-corrected-unlanded-transition-v2"
        corrected_declaration["family_ids"] = [
            "effect_clause:fixture-corrected-unlanded-transition-v2"
        ]
        corrected_head = deepcopy(head)
        corrected_head["blobs"][
            "coverage/card-program-coverage-commander.json"
        ]["semantic_sha256"] = "f" * 64
        corrected_head["card_program_material_residuals"] -= 1
        corrected_declaration['compiler_version']='oracle-ir-v999'
        corrected_head['compiler_version']='oracle-ir-v999'

        corrected = _replace_unlanded_content_entry(
            superseded,
            declaration=corrected_declaration,
            base=base,
            head=corrected_head,
        )

        self.assertIsNotNone(corrected)
        self.assertEqual(corrected, _validate_content_entry(corrected))
        self.assertEqual(
            superseded["base_receipt"], corrected["base_receipt"]
        )
        self.assertNotEqual(
            superseded["head_receipt"]["content_fingerprint"],
            corrected["head_receipt"]["content_fingerprint"],
        )
        self.assertEqual(
            corrected_declaration["transition_id"],
            corrected["transition_id"],
        )
        self.assertEqual(
            corrected_declaration["family_ids"], corrected["family_ids"]
        )
        self.assertEqual('oracle-ir-v999',corrected['head_receipt']['compiler_version'])
        with self.assertRaisesRegex(HarvestOutcomeHistoryError,'compiler version'):
            _replace_unlanded_content_entry(superseded,declaration=corrected_declaration,base=base,head=head)
        changed_base = deepcopy(base)
        changed_base['blobs']['coverage/card-program-coverage-commander.json']['semantic_sha256'] = 'e' * 64
        with self.assertRaisesRegex(HarvestOutcomeHistoryError, 'durable main'):
            _replace_unlanded_content_entry(superseded, declaration=corrected_declaration, base=changed_base, head=corrected_head)

    def test_unlanded_harvest_can_be_reclassified_as_non_harvest(self):
        provenance = self.catalog["work_selection"]["harvest_provenance"]
        latest = provenance[-1]
        base = _receipt(ROOT, latest["head_commit"])
        superseded_declaration = {
            "transition_id": "fixture-unlanded-reclassification",
            "compiler_version": base["compiler_version"],
            "bundle_id": "bundle:fixture-unlanded-reclassification",
            "candidate_ids": ["compiler:fixture-unlanded-reclassification"],
            "family_ids": ["effect_clause:fixture-unlanded-reclassification"],
            "capability_ids": ["effect.fixture_unlanded_reclassification"],
            "expected_complete_card_gain": 0,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
        }
        superseded = _content_entry(
            superseded_declaration,
            base=base,
            head=base,
        )
        corrected_head = deepcopy(base)
        corrected_head["architecture"]["production_logical_lines"] += 1
        corrected_head["blobs"][
            "coverage/architecture-audit.json"
        ]["semantic_sha256"] = "f" * 64
        corrected_declaration = {
            "transition_id": superseded_declaration["transition_id"],
            "compiler_version": base["compiler_version"],
            "bundle_id": None,
            "candidate_ids": [],
            "family_ids": [],
            "capability_ids": [],
            "expected_complete_card_gain": None,
            "non_harvest_reason": (
                "Corrects one unpublished semantic boundary without changing "
                "card support."
            ),
            "outcome_kind": "non_harvest",
        }

        corrected = _reclassify_unlanded_content_entry(
            superseded,
            declaration=corrected_declaration,
            base=base,
            head=corrected_head,
        )

        self.assertIsNotNone(corrected)
        self.assertEqual(
            corrected,
            _validate_non_harvest_content_entry(corrected),
        )
        self.assertEqual("non_harvest", corrected["outcome_kind"])
        self.assertIsNone(corrected["bundle_id"])
        self.assertEqual(0, corrected["actual_complete_card_gain"])

    def test_pending_semantic_outcome_blocks_the_next_harvest(self):
        inputs = deepcopy(self.work_inputs)
        history = inputs["harvest_outcome_history"]
        latest = history["entries"][-1]["head_receipt"]
        history["semantic_outcome_status"] = "pending"
        history["pending_transition"] = {
            "transition_id": "fixture-semantic-transition",
            "bundle_id": "bundle:fixture-semantic-transition",
            "candidate_ids": ["compiler:fixture-semantic-transition"],
            "family_ids": ["effect_clause:fixture-semantic-transition"],
            "capability_ids": ["effect.fixture_semantic_transition"],
            "expected_complete_card_gain": 50,
            "non_harvest_reason": None,
            "outcome_kind": "harvest",
            "compiler_version": latest["compiler_version"],
            "card_program_schema_version": latest[
                "card_program_schema_version"
            ],
            "semantic_receipt_sha256": {
                path: latest["blobs"][path]["raw_sha256"]
                for path in (
                    "coverage/card-program-coverage-commander.json",
                    "coverage/oracle-coverage-commander.json",
                    "coverage/card-unlock-frontier.json.gz",
                )
            },
            "support_counts": {
                "oracle_exact_cards": latest["oracle_status_counts"][
                    "exact"
                ],
                "trusted_card_programs": latest["trusted_programs"],
                "capability_closed_card_programs": latest[
                    "capability_closed_programs"
                ],
                "oracle_material_residuals": latest[
                    "oracle_material_residuals"
                ],
                "card_program_material_residuals": latest[
                    "card_program_material_residuals"
                ],
                "card_program_ability_records": latest[
                    "card_program_ability_records"
                ],
                "hard_construction_failures": latest[
                    "hard_construction_failures"
                ],
            },
            "grants_gameplay_trust": False,
            "resolution": (
                "Commit the corpus receipt and materialize its immutable "
                "outcome before selecting another semantic harvest."
            ),
        }
        payload = dict(history)
        payload.pop("fingerprint")
        history["fingerprint"] = hashlib.sha256(
            stable_json(payload).encode("utf-8")
        ).hexdigest()

        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        selected = selected_work_candidate(work)

        self.assertIsNotNone(selected)
        self.assertEqual("ci:materialize-harvest-outcome", selected["candidate_id"])
        self.assertEqual("ci_correctness", selected["candidate_class"])
        self.assertEqual(
            "fixture-semantic-transition",
            work["selection_policy"]["pending_harvest_transition_id"],
        )

    def test_semantic_support_change_requires_a_precise_outcome_declaration(self):
        latest = self.work_inputs["harvest_outcome_history"]["entries"][-1][
            "head_receipt"
        ]
        current = {
            "compiler_version": "oracle-ir-v129",
            "card_program_schema_version": 2,
            "semantic_receipt_sha256": {
                path: identity["raw_sha256"]
                for path, identity in latest["blobs"].items()
                if path
                in {
                    "coverage/card-program-coverage-commander.json",
                    "coverage/oracle-coverage-commander.json",
                    "coverage/card-unlock-frontier.json.gz",
                }
            },
            "support_counts": {
                "oracle_exact_cards": 1,
                "trusted_card_programs": 1,
                "capability_closed_card_programs": 1,
                "oracle_material_residuals": 1,
                "card_program_material_residuals": 1,
                "card_program_ability_records": 1,
                "hard_construction_failures": 0,
            },
        }
        current["semantic_receipt_sha256"][
            "coverage/oracle-coverage-commander.json"
        ] = "f" * 64

        with self.assertRaisesRegex(
            HarvestOutcomeHistoryError,
            "requires one transition declaration",
        ):
            _semantic_outcome_state(latest, current, None)

        status, pending = _semantic_outcome_state(
            latest,
            current,
            {
                "transition_id": "fixture-non-harvest",
                "compiler_version": "oracle-ir-v129",
                "bundle_id": None,
                "candidate_ids": [],
                "family_ids": [],
                "capability_ids": [],
                "expected_complete_card_gain": None,
                "non_harvest_reason": (
                    "Compiler identity changed without any support-count gain."
                ),
            },
        )
        self.assertEqual("pending", status)
        self.assertEqual("non_harvest", pending["outcome_kind"])
        self.assertFalse(pending["grants_gameplay_trust"])

    def test_generated_nonviable_measurements_retire_without_trust(self):
        expected = {
            "bundle:fixed-token-creation-contexts",
            "bundle:fixed-exile-contexts",
        }
        coverage = self.catalog["work_selection"]["coverage_family"]
        for candidate_id in expected:
            policy = next(
                row
                for row in self.catalog["work_selection"]["coverage_family"]
                ["candidate_bundles"]
                if row["bundle_id"] == candidate_id
            )
            self.assertEqual(
                "generated_probe",
                policy["measurement_status"],
            )
            self.assertEqual(
                {"measurement_probe_id"},
                {
                    field
                    for field in policy
                    if field.startswith("measurement_")
                    and field != "measurement_status"
                },
            )
            outcome = next(
                row
                for row in self.work_inputs["cohort_measurements"][
                    "measurements"
                ]
                if row["bundle_id"] == candidate_id
            )
            self.assertEqual(
                "retired_below_harvest_floor", outcome["decision"]
            )
            self.assertLess(
                outcome["complete_card_gain"],
                coverage["minimum_complete_card_gain"],
            )
            self.assertLess(
                outcome["exact_ability_gain"],
                coverage["minimum_exact_ability_gain"],
            )
            self.assertLess(
                outcome["material_residual_reduction"],
                coverage["minimum_material_residual_reduction"],
            )
            self.assertFalse(outcome["grants_gameplay_trust"])
            self.assertEqual(
                bundle_measurement_fingerprint(
                    self.work_inputs["card_unlock_frontier"], policy
                ),
                outcome["cohort_fingerprint"],
            )
        measured_outcomes = {
            row["measurement_id"]: row
            for row in self.work_inputs["cohort_measurements"]["measurements"]
        }
        expected_measurements = {
            "measurement:fixed-token-creation-contexts",
            "measurement:fixed-exile-contexts",
        }
        self.assertLessEqual(expected_measurements, set(measured_outcomes))
        self.assertTrue(
            all(
                measured_outcomes[measurement_id]["grants_gameplay_trust"] is False
                for measurement_id in expected_measurements
            )
        )

    def test_fixed_public_numeric_damage_target_probe_is_closed(self):
        bundle_id = "bundle:fixed-public-numeric-damage-targets"
        policy = next(
            row
            for row in self.catalog["work_selection"]["coverage_family"][
                "candidate_bundles"
            ]
            if row["bundle_id"] == bundle_id
        )
        self.assertEqual(
            "fixed-public-numeric-damage-target-existing-owner-v1",
            policy["measurement_probe_id"],
        )
        measurement = next(
            row
            for row in self.work_inputs["cohort_measurements"]["measurements"]
            if row["bundle_id"] == bundle_id
        )
        coverage = self.catalog["work_selection"]["coverage_family"]
        transition = next(
            (
                row
                for row in self.work_inputs["cohort_measurements"][
                    "transition_measurements"
                ]
                if row["measurement"]["bundle_id"] == bundle_id
            ),
            None,
        )
        if transition is not None:
            forecast = transition["measurement"]
            self.assertEqual("bounded_executable", forecast["decision"])
            self.assertGreaterEqual(
                forecast["complete_card_gain"],
                coverage["minimum_complete_card_gain"],
            )
            self.assertGreater(forecast["exact_ability_gain"], 0)
            self.assertGreater(
                forecast["material_residual_reduction"],
                forecast["exact_ability_gain"],
            )
            self.assertFalse(forecast["grants_gameplay_trust"])
        else:
            outcome = next(
                row
                for row in reversed(
                    self.work_inputs["harvest_outcome_history"]["entries"]
                )
                if row.get("bundle_id") == bundle_id
            )
            self.assertGreaterEqual(
                outcome["expected_complete_card_gain"],
                coverage["minimum_complete_card_gain"],
            )
            self.assertGreater(outcome["actual_exact_ability_gain"], 0)
            self.assertGreater(
                outcome["actual_material_residual_reduction"],
                outcome["actual_exact_ability_gain"],
            )
        self.assertIn(
            measurement["decision"],
            {"bounded_executable", "retired_below_harvest_floor"},
        )
        if measurement["decision"] == "retired_below_harvest_floor":
            self.assertLess(
                measurement["complete_card_gain"],
                coverage["minimum_complete_card_gain"],
            )
            self.assertLess(
                measurement["exact_ability_gain"],
                coverage["minimum_exact_ability_gain"],
            )
            self.assertLess(
                measurement["material_residual_reduction"],
                coverage["minimum_material_residual_reduction"],
            )
        self.assertFalse(measurement["grants_gameplay_trust"])
        self.assertEqual(
            bundle_measurement_fingerprint(
                self.work_inputs["card_unlock_frontier"],
                policy,
            ),
            measurement["cohort_fingerprint"],
        )

    def test_fixed_optional_effect_probe_requires_a_closed_event_carrier(self):
        probe_id = "fixed-optional-effect-choice-existing-owner-v1"
        record = SimpleNamespace(
            name="Optional Probe",
            type_line="Enchantment",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        accepted = (
            "Whenever you cast a noncreature spell, you may gain 2 life.",
            "Whenever a land you control enters, you may draw a card.",
        )
        rejected = (
            "You may destroy target artifact.",
            "{2}, {T}: You may create a Treasure token.",
            "Whenever equipped creature attacks, you may draw a card.",
            "You may pay {1}. If you do, draw a card.",
            "You may choose target creature.",
            "You may destroy target artifact if you control a Wizard.",
        )

        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_typed_public_event_probe_uses_integrated_carrier_and_body(self):
        probe_id = "typed-public-event-effect-trigger-existing-owner-v1"
        record = SimpleNamespace(
            name="Public Event Probe",
            type_line="Enchantment",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        accepted = (
            "Whenever a creature attacks, you may gain 1 life.",
            "Whenever an opponent casts a blue spell during your turn, you "
            "may create a 4/4 green Elemental creature token.",
        )
        rejected = (
            "Whenever an opponent discards a card, you may draw a card.",
            "Whenever you sacrifice a creature, you may gain 1 life.",
            "Whenever equipped creature attacks, you may gain 1 life.",
            "Whenever one or more creatures attack, you may gain 1 life.",
            "Whenever a creature attacks, you may choose a card name.",
        )
        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_fixed_optional_mana_payment_probe_uses_integrated_trigger_boundary(self):
        probe_id = "fixed-optional-mana-payment-trigger-existing-owner-v1"
        record = SimpleNamespace(
            name="Payment Probe",
            type_line="Creature — Fixture",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        accepted = (
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "draw a card.",
            "At the beginning of your upkeep, you may pay {2}. If you do, "
            "gain 2 life.",
            "When this creature enters, you may pay {1}. If you do, create a "
            "Treasure token.",
        )
        rejected = (
            "Whenever you cast a creature spell, you may pay {X}. If you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G}. When you do, "
            "draw a card.",
            "Whenever you cast a creature spell, you may pay {G}. If you do, "
            "you may draw a card.",
        )

        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_fixed_battlefield_query_probe_uses_integrated_characteristic_owner(self):
        probe_id = "fixed-battlefield-query-characteristics-existing-owner-v1"
        accepted = (
            "All Sliver creatures get +1/+1.",
            "Attacking creatures get +1/+1.",
            "Creatures your opponents control get -1/-0.",
            "Multicolored creatures you control have flying.",
            "Zombie tokens you control have hexproof and menace.",
            "Each creature you control with a +1/+1 counter on it has trample.",
            "Creatures you control have ward {2}.",
        )
        rejected = (
            "Creatures you control get +1/+1 for each artifact you control.",
            "Creatures you control lose flying.",
            "Creatures you control are blue in addition to their other colors.",
        )
        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_public_state_characteristic_probe_selects_only_new_typed_grammar(self):
        accepted = (
            "Attacking creatures you control get +1/+1.",
            "Untapped creatures you control get +1/+1.",
            "Modified creatures you control have trample.",
            "This creature has indestructible as long as it is tapped.",
            "As long as this creature is equipped, it gets +2/+2 and has flying.",
            "As long as enchanted creature is black, it gets +1/+1.",
            "Artifacts you control have shroud as long as you control "
            "three or more artifacts.",
        )
        rejected = (
            "Creatures you control get +1/+1.",
            "Creatures you control get +1/+1 for each artifact you control.",
            "Creatures you control have flying as long as you control "
            "an artifact with flying.",
            "Artifacts you control have shroud as long as you control "
            "three artifacts.",
            "Artifacts you control have shroud as long as an opponent "
            "controls two or more artifacts.",
            "Attacking tapped creatures you control have flying.",
            "Attacking creatures you control with a +1/+1 counter on them "
            "have trample.",
            "Creatures you control are blue in addition to their other colors.",
            'During your turn, this creature has "{T}: Draw a card."',
        )
        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_typed_public_state_characteristic_query(
                        source,
                        source_name="Selector Fixture",
                    )
                )
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_typed_public_state_characteristic_query(
                        source,
                        source_name="Selector Fixture",
                    )
                )

    def test_fixed_regeneration_probe_uses_closed_contextual_owners(self):
        probe_id = "fixed-regeneration-existing-owner-v1"
        spell = SimpleNamespace(
            name="Death Ward",
            type_line="Instant",
            oracle_text="Regenerate target creature.",
            faces=(),
        )
        aura = SimpleNamespace(
            name="Gaea's Embrace",
            type_line="Enchantment — Aura",
            oracle_text="{G}: Regenerate enchanted creature.",
            faces=(),
        )
        creature = SimpleNamespace(
            name="Cromat",
            type_line="Legendary Creature — Illusion",
            oracle_text="{B}{G}: Regenerate Cromat.",
            faces=(),
        )
        ability = {"face_id": "front"}
        for record, source in (
            (spell, spell.oracle_text),
            (spell, "Regenerate target Elf."),
            (aura, aura.oracle_text),
            (creature, creature.oracle_text),
            (
                spell,
                "Destroy target creature. It can't be regenerated.",
            ),
            (
                spell,
                "Destroy all creatures. They can't be regenerated.",
            ),
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in (
            "Regenerate target creature with power X or less.",
            "Regenerate two target creatures.",
            "Destroy target creature. It can't be regenerated if it attacked.",
            "Destroy target creature. Draw a card for each creature destroyed this way.",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=spell,
                        ability=ability,
                    )
                )

    def test_fixed_library_selection_probe_uses_complete_partition_grammar(self):
        probe_id = "fixed-library-selection-existing-owner-v1"
        accepted = (
            "Look at the top three cards of your library. Put one of them "
            "into your hand and the rest into your graveyard.",
            "{2}, {T}: Look at the top three cards of your library. You may "
            "reveal a creature card from among them and put it into your hand. "
            "Put the rest on the bottom of your library in any order.",
            "When this artifact enters, reveal the top two cards of your "
            "library. Put all land cards revealed this way into your hand and "
            "the rest into your graveyard.",
            "• Look at the top four cards of your library. Put up to two "
            "instant and/or sorcery cards from among them into your hand and "
            "the rest into your graveyard.",
        )
        rejected = (
            "Look at the top X cards of your library. Put one into your hand "
            "and the rest into your graveyard.",
            "Look at the top three cards of target player's library. Put one "
            "into your hand and the rest into their graveyard.",
            "Look at the top three cards of your library. Put a creature card "
            "with mana value 2 or less into your hand and the rest into your "
            "graveyard.",
            "Look at the top three cards of your library. Put one into your "
            "hand and the rest into your graveyard. You gain 3 life.",
        )
        for source in accepted:
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in rejected:
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_spell_cast_characteristic_probe_uses_closed_event_and_body(self):
        probe_id = (
            "fixed-spell-cast-characteristic-trigger-existing-owner-v2"
        )
        record = SimpleNamespace(
            name="Characteristic trigger source",
            type_line="Artifact",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "Whenever you cast a white spell, draw a card.",
            "Whenever a player casts a Spirit or Arcane spell, you gain 1 life.",
            "Whenever an opponent casts a colorless or multicolored spell, scry 1.",
            "Whenever you cast a Spirit or Arcane spell, regenerate target creature.",
            (
                "Whenever you cast a Spirit or Arcane spell, you may return "
                "Characteristic trigger source to its owner's hand."
            ),
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in (
            "Whenever you cast a spell with mana value 3, draw a card.",
            "Whenever you cast a historic spell, draw a card.",
            "Whenever you cast a Spirit spell, perform an unsupported action.",
            (
                "Whenever you cast a Spirit or Arcane spell, regenerate "
                "target creature with power X or less."
            ),
            (
                "Whenever you cast a Spirit or Arcane spell, you may return "
                "Characteristic trigger source to its owner's hand and perform an unsupported action."
            ),
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_typed_spell_cast_fact_probe_uses_extended_event_and_body(self):
        probe_id = "typed-spell-cast-fact-predicate-existing-owner-v1"
        record = SimpleNamespace(
            name="Extended cast trigger source",
            type_line="Artifact",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "When you cast this spell, draw a card.",
            "Whenever you cast your second spell each turn, you gain 1 life.",
            "Whenever you cast a historic spell, scry 1.",
            (
                "Whenever you cast a historic spell, draw a card. "
                "(Artifacts, legendaries, and Sagas are historic.)"
            ),
            "Whenever you cast a green permanent spell, draw a card.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in (
            "Whenever you cast a white spell, draw a card.",
            "Whenever you cast a spell with mana value X, draw a card.",
            "Whenever you cast your second spell each turn, do the impossible.",
            "Whenever you cast or copy a spell, draw a card.",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_query_characteristic_probes_preserve_completed_grammar_identity(self):
        old_probe = "typed-query-self-characteristic-existing-owner-v1"
        gated_probe = "query-gated-self-characteristic-existing-owner-v1"
        old_sources = (
            "This creature gets +1/+1 for each artifact you control.",
            "This creature gets +2/+2 as long as you control three or more "
            "artifacts.",
        )
        gated_sources = (
            "As long as you control an artifact, this creature gets +2/+0 "
            "and has flying.",
            "This creature has flying as long as you control an artifact.",
        )
        for source in old_sources:
            with self.subTest(source=source, probe=old_probe):
                self.assertTrue(
                    _matches_query_self_characteristic_probe(
                        old_probe,
                        source,
                        source_name="Probe Source",
                    )
                )
                self.assertFalse(
                    _matches_query_self_characteristic_probe(
                        gated_probe,
                        source,
                        source_name="Probe Source",
                    )
                )
        for source in gated_sources:
            with self.subTest(source=source, probe=gated_probe):
                self.assertFalse(
                    _matches_query_self_characteristic_probe(
                        old_probe,
                        source,
                        source_name="Probe Source",
                    )
                )
                self.assertTrue(
                    _matches_query_self_characteristic_probe(
                        gated_probe,
                        source,
                        source_name="Probe Source",
                    )
                )

    def test_source_pronoun_damage_trigger_probe_is_bounded_and_contextual(self):
        probe_id = "fixed-source-pronoun-damage-trigger-existing-owner-v1"
        record = SimpleNamespace(
            name="Damage trigger source",
            type_line="Creature — Archer",
            oracle_text="",
            faces=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "When this creature enters, it deals 1 damage to any target.",
            "When Damage trigger source dies, it deals 2 damage to target "
            "creature.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in (
            "When this creature leaves the battlefield, it deals 1 damage "
            "to any target.",
            "When this creature enters, it deals X damage to any target.",
            "When this creature dies, it deals 2 damage to any target and "
            "you gain 2 life.",
            "Whenever another creature enters, it deals 1 damage to any target.",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_current_work_selection_policy_version_is_supported(self):
        queue = build_rules_dependency_queue_from_root(ROOT)

        self.assertEqual(11, queue["work_selection"]["policy_version"])

    def test_fixed_face_down_lifecycle_probe_is_closed(self):
        probe_id = "fixed-face-down-lifecycle-existing-owner-v1"
        for source in (
            "Disguise {4}{W} (You may cast this card face down for {3}.)",
            "Disguise {W/U}",
            "Megamorph {5}{G}",
            "When this creature is turned face up, draw a card.",
            "Whenever this Equipment is turned face up, attach it to target "
            "creature you control.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "Morph {3}",
            "Disguise {2/W}",
            "Disguise {W/P}",
            "Megamorph {X}{G}",
            "Whenever a permanent is turned face up, draw a card.",
            "When another creature is turned face up, draw a card.",
            "When this creature turns face up, draw a card.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_fixed_attachment_action_probe_is_bounded_and_cross_context(self):
        probe_id = "fixed-attachment-actions-existing-owner-v1"
        equipment = SimpleNamespace(
            name="Probe Equipment",
            type_line="Artifact — Equipment",
            oracle_text="",
            faces=(),
            keywords=("Equip", "Living Weapon", "For Mirrodin!"),
        )
        aura = SimpleNamespace(
            name="Probe Aura",
            type_line="Enchantment — Aura",
            oracle_text="",
            faces=(),
            keywords=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "When this Equipment enters, attach it to target creature you control.",
            "Living weapon (When this Equipment enters, create a 0/0 black "
            "Phyrexian Germ creature token, then attach this to it.)",
            "For Mirrodin! (When this Equipment enters, create a 2/2 red "
            "Rebel creature token, then attach this to it.)",
            "Equip creature token {1}",
            "Equip commander {2}",
            "Equip legendary creature {3}",
            "Equip Human {1}",
            "Equip {0}. Activate only once each turn.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=equipment,
                        ability=ability,
                    )
                )
        for source in (
            "{3}{U}: Attach this Aura to target creature.",
            "{2}{U}: Attach this Aura to target creature other than enchanted creature.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=aura,
                        ability=ability,
                    )
                )
        for source in (
            "Equip {3}",
            "Equip Human {W/U}",
            "Equip Human—Discard a card",
            "When this Equipment enters, attach it to target creature an opponent controls.",
            "Attach target Equipment to target creature.",
            "Living Weapon — Create two Germ tokens.",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=equipment,
                        ability=ability,
                    )
                )

    def test_fixed_casting_surface_probe_is_closed(self):
        probe_id = "fixed-casting-surface-existing-owner-v2"
        for source in (
            "Buyback {3}",
            "Dash {1}{R}",
            "Warp {2}{U}",
            "Retrace",
            "Blitz {1}{R}",
            "Sneak {1}{R}",
            "Web-slinging {1}{G}",
            "Creature spells with flying you cast cost {1} less to cast.",
            "Artifact spells your opponents cast cost {2} more to cast.",
            "The first creature spell you cast each turn costs {1} less to cast.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "Buyback—Discard a card.",
            "Dash {X}{R}",
            "Warp {W/U}",
            "Retrace—Discard two lands.",
            "Spells of the chosen type cost {1} less to cast.",
            "This spell costs {1} less to cast if it targets a creature.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_fixed_activation_zone_change_predicate_probe_is_closed(self):
        probe_id = (
            "fixed-activation-zone-change-predicates-existing-owner-v2"
        )
        record = SimpleNamespace(
            name="Fixed Cost Probe",
            type_line="Creature — Goblin",
            oracle_text="",
            keywords=(),
            faces=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "{1}, {T}, Sacrifice another creature or artifact: Draw a card.",
            "Sacrifice another creature or a Treasure: Draw a card.",
            "Sacrifice an artifact or another creature: Draw a card.",
            "Sacrifice another creature or token: Draw a card.",
            "Sacrifice another creature or Vehicle: Draw a card.",
            "Sacrifice an Eldrazi Scion: Draw a card.",
            "Sacrifice a Caribou token: Draw a card.",
            "Sacrifice another black creature: Draw a card.",
            "Sacrifice another Vampire or Zombie: Draw a card.",
            "Sacrifice an artifact token: Draw a card.",
            "Sacrifice a snow Mountain: Draw a card.",
            "Sacrifice a nonland permanent: Draw a card.",
            "Sacrifice a noncreature artifact: Draw a card.",
            "Sacrifice an artifact creature: Draw a card.",
            "Sacrifice a Forest or Plains: Draw a card.",
            "Exile a card from your graveyard: Draw a card.",
            "Sacrifice another creature: Add {B}.",
            "Sacrifice a creature with defender: Draw a card.",
            "Sacrifice a creature with defender: Add {B}.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )
        for source in (
            "Sacrifice two Goblins, Discard two cards: Draw a card.",
            "Sacrifice another creature or a Clue: Draw a card.",
            "Sacrifice a land or another creature: Draw a card.",
            "Sacrifice another creature or creature token: Draw a card.",
            "Sacrifice another creature or tapped Vehicle: Draw a card.",
            "Sacrifice a creature with defender or flying: Draw a card.",
            "Sacrifice a modified creature: Draw a card.",
            "Sacrifice this creature, Sacrifice another creature: Draw a card.",
            "{W/U}, Sacrifice another creature: Draw a card.",
            "Sacrifice a creature with defender or flying: Add {B}.",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=record,
                        ability=ability,
                    )
                )

    def test_ordinary_saga_chapter_program_probe_is_closed(self):
        probe_id = "ordinary-saga-chapter-programs-existing-owner-v1"
        saga = SimpleNamespace(
            name="Ordinary Saga Probe",
            type_line="Enchantment — Saga",
            oracle_text="I — Draw a card.",
            keywords=(),
            faces=(),
        )
        ability = {"face_id": "front"}
        for source in (
            "I — Draw a card.",
            "II, III — You gain 2 life.",
            "XI — Draw a card.",
            "IX, X, XI — You gain 2 life.",
        ):
            with self.subTest(source=source):
                self.assertTrue(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=saga,
                        ability=ability,
                    )
                )
        for source in (
            "III, II — Draw a card.",
            "I, I — Draw a card.",
            "IIX — Draw a card.",
            "IX, X, IIX — You gain 2 life.",
            "I —",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=saga,
                        ability=ability,
                    )
                )
        non_saga = SimpleNamespace(
            **{**saga.__dict__, "type_line": "Enchantment"}
        )
        self.assertFalse(
            _matches_probe(
                probe_id,
                "I — Draw a card.",
                card_record=non_saga,
                ability=ability,
            )
        )

    def test_self_spell_cost_reduction_probe_is_closed(self):
        probe_id = "fixed-self-spell-cost-reduction-existing-owner-v1"
        for source in (
            "This spell costs {2} less to cast if you control a Wizard.",
            "This spell costs {1} less to cast for each creature card in your graveyard.",
            "This spell costs {X} less to cast, where X is the total mana value of noncreature artifacts you control.",
            "This spell costs {3} less to cast if a creature died this turn.",
            "Domain — This spell costs {1} less to cast for each basic land type among lands you control.",
            "This spell costs {G} less to cast for each green creature you control.",
            "This spell costs {X} less to cast, where X is the total power of creatures you control.",
            "This spell costs {1} less to cast for each card you've drawn this turn.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "This spell costs {2} less to cast if it targets a tapped creature.",
            "This spell costs {1} less to cast for each card you've scried this turn.",
            "This spell costs {X} less to cast, where X is the total power of creature cards in your graveyard.",
            "This spell costs {1} less to cast for each card with an Adventure in your graveyard.",
            "The first spell you cast each turn costs {1} less to cast.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_spell_history_transformation_probe_is_closed_and_accounted(self):
        probe_id = "spell-history-transformations-existing-owner-v1"
        for source in (
            "Daybound (If a player casts no spells, it becomes night.)",
            "Nightbound",
            "At the beginning of each upkeep, if no spells were cast last "
            "turn, transform this creature.",
            "At the beginning of each upkeep, if a player cast two or more "
            "spells last turn, transform Arin.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "At the beginning of your upkeep, if no spells were cast last "
            "turn, transform this creature.",
            "At the beginning of each upkeep, if a player cast three or more "
            "spells last turn, transform this creature.",
            "It becomes night.",
            "Convert this creature.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

        record = SimpleNamespace(
            oracle_id="fixture:spell-history-transform",
            name="Day Face // Night Face",
            oracle_text="Daybound",
            faces=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "exact_ability_count": 1,
                    "abilities": [
                        {
                            "face_id": "front",
                            "source_line": 1,
                            "status": "residual",
                        }
                    ],
                }
            ]
        }
        compiled = SimpleNamespace(
            status="exact",
            material_residuals=(),
            faces=(
                SimpleNamespace(
                    nodes=(
                        SimpleNamespace(
                            exact=True,
                            template_id="daybound-static-v1",
                        ),
                    )
                ),
            ),
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _spell_history_transformation_measurement(
                frontier=frontier,
                bundle_id="bundle:spell-history-transformations",
                probe_id=probe_id,
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_fixed_token_production_probe_is_closed_and_accounted(self):
        probe_id = "fixed-token-production-existing-owner-v1"
        for source in (
            "Investigate three times.",
            "Create a tapped Powerstone token.",
            "Create a token that's a copy of target creature.",
            "Create Voja, a legendary 2/2 green and white Wolf creature "
            "token.",
            "Create a 1/1 red Warrior creature token tapped and attacking.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        afterlife = SimpleNamespace(keywords=("Afterlife",))
        self.assertTrue(
            _matches_probe(
                probe_id,
                "Afterlife 1, afterlife 1",
                card_record=afterlife,
            )
        )
        for source in (
            "Investigate X times.",
            "Create a token that's a copy of this creature.",
            "Create a Wicked Role token attached to target creature.",
            "Create a 1/1 red Warrior creature token blocking target attacking creature.",
            "Afterlife 21",
        ):
            with self.subTest(source=source):
                self.assertFalse(
                    _matches_probe(
                        probe_id,
                        source,
                        card_record=afterlife,
                    )
                )

        record = SimpleNamespace(
            oracle_id="fixture:fixed-token-production",
            name="Token Fixture",
            oracle_text="Create a Powerstone token.",
            faces=(),
            keywords=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "partial",
                    "exact_ability_count": 1,
                    "minimum_known_blocker_set": [
                        "effect_clause:create-token"
                    ],
                    "abilities": [
                        {"residuals": [{"family_ids": []}]},
                        {"residuals": [{"family_ids": []}]},
                    ],
                }
            ]
        }
        compiled = SimpleNamespace(
            status="exact",
            material_residuals=(),
            faces=(
                SimpleNamespace(
                    nodes=(
                        SimpleNamespace(exact=True),
                        SimpleNamespace(exact=True),
                        SimpleNamespace(exact=True),
                    )
                ),
            ),
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _fixed_token_production_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-token-production",
                probe_id=probe_id,
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(2, measurement["material_residual_reduction"])

    def test_typed_quoted_grant_probe_counts_outer_and_inner_nodes(self):
        source = (
            'Creatures you control have "{T}: This creature deals 1 damage '
            'to any target."'
        )
        record = SimpleNamespace(
            oracle_id="fixture:typed-query-grant",
            name="Typed query grant fixture",
            oracle_text=source,
            type_line="Enchantment",
            faces=(),
        )
        family = "continuous_layer:continuous-effect-layers-and-dependencies"
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "blockers": {"canonical_family_ids": [family]},
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "exact_ability_count": 0,
                    "minimum_known_blocker_set": [family],
                    "abilities": [ability],
                }
            ]
        }
        outer = SimpleNamespace(
            exact=True,
            kind="static_ability",
            template_id="continuous-fixed-query-granted-ability-v1",
            span=SimpleNamespace(line=1),
        )
        inner = SimpleNamespace(
            exact=True,
            kind="granted_activated_ability",
            template_id="damage-source-fixed-v1",
            span=SimpleNamespace(line=1),
        )
        compiled = SimpleNamespace(
            faces=(
                SimpleNamespace(face_id="front", nodes=(outer, inner)),
            ),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _typed_quoted_ability_grant_measurement(
                frontier=frontier,
                bundle_id="bundle:typed-quoted-ability-grants",
                probe_id="typed-quoted-ability-grant-existing-owner-v1",
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 2,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual(
            1,
            measurement["candidate_accounting"]["affected_oracle_carriers"],
        )

    def test_partner_with_probe_counts_both_typed_abilities_per_carrier(self):
        source = "Partner with Named Partner Beta"
        record = SimpleNamespace(
            oracle_id="fixture:partner-with",
            name="Named Partner Alpha",
            oracle_text=source,
            type_line="Legendary Creature — Human",
            faces=(),
        )
        family = "continuous_layer:continuous-effect-layers-and-dependencies"
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "blockers": {"canonical_family_ids": [family]},
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "exact_ability_count": 0,
                    "minimum_known_blocker_set": [family],
                    "abilities": [ability],
                }
            ]
        }
        pairing = SimpleNamespace(
            exact=True,
            template_id="commander-pairing-eligibility-v1",
            span=SimpleNamespace(line=1),
        )
        search = SimpleNamespace(
            exact=True,
            template_id="partner-with-entry-search-v1",
            span=SimpleNamespace(line=1),
        )
        compiled = SimpleNamespace(
            faces=(
                SimpleNamespace(face_id="front", nodes=(pairing, search)),
            ),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _partner_with_measurement(
                frontier=frontier,
                bundle_id="bundle:partner-with",
                probe_id="partner-with-existing-owner-v1",
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 2,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual(
            1,
            measurement["candidate_accounting"]["affected_oracle_carriers"],
        )

    def test_fixed_mana_madness_probe_counts_both_rules_abilities(self):
        source = "Madness {B}"
        record = SimpleNamespace(
            oracle_id="fixture:fixed-mana-madness",
            name="Fixed Madness fixture",
            oracle_text=source,
            type_line="Sorcery",
            keywords=("Madness",),
            faces=(),
        )
        family = "continuous_layer:continuous-effect-layers-and-dependencies"
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "blockers": {"canonical_family_ids": [family]},
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "exact_ability_count": 0,
                    "minimum_known_blocker_set": [family],
                    "abilities": [ability],
                }
            ]
        }
        replacement = SimpleNamespace(
            exact=True,
            template_id="madness-discard-replacement-v1",
            span=SimpleNamespace(line=1),
        )
        trigger = SimpleNamespace(
            exact=True,
            template_id="madness-cast-trigger-v1",
            span=SimpleNamespace(line=1),
        )
        compiled = SimpleNamespace(
            faces=(
                SimpleNamespace(
                    face_id="front",
                    nodes=(replacement, trigger),
                ),
            ),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _fixed_mana_madness_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-mana-madness",
                probe_id="fixed-mana-madness-existing-owner-v1",
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 2,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_transition_measurement_reuse_requires_current_semantic_inputs(self):
        receipt = {
            "receipt_fingerprint": "receipt",
            "frontier_fingerprint": "frontier",
            "oracle_source_sha256": "oracle",
            "measurement": {"cohort_fingerprint": "cohort"},
        }
        self.assertTrue(
            _preserved_transition_is_current(
                receipt,
                frontier_fingerprint="frontier",
                oracle_source_sha256="oracle",
                cohort_fingerprint="cohort",
            )
        )
        for field, value in (
            ("frontier_fingerprint", "changed-frontier"),
            ("oracle_source_sha256", "changed-oracle"),
        ):
            with self.subTest(field=field):
                stale = deepcopy(receipt)
                stale[field] = value
                self.assertFalse(
                    _preserved_transition_is_current(
                        stale,
                        frontier_fingerprint="frontier",
                        oracle_source_sha256="oracle",
                        cohort_fingerprint="cohort",
                    )
                )
        stale = deepcopy(receipt)
        stale["measurement"]["cohort_fingerprint"] = "changed-cohort"
        self.assertFalse(
            _preserved_transition_is_current(
                stale,
                frontier_fingerprint="frontier",
                oracle_source_sha256="oracle",
                cohort_fingerprint="cohort",
            )
        )
        landed = deepcopy(receipt)
        landed["frontier_fingerprint"] = "source-frontier"
        self.assertFalse(
            _preserved_transition_is_current(
                landed,
                frontier_fingerprint="generated-frontier",
                oracle_source_sha256="oracle",
                cohort_fingerprint="generated-cohort",
                completed_receipt_fingerprints=frozenset({"receipt"}),
            )
        )
        landed["measurement"]["cohort_fingerprint"] = "generated-cohort"
        self.assertTrue(
            _preserved_transition_is_current(
                landed,
                frontier_fingerprint="generated-frontier",
                oracle_source_sha256="oracle",
                cohort_fingerprint="generated-cohort",
                completed_receipt_fingerprints=frozenset({"receipt"}),
            )
        )
        self.assertFalse(
            _preserved_transition_is_current(
                receipt,
                frontier_fingerprint="frontier",
                oracle_source_sha256="oracle",
                cohort_fingerprint="cohort",
                probe_id="corrected-probe",
                completed_receipt_fingerprints=frozenset({"receipt"}),
            )
        )
        self.assertFalse(
            _preserved_transition_is_current(
                landed,
                frontier_fingerprint="generated-frontier",
                oracle_source_sha256="changed-oracle",
                cohort_fingerprint="generated-cohort",
                completed_receipt_fingerprints=frozenset({"receipt"}),
            )
        )

    def test_completed_corrected_measurement_reuses_without_history(self):
        receipt = {
            "receipt_fingerprint": "receipt-v2",
            "oracle_source_sha256": "oracle",
            "measurement": {
                "cohort_fingerprint": "cohort-v2",
                "probe_id": "probe-v2",
            },
        }
        self.assertTrue(
            _completed_transition_measurement_is_current(
                receipt,
                oracle_source_sha256="oracle",
                cohort_fingerprint="cohort-v2",
                probe_id="probe-v2",
                completed_receipt_fingerprints=frozenset({"receipt-v2"}),
            )
        )
        for field, value in (
            ("oracle_source_sha256", "changed-oracle"),
            ("cohort_fingerprint", "cohort-v3"),
            ("probe_id", "probe-v3"),
            ("completed_receipt_fingerprints", frozenset()),
        ):
            arguments = {
                "oracle_source_sha256": "oracle",
                "cohort_fingerprint": "cohort-v2",
                "probe_id": "probe-v2",
                "completed_receipt_fingerprints": frozenset({"receipt-v2"}),
            }
            arguments[field] = value
            with self.subTest(field=field):
                self.assertFalse(
                    _completed_transition_measurement_is_current(
                        receipt,
                        **arguments,
                    )
                )

    def test_completed_corrected_measurement_rejects_stale_cohort(self):
        receipt = {
            "receipt_fingerprint": "receipt-v2",
            "oracle_source_sha256": "oracle",
            "measurement": {
                "cohort_fingerprint": "old-cohort",
                "probe_id": "probe-v2",
            },
        }
        self.assertFalse(
            _completed_transition_measurement_is_current(
                receipt,
                oracle_source_sha256="oracle",
                cohort_fingerprint="current-cohort",
                probe_id="probe-v2",
                completed_receipt_fingerprints=frozenset({"receipt-v2"}),
            )
        )

    def test_new_cohort_on_artifact_only_branch_uses_verified_base_not_generated_head(self):
        from scripts import update_work_selection_cohort_measurements as owner
        from scripts import harvest_outcome_history as history

        base = "e" * 40
        raw = gzip.compress(json.dumps({"fingerprint": "verified-main"}).encode(), mtime=0)
        reports = {"coverage/card-unlock-frontier.json.gz": ("b" * 40, raw)}
        absent = SimpleNamespace(returncode=1, stdout=b"")
        ok = SimpleNamespace(returncode=0, stdout=b"")
        with (mock.patch.object(owner, "os", SimpleNamespace(environ={
                  "HARVEST_HISTORY_BASE_SHA": base, "GITHUB_REPOSITORY": "org/repo",
              })),
              mock.patch.object(owner, "read_json", return_value={}),
              mock.patch.object(owner, "run_git", side_effect=[absent, ok, absent, ok]) as git,
              mock.patch.object(history, "durable_report_blobs", return_value=reports) as read):
            self.assertEqual({"fingerprint": "verified-main"}, owner._source_checkpoint_frontier("new"))
            self.assertEqual(("fetch", "--no-tags", "--depth=1", "origin", base), git.call_args.args[1:])
            read.assert_called_once_with(owner.ROOT, base, base_bundle=None)

        with (mock.patch.object(owner, "os", SimpleNamespace(environ={"HARVEST_HISTORY_BASE_SHA": base})),
              mock.patch.object(owner, "read_json", return_value={}),
              mock.patch.object(owner, "run_git", side_effect=[absent, ok, ok]),
              mock.patch.object(history, "durable_report_blobs", side_effect=ValueError("stale bundle")) as read):
            with self.assertRaisesRegex(ValueError, "stale bundle"):
                owner._source_checkpoint_frontier("new", base_bundle=Path("base.zip"))
            read.assert_called_once_with(owner.ROOT, base, base_bundle=Path("base.zip"))

    def test_new_cohort_never_replaces_a_corrupt_or_unreadable_tracked_checkpoint(self):
        from scripts import update_work_selection_cohort_measurements as owner

        failed = SimpleNamespace(returncode=1, stdout=b"")
        tracked = SimpleNamespace(returncode=0, stdout=b"tracked")
        with (mock.patch.object(owner, "read_json", return_value={}),
              mock.patch.object(owner, "_untracked_checkpoint_frontier") as recover):
            for results in ([failed, failed], [failed, tracked], [tracked]):
                with mock.patch.object(owner, "run_git", side_effect=results), self.assertRaises(ValueError):
                    owner._source_checkpoint_frontier("new")
            recover.assert_not_called()
        for value in ("", "main", "0" * 40, "not-a-sha"):
            with (mock.patch.object(owner, "os", SimpleNamespace(environ={"HARVEST_HISTORY_BASE_SHA": value})),
                  self.assertRaises(ValueError)):
                owner._untracked_checkpoint_frontier(None)

    def test_transition_probe_recovers_immutable_source_frontier(self):
        from scripts import update_work_selection_cohort_measurements as owner

        transition_id = "fixture-immutable-source"
        blob_id = "b" * 40
        frontier = {"fingerprint": "a" * 64}
        entry = {
            "transition_id": transition_id,
            "measurement_id": "measurement:fixture",
            "measurement_frontier_fingerprint": frontier["fingerprint"],
            "base_receipt": {
                "blobs": {"coverage/card-unlock-frontier.json.gz": {"git_blob_oid": blob_id}},
            },
        }
        with tempfile.TemporaryDirectory() as temporary:
            history = Path(temporary) / "history.json"
            policy = Path(temporary) / "policy.json"
            history.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
            policy.write_text('{"work_selection": {}}', encoding="utf-8")
            with (
                mock.patch.object(owner, "HARVEST_HISTORY", history),
                mock.patch.object(owner, "POLICY", policy),
                mock.patch("scripts.tooling_io.subprocess.run") as git,
            ):
                git.return_value = SimpleNamespace(
                    returncode=0, stdout=gzip.compress(json.dumps(frontier).encode("utf-8"), mtime=0),
                )
                self.assertEqual(frontier, _source_checkpoint_frontier(transition_id))
                self.assertEqual(["git", "cat-file", "blob", blob_id], git.call_args.args[0])
                git.return_value = SimpleNamespace(
                    returncode=0, stdout=gzip.compress(b'{"fingerprint": "wrong"}', mtime=0),
                )
                with self.assertRaisesRegex(ValueError, "base-frontier identity is inconsistent"):
                    _source_checkpoint_frontier(transition_id)
                unmeasured = {
                    key: value for key, value in entry.items()
                    if key not in {"measurement_id", "measurement_frontier_fingerprint"}
                }
                history.write_text(json.dumps({"entries": [unmeasured]}), encoding="utf-8")
                git.reset_mock()
                with self.assertRaisesRegex(ValueError, "lacks its immutable base-frontier identity"):
                    _source_checkpoint_frontier(transition_id)
                git.assert_not_called()

    def test_non_harvest_declaration_does_not_read_a_measurement_frontier(self):
        from scripts import update_work_selection_cohort_measurements as owner

        with tempfile.TemporaryDirectory() as temporary:
            policy = Path(temporary) / "policy.json"
            policy.write_text(json.dumps({"work_selection": {
                "semantic_transition_declaration": {
                    "transition_id": "fixture-non-harvest",
                    "bundle_id": None,
                    "non_harvest_reason": "Preserve compiled behavior while reusing an existing owner.",
                },
            }}), encoding="utf-8")
            with (
                mock.patch.object(owner, "POLICY", policy),
                mock.patch.object(owner, "_source_checkpoint_frontier") as read_frontier,
            ):
                self.assertEqual([], _transition_measurements(records={}, coverage={}, bundles=[]))
            read_frontier.assert_not_called()

    def _conservative_frontier_advance(self):
        history=json.loads((ROOT/'coverage/harvest-outcome-history.json').read_text(encoding='utf-8'))
        path='coverage/card-unlock-frontier.json.gz'
        for entry in reversed(history['non_harvest_transitions']):
            if ADMISSION_RECOVERY_IDS in entry or CATALOG_SNAPSHOT_CHANGE in entry:
                continue
            before=entry['base_receipt']['blobs'][path]['git_blob_oid']
            after=entry['head_receipt']['blobs'][path]['git_blob_oid']
            if before==after:
                continue
            raw=subprocess.check_output(['git','cat-file','blob',before],cwd=ROOT)
            from quorune.frontier_storage import unpack_frontier_document
            original=unpack_frontier_document(json.loads(gzip.decompress(raw)))
            current=unpack_frontier_document(json.loads(gzip.decompress(subprocess.check_output(['git','cat-file','blob',after],cwd=ROOT))))
            if original['fingerprint']!=current['fingerprint']:
                return entry,original,raw
        self.fail('Expected an immutable conservative main-frontier advance in the journal')

    def test_measurement_frontier_survives_conservative_main_advance(self):
        import scripts.update_work_selection_cohort_measurements as owner
        entry,original,_=self._conservative_frontier_advance()
        outcome={'transition_id':'fixture-original-measurement',
            'measurement_frontier_fingerprint':original['fingerprint'],
            'base_receipt':entry['head_receipt']}
        journal={'entries':[outcome],'non_harvest_transitions':[entry]}
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'history.json'
            path.write_text(json.dumps(journal),encoding='utf-8',newline='\n')
            before=path.read_bytes()
            with mock.patch.object(owner,'HARVEST_HISTORY',path):
                self.assertEqual(original,owner._source_checkpoint_frontier(outcome['transition_id']))
                self.assertEqual(before,path.read_bytes())
                path.write_text(json.dumps({**journal,'non_harvest_transitions':[]}),encoding='utf-8',newline='\n')
                with self.assertRaisesRegex(ValueError,'base-frontier identity is inconsistent'):
                    owner._source_checkpoint_frontier(outcome['transition_id'])

    def test_measurement_frontier_recovery_rejects_corrupt_provenance(self):
        import scripts.update_work_selection_cohort_measurements as owner
        from scripts.harvest_outcome_history import _hash
        entry,original,_=self._conservative_frontier_advance()
        outcome={'transition_id':'fixture-original-measurement',
            'measurement_frontier_fingerprint':original['fingerprint'],
            'base_receipt':entry['head_receipt']}
        journal={'entries':[outcome],'non_harvest_transitions':[entry]}
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'history.json'
            with mock.patch.object(owner,'HARVEST_HISTORY',path):
                invalid=deepcopy(journal)
                invalid['non_harvest_transitions'][0]['entry_fingerprint']='0'*64
                path.write_text(json.dumps(invalid),encoding='utf-8',newline='\n')
                with self.assertRaisesRegex(ValueError,'non-harvest transition is malformed'):
                    owner._source_checkpoint_frontier(outcome['transition_id'])
                invalid=deepcopy(journal)
                invalid['entries'][0]['measurement_frontier_fingerprint']='0'*64
                path.write_text(json.dumps(invalid),encoding='utf-8',newline='\n')
                with self.assertRaisesRegex(ValueError,'base-frontier identity is inconsistent'):
                    owner._source_checkpoint_frontier(outcome['transition_id'])
                invalid=deepcopy(journal)
                row=invalid['non_harvest_transitions'][0]
                row['base_receipt']['blobs']['coverage/card-unlock-frontier.json.gz']['raw_sha256']='f'*64
                row['base_receipt']['content_fingerprint']=_receipt_content_fingerprint(row['base_receipt'])
                row['entry_fingerprint']=_hash({k:v for k,v in row.items() if k!='entry_fingerprint'})
                path.write_text(json.dumps(invalid),encoding='utf-8',newline='\n')
                with self.assertRaisesRegex(ValueError,'blob hash is inconsistent'):
                    owner._source_checkpoint_frontier(outcome['transition_id'])

    def test_measurement_frontier_recovery_reads_exact_blob_in_shallow_checkout(self):
        import scripts.update_work_selection_cohort_measurements as owner
        entry,original,raw=self._conservative_frontier_advance()
        old_oid=entry['base_receipt']['blobs']['coverage/card-unlock-frontier.json.gz']['git_blob_oid']
        outcome={'transition_id':'fixture-original-measurement',
            'measurement_frontier_fingerprint':original['fingerprint'],
            'base_receipt':entry['head_receipt']}
        real_run=subprocess.run
        def shallow_run(command,*args,**kwargs):
            if command==['git','cat-file','blob',old_oid]:
                return SimpleNamespace(returncode=1,stdout=b'')
            return real_run(command,*args,**kwargs)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'history.json'
            path.write_text(json.dumps({'entries':[outcome],'non_harvest_transitions':[entry]}),encoding='utf-8',newline='\n')
            with mock.patch.object(owner,'HARVEST_HISTORY',path), mock.patch('scripts.tooling_io.subprocess.run',side_effect=shallow_run), mock.patch.object(owner,'_remote_git_blob',return_value=raw) as remote:
                self.assertEqual(original,owner._source_checkpoint_frontier(outcome['transition_id']))
                remote.assert_called_once_with(old_oid)

    def test_unmerged_harvest_compiler_revision_retains_original_frontier_identity(self):
        transition_id = 'generic-unmerged-harvest'
        original_frontier = {'fingerprint': 'original-frontier', 'cards': []}
        raw = gzip.compress(json.dumps(original_frontier).encode('utf-8'), mtime=0)
        outcome = {
            'transition_id': transition_id,
            'measurement_frontier_fingerprint': 'original-frontier',
            'base_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'a' * 40}}},
        }
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.json'
            history.write_text(json.dumps({'entries': [outcome]}), encoding='utf-8')
            with mock.patch('scripts.update_work_selection_cohort_measurements.HARVEST_HISTORY', history), mock.patch(
                'scripts.tooling_io.subprocess.run',
                return_value=SimpleNamespace(returncode=0, stdout=raw),
            ) as git:
                revised = {'transition_id': transition_id, 'compiler_version': 'oracle-ir-v999'}
                self.assertEqual('original-frontier', _source_checkpoint_frontier(revised['transition_id'])['fingerprint'])
            self.assertEqual(['git', 'cat-file', 'blob', 'a' * 40], git.call_args.args[0])

    def test_unpublished_legacy_prediction_upgrade_keeps_authenticated_base_frontier(self):
        import scripts.update_work_selection_cohort_measurements as owner
        base = {'fingerprint': 'original-base', 'cards': []}
        raw = gzip.compress(json.dumps(base).encode('utf-8'), mtime=0)
        entry = {'transition_id': 'same-batch', 'bundle_id': 'bundle:batch',
            'candidate_ids': ['bundle:batch'], 'receipt_identity_kind': 'semantic_content',
            'base_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'a' * 40}}},
            'head_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'b' * 40}}}}
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.json'
            policy = Path(directory) / 'policy.json'
            history.write_text(json.dumps({'entries': [entry]}), encoding='utf-8')
            policy.write_text(json.dumps({'work_selection': {'semantic_transition_declaration': {
                'transition_id': 'same-batch', 'bundle_id': 'bundle:batch', 'candidate_ids': ['bundle:batch'],
                'measurement_id': 'measurement:batch'}}}), encoding='utf-8')
            with mock.patch.object(owner, 'HARVEST_HISTORY', history), mock.patch.object(owner, 'POLICY', policy), mock.patch.object(
                owner, '_legacy_upgrade_is_checkpoint_bound', return_value=True):
                with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=False), mock.patch(
                    'scripts.tooling_io.subprocess.run', side_effect=[SimpleNamespace(returncode=0, stdout=('b' * 40 + '\n').encode()),
                        SimpleNamespace(returncode=0, stdout=raw), SimpleNamespace(returncode=0, stdout=raw)]):
                    self.assertEqual('original-base', owner._source_checkpoint_frontier('same-batch')['fingerprint'])
                with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=False), mock.patch(
                    'scripts.tooling_io.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=('c' * 40 + '\n').encode())):
                    with self.assertRaisesRegex(ValueError, 'immutable base-frontier'):
                        owner._source_checkpoint_frontier('same-batch')
                with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=True):
                    with self.assertRaisesRegex(ValueError, 'immutable base-frontier'):
                        owner._source_checkpoint_frontier('same-batch')
                with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=False), mock.patch.object(
                    owner, '_legacy_upgrade_is_checkpoint_bound', return_value=False):
                    with self.assertRaisesRegex(ValueError, 'immutable base-frontier'):
                        owner._source_checkpoint_frontier('same-batch')

    def test_compiler_revision_matches_only_the_same_unmerged_harvest_bundle(self):
        from scripts.harvest_outcome_history import _declaration_revises_unlanded_content_entry
        entry = {'transition_id': 'compiler-before', 'bundle_id': 'bundle:combined', 'candidate_ids': ['component:a', 'component:b']}
        revised = {**entry, 'transition_id': 'compiler-after', 'outcome_kind': 'harvest'}
        self.assertTrue(_declaration_revises_unlanded_content_entry(revised, entry))
        self.assertFalse(_declaration_revises_unlanded_content_entry({**revised, 'bundle_id': 'bundle:other'}, entry))
        self.assertFalse(_declaration_revises_unlanded_content_entry({**revised, 'candidate_ids': ['component:a']}, entry))
        self.assertFalse(_declaration_revises_unlanded_content_entry({**revised, 'outcome_kind': 'non_harvest'}, entry))

    def test_revised_unmerged_batch_inherits_only_its_verified_receipt_base(self):
        import scripts.update_work_selection_cohort_measurements as owner
        original = {'fingerprint': 'pre-batch-frontier', 'cards': []}
        encoded = gzip.compress(json.dumps(original).encode('utf-8'), mtime=0)
        prior = {'transition_id': 'batch-before-revision', 'bundle_id': 'bundle:batch',
            'receipt_identity_kind': 'semantic_content',
            'base_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'a' * 40}}},
            'head_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'b' * 40}}}}
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.json'; policy = Path(directory) / 'policy.json'
            history.write_text(json.dumps({'entries': [prior]}), encoding='utf-8')
            policy.write_text(json.dumps({'work_selection': {'semantic_transition_declaration': {
                'transition_id': 'batch-after-revision', 'bundle_id': 'bundle:batch'}}}), encoding='utf-8')
            with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=False), mock.patch.object(owner, 'HARVEST_HISTORY', history), mock.patch.object(owner, 'POLICY', policy), mock.patch(
                'scripts.tooling_io.subprocess.run', side_effect=[SimpleNamespace(returncode=0, stdout=('b' * 40 + '\n').encode()),
                    SimpleNamespace(returncode=0, stdout=encoded), SimpleNamespace(returncode=0, stdout=encoded)]):
                self.assertEqual('pre-batch-frontier', owner._source_checkpoint_frontier('batch-after-revision')['fingerprint'])
            unrelated = gzip.compress(json.dumps({'fingerprint': 'unrelated-checkpoint', 'cards': []}).encode('utf-8'), mtime=0)
            with mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=False), mock.patch.object(owner, 'HARVEST_HISTORY', history), mock.patch.object(owner, 'POLICY', policy), mock.patch(
                'scripts.tooling_io.subprocess.run', side_effect=[SimpleNamespace(returncode=0, stdout=('c' * 40 + '\n').encode()),
                    SimpleNamespace(returncode=0, stdout=unrelated)]):
                self.assertEqual('unrelated-checkpoint', owner._source_checkpoint_frontier('batch-after-revision')['fingerprint'])

    def test_new_batch_does_not_inherit_the_completed_previous_batch_base(self):
        import scripts.update_work_selection_cohort_measurements as owner
        prior = {'transition_id': 'landed-before', 'bundle_id': 'bundle:batch', 'receipt_identity_kind': 'semantic_content',
                 'head_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'b' * 40}}}}
        current = gzip.compress(json.dumps({'fingerprint': 'current-main', 'cards': []}).encode(), mtime=0)
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.json'; policy = Path(directory) / 'policy.json'
            history.write_text(json.dumps({'entries': [prior]}), encoding='utf-8')
            policy.write_text(json.dumps({'work_selection': {'semantic_transition_declaration': {'transition_id': 'new-batch', 'bundle_id': 'bundle:batch'}}}), encoding='utf-8')
            with mock.patch.object(owner, 'HARVEST_HISTORY', history), mock.patch.object(owner, 'POLICY', policy), mock.patch.object(owner, '_prior_frontier_is_current_main', return_value=True), mock.patch('scripts.tooling_io.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=current)) as git:
                self.assertEqual('current-main', owner._source_checkpoint_frontier('new-batch')['fingerprint'])
            self.assertEqual(['git', 'show', 'HEAD:coverage/card-unlock-frontier.json.gz'], git.call_args.args[0])

    def test_prior_frontier_main_comparison_uses_exact_blob_identity(self):
        import scripts.update_work_selection_cohort_measurements as owner
        prior = {'head_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'b' * 40}}}}
        with _cohort_environment(GITHUB_EVENT_PATH=''), mock.patch('scripts.tooling_io.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=('b' * 40 + '\n').encode())):
            self.assertTrue(owner._prior_frontier_is_current_main(prior))
        with _cohort_environment(GITHUB_EVENT_PATH=''), mock.patch('scripts.tooling_io.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=('c' * 40 + '\n').encode())):
            self.assertFalse(owner._prior_frontier_is_current_main(prior))

    def test_completed_batch_main_identity_is_recovered_in_shallow_pr_checkout(self):
        import scripts.update_work_selection_cohort_measurements as owner
        prior = {'head_receipt': {'blobs': {'coverage/card-unlock-frontier.json.gz': {'git_blob_oid': 'b' * 40}}}}
        with tempfile.TemporaryDirectory() as directory:
            event = Path(directory) / 'event.json'
            event.write_text(json.dumps({'pull_request': {'base': {'sha': 'a' * 40}}}), encoding='utf-8')
            results = [SimpleNamespace(returncode=1, stdout=b''), SimpleNamespace(returncode=0, stdout=b''),
                       SimpleNamespace(returncode=0, stdout=('b' * 40 + '\n').encode())]
            with _cohort_environment(GITHUB_EVENT_PATH=str(event)), mock.patch('scripts.tooling_io.subprocess.run', side_effect=results) as git:
                self.assertTrue(owner._prior_frontier_is_current_main(prior))
            self.assertEqual(['git', 'fetch', '--no-tags', '--depth=1', 'origin', 'a' * 40], git.call_args_list[1].args[0])

    def test_transition_probe_recovers_receipt_blob_in_shallow_checkout(self):
        import scripts.update_work_selection_cohort_measurements as owner
        entry,original,raw=self._conservative_frontier_advance()
        outcome = {
            'transition_id': 'fixture-unaltered-measurement-base',
            'measurement_frontier_fingerprint': original['fingerprint'],
            'base_receipt': entry['base_receipt'],
        }
        transition_id = outcome["transition_id"]
        blob_id = outcome["base_receipt"]["blobs"][
            "coverage/card-unlock-frontier.json.gz"
        ]["git_blob_oid"]
        missing = subprocess.CompletedProcess(
            args=["git", "cat-file", "blob", blob_id],
            returncode=1,
            stdout=b"",
            stderr=b"missing in shallow checkout",
        )
        with tempfile.TemporaryDirectory() as directory:
            history=Path(directory)/'history.json'
            history.write_text(json.dumps({'entries':[outcome]}),encoding='utf-8',newline='\n')
            with (
            mock.patch.object(owner,'HARVEST_HISTORY',history),
            mock.patch(
                "scripts.tooling_io.subprocess.run",
                return_value=missing,
            ),
            mock.patch(
                "scripts.update_work_selection_cohort_measurements."
                "_remote_git_blob",
                return_value=raw,
            ) as remote,
            ):
                recovered = _source_checkpoint_frontier(transition_id)
        remote.assert_called_once_with(blob_id)
        self.assertEqual(
            outcome["measurement_frontier_fingerprint"],
            recovered["fingerprint"],
        )

    def test_cohort_environment_is_local_to_the_measurement_owner(self):
        import scripts.update_work_selection_cohort_measurements as owner

        with _cohort_environment(GITHUB_EVENT_PATH="isolated-event"):
            self.assertIsNot(owner.os, os)
            self.assertEqual({"GITHUB_EVENT_PATH": "isolated-event"}, owner.os.environ)
        self.assertIs(owner.os, os)

    def test_remote_receipt_blob_rejects_untrusted_context(self):
        with _cohort_environment():
            self.assertIsNone(_remote_git_blob("a" * 40))

    def test_transition_probe_recovers_exact_durable_main_frontier(self):
        from quorune.frontier_storage import pack_frontier_document

        frontier_path = "coverage/card-unlock-frontier.json.gz"
        base_sha = "b" * 40
        frontier = {"fingerprint": "a" * 64, "runtime_component_ids": ["fixture"]}
        expected = frontier["fingerprint"]
        raw = gzip.compress(
            json.dumps(pack_frontier_document(frontier)).encode("utf-8"), mtime=0,
        )
        found = SimpleNamespace(returncode=0, stdout=raw, stderr=b"")
        missing = SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
        remote_main = ["git", "show", f"origin/main:{frontier_path}"]
        local_main = ["git", "show", f"main:{frontier_path}"]
        fetch_base = ["git", "fetch", "--no-tags", "--depth=1", "origin", base_sha]
        show_base = ["git", "show", f"{base_sha}:{frontier_path}"]
        git_run = "scripts.tooling_io.subprocess.run"

        with _cohort_environment(), mock.patch(git_run, return_value=found) as git:
            self.assertEqual(frontier, _durable_main_frontier(expected_fingerprint=expected))
            self.assertEqual([remote_main], [call.args[0] for call in git.call_args_list])
            git.reset_mock()
            with self.assertRaisesRegex(ValueError, "immutable durable-main frontier"):
                _durable_main_frontier(expected_fingerprint="f" * 64)
            self.assertEqual([remote_main, local_main], [call.args[0] for call in git.call_args_list])

        with tempfile.TemporaryDirectory() as temporary:
            event_path = Path(temporary) / "event.json"
            event_path.write_text(
                json.dumps({"pull_request": {"base": {"sha": base_sha}}}),
                encoding="utf-8",
            )
            fetched = SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
            with (
                _cohort_environment(GITHUB_EVENT_PATH=str(event_path)),
                mock.patch(git_run, side_effect=[missing, missing, fetched, found]) as git,
            ):
                self.assertEqual(frontier, _durable_main_frontier(expected_fingerprint=expected))
                self.assertEqual(
                    [remote_main, local_main, fetch_base, show_base],
                    [call.args[0] for call in git.call_args_list],
                )

    def test_materialized_forecast_correction_is_idempotent(self):
        correction = {
            "transition_id": "oracle-ir-v999-fixture",
            "original_expected_complete_card_gain": 10,
            "certified_complete_card_lower_bound": 10,
            "certified_exact_ability_lower_bound": 12,
            "certified_material_residual_reduction_lower_bound": 12,
            "measurement_probe_id": "fixture-probe-v2",
            "reason": "The corrected fixture probe nets one replaced structural carrier.",
        }
        outcome = {
            "transition_id": correction["transition_id"],
            "expected_complete_card_gain": 10,
            "actual_complete_card_gain": 10,
            "actual_exact_ability_gain": 12,
            "actual_material_residual_reduction": 13,
            "measurement_probe_id": "fixture-probe-v2",
        }
        with self.assertRaises(WorkSelectionError):
            validate_harvest_forecast_correction(
                correction,
                outcome=outcome,
            )
        outcome["forecast_correction"] = correction
        self.assertEqual(
            correction,
            validate_harvest_forecast_correction(
                correction,
                outcome=outcome,
            ),
        )

    def test_attached_quoted_grant_probe_is_integrated_and_accounted(self):
        outcome = next(
            row
            for row in self.work_inputs["harvest_outcome_history"]["entries"]
            if row.get("transition_id")
            == "oracle-ir-v156-attached-quoted-ability-grants"
        )
        coverage = self.catalog["work_selection"]["coverage_family"]
        self.assertEqual(
            "measurement:attached-quoted-ability-grants",
            outcome["measurement_id"],
        )
        self.assertEqual(
            "attached-quoted-ability-grant-existing-owner-v1",
            outcome["measurement_probe_id"],
        )
        self.assertGreaterEqual(
            outcome["actual_complete_card_gain"],
            coverage["minimum_complete_card_gain"],
        )
        self.assertEqual(
            outcome["actual_complete_card_gain"],
            outcome["actual_trusted_card_gain"],
        )
        self.assertEqual(
            outcome["actual_complete_card_gain"],
            outcome["actual_capability_closed_card_gain"],
        )
        self.assertEqual(
            outcome["oracle_exact_ability_node_delta"],
            2 * outcome["frontier_ability_carrier_delta"]["additions"],
        )
        self.assertEqual(
            outcome["actual_material_oracle_residual_reduction"],
            outcome["actual_material_card_program_residual_reduction"],
        )
        self.assertEqual(
            outcome["actual_material_residual_reduction"],
            outcome["actual_material_oracle_residual_reduction"],
        )
        assurance = outcome["interaction_assurance_delta"]
        self.assertGreater(assurance["applicable_high_risk_pairs"], 0)
        self.assertEqual(
            assurance["applicable_high_risk_pairs"],
            assurance["covered_high_risk_pairs"],
        )

    def test_attached_grant_probe_derives_high_risk_capability_pairs(self):
        source = 'Equipped creature has "{2}, {T}: Target player mills three cards."'
        record = SimpleNamespace(
            oracle_id="fixture:attached-grant-risk",
            name="Attached grant risk fixture",
            oracle_text=source,
            faces=(),
        )
        outer = SimpleNamespace(
            exact=True,
            kind="static_ability",
            template_id=(
                "continuous-attached-fixed-characteristics-"
                "granted-ability-v1"
            ),
            span=SimpleNamespace(line=1),
            capability_dependencies=("attachment.equip.fixed_mana",),
        )
        inner = SimpleNamespace(
            exact=True,
            kind="granted_activated_ability",
            template_id="mill-fixed-target-any-v1",
            span=SimpleNamespace(line=1),
            capability_dependencies=("zone.mill.fixed",),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(outer, inner)),),
            material_residuals=(),
            status="exact",
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "face_id": "front",
                            "source_line": 1,
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
            ]
        }
        coverage = {
            "minimum_complete_card_gain": 1,
            "minimum_exact_ability_gain": 1,
            "minimum_material_residual_reduction": 1,
        }
        with mock.patch(
            "scripts.work_selection_cohort_measurements.compile_oracle_card",
            return_value=compiled,
        ):
            measurement = _attached_quoted_ability_grant_measurement(
                frontier=frontier,
                bundle_id="bundle:attached-quoted-ability-grants",
                probe_id="attached-quoted-ability-grant-existing-owner-v1",
                cards_by_oracle_id={record.oracle_id: record},
                coverage=coverage,
                cohort_fingerprint="fixture-fingerprint",
            )
        self.assertEqual(
            1,
            measurement["candidate_accounting"][
                "newly_applicable_high_risk_pairs"
            ],
        )

    def test_attached_grant_probe_normalizes_reminders_and_requires_its_inner_kind(self):
        from scripts.work_selection_cohort_measurements import _measurement
        from test_qualified_zone_event_queries import query_record

        coverage = self.catalog["work_selection"]["coverage_family"]
        bundle = next(
            row for row in coverage["candidate_bundles"]
            if row["bundle_id"] == "bundle:attached-quoted-ability-grants"
        )
        current = "attached-quoted-ability-grant-existing-owner-v2"
        legacy = "attached-quoted-ability-grant-existing-owner-v1"
        self.assertEqual(current, bundle["measurement_probe_id"])
        triggered = (
            'Equipped creature gets +1/+1, has "Whenever this creature deals '
            'combat damage to a player, draw a card," and is a Rogue in addition '
            'to its other types.'
        )
        reminded = (
            triggered + " (The attached creature owns the ability (even after transfer).)"
        )
        static = 'Equipped creature has "Creatures you control get +1/+0."'
        cases = (
            (legacy, reminded, 0),
            (current, triggered, 1),
            (current, reminded, 1),
            (current, reminded + " Unrepresented material instruction.", 0),
            (legacy, static, 1),
            (current, static, 0),
        )
        thresholds = {
            "minimum_complete_card_gain": 1,
            "minimum_exact_ability_gain": 1,
            "minimum_material_residual_reduction": 1,
        }
        for probe, text, expected in cases:
            with self.subTest(probe=probe, text=text):
                record = replace(
                    query_record(text),
                    name="Generic Attached Quote Probe",
                    type_line="Artifact — Equipment",
                )
                frontier = {"cards": [{
                    "oracle_id": record.oracle_id,
                    "abilities": [{
                        "ability_id": "front:n1",
                        "source_line": 1,
                        "face_id": "front",
                        "status": "unresolved",
                        "residuals": [{"residual_id": "fixture:r1"}],
                    }],
                }]}
                measured = _measurement(
                    frontier=frontier,
                    bundle={**bundle, "measurement_probe_id": probe},
                    cards_by_oracle_id={record.oracle_id: record},
                    coverage=thresholds,
                    cohort_fingerprint="fixture-fingerprint",
                )
                self.assertEqual(expected, measured["complete_card_gain"])
                self.assertEqual(expected, measured["affected_commander_cards"])
                self.assertFalse(measured["grants_gameplay_trust"])

    def test_static_declaration_composition_probe_requires_integrated_exact_node(
        self,
    ):
        source = "This creature can't block and can't be blocked."
        record = SimpleNamespace(
            oracle_id="fixture:static-declaration-composition",
            name="Static declaration composition fixture",
            oracle_text=source,
            type_line="Creature — Test",
            faces=(),
        )
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "minimum_known_blocker_set": [
                        "continuous_layer:continuous-effect-layers-and-dependencies"
                    ],
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            template_id="intrinsic-compound-declaration-fragments-v1",
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        coverage = {
            "minimum_complete_card_gain": 1,
            "minimum_exact_ability_gain": 1,
            "minimum_material_residual_reduction": 1,
        }
        with mock.patch(
            "scripts.work_selection_cohort_measurements.compile_oracle_card",
            return_value=compiled,
        ):
            measurement = _fixed_static_declaration_composition_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-static-declaration-composition",
                probe_id=(
                    "fixed-static-declaration-composition-existing-owner-v1"
                ),
                member_ids={
                    "continuous_layer:continuous-effect-layers-and-dependencies"
                },
                cards_by_oracle_id={record.oracle_id: record},
                coverage=coverage,
                cohort_fingerprint="fixture-fingerprint",
            )
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual("bounded_executable", measurement["decision"])

    def test_targeted_return_probe_requires_integrated_exact_node(self):
        source = (
            "Return target tapped creature an opponent controls to its "
            "owner's hand."
        )
        record = SimpleNamespace(
            oracle_id="fixture:targeted-return-closure",
            name="Targeted return fixture",
            oracle_text=source,
            type_line="Instant",
            faces=(),
        )
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "minimum_known_blocker_set": ["effect_clause:return"],
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            capability_dependencies=("permanent.return.owner_hand",),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        coverage = {
            "minimum_complete_card_gain": 1,
            "minimum_exact_ability_gain": 1,
            "minimum_material_residual_reduction": 1,
        }
        with mock.patch(
            "scripts.work_selection_cohort_measurements.compile_oracle_card",
            return_value=compiled,
        ):
            measurement = _fixed_targeted_return_closure_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-targeted-return-to-hand-closure",
                probe_id="fixed-targeted-return-to-hand-existing-owner-v1",
                member_ids={"effect_clause:return"},
                cards_by_oracle_id={record.oracle_id: record},
                coverage=coverage,
                cohort_fingerprint="fixture-fingerprint",
            )
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual("bounded_executable", measurement["decision"])

    def test_owner_zone_move_probe_requires_integrated_exact_node(self):
        source = "Put target creature on top of its owner's library."
        record = SimpleNamespace(
            oracle_id="fixture:owner-zone-move",
            name="Owner zone move fixture",
            oracle_text=source,
            type_line="Instant",
            faces=(),
        )
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "minimum_known_blocker_set": [
                        "reference_binding:linked-result-reference"
                    ],
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            capability_dependencies=(
                "zone.single_owner_move.fixed_destination",
            ),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        coverage = {
            "minimum_complete_card_gain": 1,
            "minimum_exact_ability_gain": 1,
            "minimum_material_residual_reduction": 1,
        }
        self.assertTrue(_is_fixed_owner_zone_move_candidate(source))
        self.assertFalse(
            _is_fixed_owner_zone_move_candidate(
                "Put target creature on top of its controller's library."
            )
        )
        with mock.patch(
            "scripts.work_selection_cohort_measurements.compile_oracle_card",
            return_value=compiled,
        ):
            measurement = _fixed_owner_zone_move_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-owner-zone-moves",
                probe_id="fixed-owner-zone-moves-existing-owner-v1",
                member_ids={"reference_binding:linked-result-reference"},
                cards_by_oracle_id={record.oracle_id: record},
                coverage=coverage,
                cohort_fingerprint="fixture-fingerprint",
            )
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual("bounded_executable", measurement["decision"])

    def test_source_characteristic_probe_requires_integrated_exact_node(self):
        source = (
            "{2}: This artifact becomes a 2/2 blue Bird artifact creature "
            "with flying until end of turn."
        )
        record = SimpleNamespace(
            oracle_id="fixture:source-characteristics",
            name="Source characteristic fixture",
            oracle_text=source,
            type_line="Artifact",
            faces=(),
        )
        family_ids = {
            "activated_effect:unparsed-this-artifact-becomes",
            "duration:until-end-of-turn",
        }
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
            "blockers": {"canonical_family_ids": sorted(family_ids)},
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "minimum_known_blocker_set": sorted(family_ids),
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            template_id=(
                "fixed-source-characteristics-until-end-of-turn-v1"
            ),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _fixed_source_characteristic_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-source-characteristic-effects",
                probe_id="fixed-source-characteristics-existing-owner-v1",
                member_ids=family_ids,
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_qualified_target_characteristic_probe_is_schema_complete(self):
        source = "Target legendary creature gets +1/+1 until end of turn."
        record = SimpleNamespace(
            oracle_id="fixture:qualified-target-characteristics",
            name="Qualified target characteristic fixture",
            oracle_text=source,
            type_line="Instant",
            faces=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "face_id": "front",
                            "source_line": 1,
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            template_id="fixed-target-characteristics-until-end-of-turn-v1",
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
                "types_any": ["creature"],
                "supertypes_any": ["legendary"],
            },
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _characteristic_target_measurement(
                frontier=frontier,
                bundle_id="bundle:qualified-target-characteristics",
                probe_id=(
                    "qualified-target-characteristics-existing-owner-v1"
                ),
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertTrue(_validate_cohort_row_shape(measurement))
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_public_object_movement_probe_counts_shared_owner_transition(self):
        record = SimpleNamespace(
            oracle_id="fixture:public-object-movement",
            name="Public object movement fixture",
            oracle_text="Untap all creatures you control.",
            type_line="Sorcery",
            faces=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "exact_ability_count": 0,
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "face_id": "front",
                            "source_line": 1,
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            capability_dependencies=("permanent.tap_state.fixed_set",),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _public_object_movement_closure_measurement(
                frontier=frontier,
                bundle_id="bundle:public-object-movement-closure",
                probe_id="public-object-movement-closure-existing-owner-v1",
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertTrue(_validate_cohort_row_shape(measurement))
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_public_query_characteristic_probe_counts_existing_owner_transition(
        self,
    ):
        record = SimpleNamespace(
            oracle_id="fixture:public-query-characteristic",
            name="Public query characteristic fixture",
            oracle_text=(
                "Target creature gets +X/+X until end of turn, where X is "
                "the number of creatures you control."
            ),
            type_line="Instant",
            faces=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "oracle_ir_status": "unresolved",
                    "exact_ability_count": 0,
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "face_id": "front",
                            "source_line": 1,
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
            ]
        }
        node = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            capability_dependencies=(
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "quantity_expression.public_query_effect_amount",
            ),
            effects=(
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": {
                        "kind": "public_query_effect_amount",
                    },
                    "toughness": {
                        "kind": "public_query_effect_amount",
                    },
                },
            ),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _public_query_characteristic_modifier_measurement(
                frontier=frontier,
                bundle_id="bundle:public-query-characteristic-modifiers",
                probe_id=(
                    "public-query-characteristic-modifier-existing-owner-v1"
                ),
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertTrue(_validate_cohort_row_shape(measurement))
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_single_object_reanimation_probe_counts_target_and_source_forms(self):
        records = {
            "fixture:target": SimpleNamespace(
                oracle_id="fixture:target",
                oracle_text=(
                    "Return target creature card from your graveyard to the "
                    "battlefield."
                ),
            ),
            "fixture:source": SimpleNamespace(
                oracle_id="fixture:source",
                oracle_text=(
                    "{1}{B}: Return this card from your graveyard to the "
                    "battlefield."
                ),
            ),
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": oracle_id,
                    "oracle_ir_status": "partial",
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
                for oracle_id in records
            ]
        }
        compiled = {
            "fixture:target": SimpleNamespace(
                faces=(
                    SimpleNamespace(
                        nodes=(
                            SimpleNamespace(
                                node_id="front:n1",
                                exact=True,
                                template_id="reanimate-target-v1",
                                mechanics=("fixed-target-reanimation",),
                                effects=({"op": "reanimate"},),
                            ),
                        )
                    ),
                ),
                material_residuals=(),
                status="exact",
            ),
            "fixture:source": SimpleNamespace(
                faces=(
                    SimpleNamespace(
                        nodes=(
                            SimpleNamespace(
                                node_id="front:n1",
                                exact=True,
                                template_id="activated-self-zone-move-v1",
                                mechanics=("self-zone-move",),
                                effects=(
                                    {
                                        "op": "self_zone_move",
                                        "origin": "graveyard",
                                        "destination": "battlefield",
                                        "tapped": False,
                                        "source_form": "card",
                                    },
                                ),
                            ),
                        )
                    ),
                ),
                material_residuals=(),
                status="exact",
            ),
        }
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                side_effect=lambda record, **_kwargs: compiled[record.oracle_id],
            ),
        ):
            measurement = _fixed_single_object_reanimation_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-single-object-reanimation",
                probe_id="fixed-single-object-reanimation-existing-owner-v1",
                cards_by_oracle_id=records,
                coverage={
                    "minimum_complete_card_gain": 2,
                    "minimum_exact_ability_gain": 2,
                    "minimum_material_residual_reduction": 2,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(2, measurement["affected_commander_cards"])
        self.assertEqual(2, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(2, measurement["material_residual_reduction"])

    def test_creature_power_damage_probe_counts_only_new_exact_owner_nodes(self):
        records = {
            value: SimpleNamespace(oracle_id=value, oracle_text="Fight fixture")
            for value in ("fixture:exact", "fixture:partial")
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": oracle_id,
                    "oracle_ir_status": "partial",
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
                for oracle_id in records
            ]
        }
        fight = SimpleNamespace(
            node_id="front:n1",
            exact=True,
            mechanics=("fixed-creature-power-damage", "fight"),
        )
        unresolved = SimpleNamespace(
            node_id="front:n2",
            exact=False,
            mechanics=(),
        )
        compiled = {
            "fixture:exact": SimpleNamespace(
                faces=(SimpleNamespace(nodes=(fight,)),),
                material_residuals=(),
                status="exact",
            ),
            "fixture:partial": SimpleNamespace(
                faces=(SimpleNamespace(nodes=(fight, unresolved)),),
                material_residuals=(object(),),
                status="partial",
            ),
        }
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                side_effect=lambda record, **_kwargs: compiled[record.oracle_id],
            ),
        ):
            measurement = _fixed_creature_power_damage_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-creature-power-damage",
                probe_id="fixed-creature-power-damage-existing-owner-v1",
                cards_by_oracle_id=records,
                coverage={
                    "minimum_complete_card_gain": 2,
                    "minimum_exact_ability_gain": 2,
                    "minimum_material_residual_reduction": 2,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(2, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(2, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual(1, measurement["one_additional_blocker_cards"])

    def test_public_damage_predicate_probe_requires_closed_frontier_bundle(self):
        records = {
            value: SimpleNamespace(oracle_id=value, oracle_text="Damage fixture")
            for value in ("fixture:closed", "fixture:outside")
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": "fixture:closed",
                    "oracle_ir_status": "partial",
                    "minimum_known_blocker_set": [
                        "effect_clause:deal-damage",
                        "target_or_choice:target-predicate",
                    ],
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                },
                {
                    "oracle_id": "fixture:outside",
                    "oracle_ir_status": "partial",
                    "minimum_known_blocker_set": [
                        "effect_clause:deal-damage",
                        "effect_clause:unsupported-rider",
                    ],
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                },
            ]
        }
        exact = SimpleNamespace(node_id="front:n1", exact=True)
        compiled = {
            "fixture:closed": SimpleNamespace(
                faces=(SimpleNamespace(nodes=(exact,)),),
                material_residuals=(),
                status="exact",
            ),
            "fixture:outside": SimpleNamespace(
                faces=(SimpleNamespace(nodes=(exact,)),),
                material_residuals=(),
                status="exact",
            ),
        }
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                side_effect=lambda record, **_kwargs: compiled[record.oracle_id],
            ),
        ):
            measurement = _fixed_public_damage_predicate_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-public-damage-predicates",
                probe_id="fixed-public-damage-predicate-existing-owner-v1",
                member_ids={
                    "activated_effect:deal-damage",
                    "effect_clause:deal-damage",
                    "target_or_choice:target-predicate",
                },
                cards_by_oracle_id=records,
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual(
            0,
            measurement["candidate_accounting"][
                "cards_excluded_by_unsupported_grammar"
            ],
        )

    def test_source_combat_growth_probe_requires_integrated_exact_node(self):
        source = (
            "Whenever this creature attacks, it gets +2/+0 until end of turn."
        )
        record = SimpleNamespace(
            oracle_id="fixture:source-combat-growth",
            name="Source combat growth fixture",
            oracle_text=source,
            type_line="Creature — Test",
            faces=(),
        )
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            exact=True,
            span=SimpleNamespace(line=1),
            effects=(
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$source.zone_object",
                    "power": 2,
                    "toughness": 0,
                },
            ),
            runtime_coverage=("current_ability_fragment_required",),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _source_combat_growth_trigger_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-source-combat-growth-triggers",
                probe_id=(
                    "fixed-source-combat-growth-trigger-existing-owner-v1"
                ),
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])
        self.assertEqual(
            1,
            measurement["candidate_accounting"][
                "affected_oracle_carriers"
            ],
        )

    def test_entry_return_probe_requires_integrated_exact_node(self):
        source = (
            "When this land enters, return a land you control to its owner's hand."
        )
        record = SimpleNamespace(
            oracle_id="fixture:entry-return",
            name="Entry return fixture",
            oracle_text=source,
            type_line="Land",
            faces=(),
        )
        ability = {
            "ability_id": "front:n1",
            "face_id": "front",
            "source_line": 1,
            "status": "unresolved",
            "residuals": [{"residual_id": "r1"}],
        }
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "abilities": [ability],
                }
            ]
        }
        node = SimpleNamespace(
            exact=True,
            span=SimpleNamespace(line=1),
            template_id=(
                "fixed-typed-effect-entry-return-public-zone-trigger-v1"
            ),
            effects=(
                {
                    "op": "choose_cards_apnap",
                    "actor": "$controller",
                },
            ),
            runtime_coverage=("current_ability_fragment_required",),
            capability_dependencies=(
                "choice.controller.fixed_return_owner_hand",
            ),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _fixed_entry_return_requirement_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-entry-return-requirements",
                probe_id=(
                    "fixed-entry-return-requirement-existing-owner-v1"
                ),
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_fixed_activation_measurement_counts_only_exact_compiled_nodes(self):
        member_ids = {"activated_cost:fixed-zone-change"}
        frontier = {
            "cards": [
                {
                    "oracle_id": oracle_id,
                    "minimum_known_blocker_set": list(member_ids),
                    "abilities": [
                        {
                            "ability_id": "n1",
                            "source_line": 1,
                            "status": (
                                "exact"
                                if oracle_id == "already-exact"
                                else "residual"
                            ),
                            "blockers": {
                                "canonical_family_ids": list(member_ids)
                            },
                        },
                        *(
                            [
                                {
                                    "ability_id": "n1",
                                    "source_line": 1,
                                    "blockers": {
                                        "canonical_family_ids": list(member_ids)
                                    },
                                }
                            ]
                            if oracle_id == "exact"
                            else []
                        ),
                    ],
                }
                for oracle_id in ("exact", "residual", "already-exact")
            ]
        }
        records = {
            oracle_id: SimpleNamespace(
                name=oracle_id,
                oracle_text="Sacrifice another creature: Draw a card.",
                faces=(),
            )
            for oracle_id in ("exact", "residual", "already-exact")
        }

        def compiled(record, **_kwargs):
            exact = record.name != "residual"
            return SimpleNamespace(
                status="exact" if exact else "partial",
                faces=(
                    SimpleNamespace(
                        nodes=(
                            SimpleNamespace(
                                node_id="n1",
                                exact=exact,
                                kind="activated_ability",
                            ),
                        )
                    ),
                ),
            )

        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements._matches_probe",
                return_value=True,
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements.compile_oracle_card",
                side_effect=compiled,
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
        ):
            measured = _fixed_activation_zone_change_predicate_measurement(
                frontier=frontier,
                bundle_id="bundle:fixed-activation-zone-change-predicates",
                probe_id=(
                    "fixed-activation-zone-change-predicates-existing-owner-v2"
                ),
                member_ids=member_ids,
                cards_by_oracle_id=records,
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )

        self.assertEqual(1, measured["affected_commander_cards"])
        self.assertEqual(1, measured["complete_card_gain"])
        self.assertEqual(1, measured["exact_ability_gain"])
        self.assertEqual(1, measured["material_residual_reduction"])

    def test_trigger_ability_word_carrier_probe_is_closed(self):
        probe_id = "trigger-ability-word-carrier-existing-owner-v1"
        for source in (
            "Keen Senses — When this creature enters, draw a card.",
            "Alliance — Whenever another creature you control enters, scry 1.",
            "Combat Inspiration — At the beginning of combat on your turn, "
            "target creature gets +1/+0 until end of turn.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "Threshold — As long as seven cards are in your graveyard, this "
            "creature gets +1/+1.",
            "I — Draw a card.",
            'This creature has "Heroic — Whenever you cast a spell, draw a '
            'card."',
            "Whenever another creature you control enters, scry 1.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

    def test_standalone_reminder_line_probe_is_closed(self):
        probe_id = "standalone-reminder-line-existing-owner-v1"
        for source in (
            "({U/P} can be paid with either {U} or 2 life.)",
            "({C} represents colorless mana.)",
            "({2/U} can be paid with any two mana or with {U}. This card's "
            "mana value is 6.)",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        transform = SimpleNamespace(
            name="Fixture Front // Fixture Back",
            type_line="Artifact // Land",
            layout="transform",
            faces=(),
        )
        self.assertTrue(
            _matches_probe(
                probe_id,
                "(Transforms from Fixture Front.)",
                card_record=transform,
                ability={"face_id": "front", "source_line": 1},
            )
        )
        dryad = SimpleNamespace(
            name="Dryad Fixture",
            type_line="Land Creature — Forest Dryad",
            layout="normal",
            faces=(),
        )
        self.assertTrue(
            _matches_probe(
                probe_id,
                "(This land isn't a spell, it's affected by summoning "
                'sickness, and it has "{T}: Add {G}.")',
                card_record=dryad,
                ability={"face_id": "front", "source_line": 1},
            )
        )
        for source in (
            "(Reminder text.) Destroy target creature.",
            "(Unbalanced reminder text.",
            "Reminder text.)",
            "({W/U} can be paid with either {W} or {B}.)",
            "(Transforms from Fixture Front.)",
            "(Melds with Fixture Half.)",
            "(You may cast either half. That door unlocks on the battlefield. "
            "As a sorcery, you may pay the mana cost of a locked door to "
            "unlock it.)",
            "",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

        family = "effect_clause:unparsed-spell-effect-has-no-exact-generic-template"
        record = SimpleNamespace(
            oracle_id="reminder-fixture",
            name="Reminder Fixture",
            oracle_text="({C} represents colorless mana.)",
            type_line="Instant",
            faces=(),
        )
        measured = build_work_selection_cohort_measurements(
            frontier={
                "cards": [
                    {
                        "oracle_id": record.oracle_id,
                        "minimum_known_blocker_set": [family],
                        "abilities": [
                            {
                                "ability_id": "front:n1",
                                "face_id": "front",
                                "source_line": 1,
                                "status": "unresolved",
                                "blockers": {
                                    "canonical_family_ids": [family]
                                },
                            }
                        ],
                    }
                ]
            },
            bundle_policies=[
                {
                    "bundle_id": "bundle:standalone-reminder-line-closure",
                    "member_family_ids": [family],
                    "measurement_probe_id": probe_id,
                }
            ],
            cards_by_oracle_id={record.oracle_id: record},
            coverage={
                "minimum_complete_card_gain": 1,
                "minimum_exact_ability_gain": 1,
                "minimum_material_residual_reduction": 1,
            },
            cohort_fingerprints={
                "bundle:standalone-reminder-line-closure": "0" * 64
            },
        )["measurements"][0]
        self.assertEqual(0, measured["exact_ability_gain"])
        self.assertEqual(1, measured["material_residual_reduction"])

    def test_standalone_probe_preserves_existing_measurement_builders(self):
        common = {
            "frontier": {"cards": []},
            "cards_by_oracle_id": {},
            "coverage": {
                "minimum_complete_card_gain": 1,
                "minimum_exact_ability_gain": 1,
                "minimum_material_residual_reduction": 1,
            },
            "cohort_fingerprint": "0" * 64,
        }
        cast_cost = _public_cast_cost_modifier_closure_measurement(
            bundle_id="bundle:public-cast-cost-modifier-closure",
            probe_id="public-cast-cost-modifier-closure-existing-owner-v1",
            **common,
        )
        trigger_carrier = _trigger_ability_word_carrier_measurement(
            bundle_id="bundle:trigger-ability-word-carriers",
            probe_id="trigger-ability-word-carrier-existing-owner-v1",
            member_ids={"event_binding:normalized-event-binding"},
            **common,
        )
        self.assertEqual(0, cast_cost["exact_ability_gain"])
        self.assertEqual(0, trigger_carrier["exact_ability_gain"])

    def test_public_library_action_permission_probe_is_closed(self):
        probe_id = "public-library-action-permissions-existing-owner-v1"
        for source in (
            "You may look at the top card of your library any time.",
            "Players play with the top card of their libraries revealed.",
            "You may play lands and cast creature spells from the top of "
            "your library.",
            "You may play two additional lands on each of your turns.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "Once each turn, you may cast a creature spell from the top "
            "of your library.",
            "You may cast spells from the top of your library without "
            "paying their mana costs.",
            "You may play X additional lands on each of your turns.",
            "You may cast the chosen type from the top of your library.",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

        family = "continuous_layer:continuous-effect-layers-and-dependencies"
        record = SimpleNamespace(
            oracle_id="library-permission-fixture",
            name="Library permission fixture",
            oracle_text=(
                "You may play lands and cast creature spells from the top "
                "of your library."
            ),
            type_line="Enchantment",
            faces=(),
        )
        measured = build_work_selection_cohort_measurements(
            frontier={
                "cards": [
                    {
                        "oracle_id": record.oracle_id,
                        "minimum_known_blocker_set": [family],
                        "abilities": [
                            {
                                "ability_id": "front:n1",
                                "face_id": "front",
                                "source_line": 1,
                                "status": "unresolved",
                                "blockers": {
                                    "canonical_family_ids": [family]
                                },
                            }
                        ],
                    }
                ]
            },
            bundle_policies=[
                {
                    "bundle_id": "bundle:public-library-action-permissions",
                    "member_family_ids": [family],
                    "measurement_probe_id": probe_id,
                }
            ],
            cards_by_oracle_id={record.oracle_id: record},
            coverage={
                "minimum_complete_card_gain": 1,
                "minimum_exact_ability_gain": 1,
                "minimum_material_residual_reduction": 1,
            },
            cohort_fingerprints={
                "bundle:public-library-action-permissions": "0" * 64
            },
        )["measurements"][0]
        self.assertEqual("bounded_executable", measured["decision"])
        self.assertEqual(1, measured["affected_commander_cards"])
        self.assertEqual(1, measured["complete_card_gain"])
        self.assertEqual(1, measured["exact_ability_gain"])
        self.assertEqual(1, measured["material_residual_reduction"])

    def test_stack_controller_payment_measurement_requires_original_program_closure(self):
        from dataclasses import replace
        record = CardRecord(
            oracle_id="stack-payment-measurement-fixture", name="Generic Stack Payment Measurement",
            mana_cost="{U}", mana_value=1, type_line="Instant",
            oracle_text="Counter target spell unless its controller pays {3}.",
            power=None, toughness=None, loyalty=None, defense=None, colors=("U",),
            color_identity=("U",), keywords=(), produced_mana=(), layout="normal",
            released_at="2026-01-01", legalities={"commander":"legal"}, faces=(), raw={},
        )
        class Database:
            def rulings(self, _oracle_id):
                return ()
        family = "effect_clause:counter"
        def measured(current):
            return build_work_selection_cohort_measurements(
                frontier={"cards":[{"oracle_id":record.oracle_id,"oracle_ir_status":"unresolved",
                    "minimum_known_blocker_set":[family],"abilities":[{"face_id":"front",
                        "ability_id":"front:n1","source_line":1,"status":"unresolved",
                        "residuals":[{"family_ids":[family]}]}]}]},
                bundle_policies=[{"bundle_id":"bundle:stack-controller-payment",
                    "member_family_ids":[family],"measurement_probe_id":"stack-controller-payment-existing-owner-v1"}],
                cards_by_oracle_id={record.oracle_id:current},
                coverage={"minimum_complete_card_gain":1,"minimum_exact_ability_gain":1,"minimum_material_residual_reduction":1},
                cohort_fingerprints={"bundle:stack-controller-payment":"0"*64},database=Database(),
            )["measurements"][0]
        positive = measured(record)
        self.assertEqual(1, positive["complete_card_gain"])
        self.assertEqual(1, positive["exact_ability_gain"])
        self.assertEqual("bounded_executable", positive["decision"])
        self.assertFalse(positive["grants_gameplay_trust"])
        residual = measured(replace(record, oracle_text=record.oracle_text+"\nThe moon remembers the next spell."))
        self.assertEqual(0, residual["complete_card_gain"])
        self.assertEqual("retired_below_harvest_floor", residual["decision"])
        unsupported = measured(replace(record, oracle_text="Counter target spell unless its controller discards a card."))
        self.assertEqual(0, unsupported["complete_card_gain"])

    def test_public_static_action_legality_probe_is_closed(self):
        probe_id = "public-static-action-legality-existing-owner-v1"
        for source in (
            "You may cast creature spells as though they had flash.",
            "Your opponents can't cast spells during your turn.",
            "Each player can't cast more than one spell each turn.",
            "Creature spells you control can't be countered.",
            "Activated abilities of artifacts can't be activated.",
            "Enchanted player can't cast more than one spell each turn.",
        ):
            with self.subTest(source=source):
                self.assertTrue(_matches_probe(probe_id, source))
        for source in (
            "You may cast the first creature spell you cast each turn as "
            "though it had flash.",
            "Each player can't cast more than one non-Phyrexian spell each "
            "turn.",
            "Spells you cast with mana value 5 or greater cost {1} less to "
            "cast and can't be countered.",
            "Split second",
        ):
            with self.subTest(source=source):
                self.assertFalse(_matches_probe(probe_id, source))

        family = "continuous_layer:continuous-effect-layers-and-dependencies"
        record = minimal_card_record(
            oracle_id="static-action-legality-fixture",
            name="Static Action Legality Fixture",
            mana_cost="{3}",
            mana_value=3.0,
            type_line="Enchantment",
            oracle_text="Each player can't cast more than one spell each turn.",
        )
        measured = build_work_selection_cohort_measurements(
            frontier={
                "cards": [
                    {
                        "oracle_id": record.oracle_id,
                        "minimum_known_blocker_set": [family],
                        "abilities": [
                            {
                                "ability_id": "front:n1",
                                "face_id": "front",
                                "source_line": 1,
                                "status": "unresolved",
                                "residuals": [{"family_ids": [family]}],
                                "blockers": {
                                    "canonical_family_ids": [family]
                                },
                            }
                        ],
                    }
                ]
            },
            bundle_policies=[
                {
                    "bundle_id": "bundle:public-static-action-legality",
                    "member_family_ids": [family],
                    "measurement_probe_id": probe_id,
                }
            ],
            cards_by_oracle_id={record.oracle_id: record},
            coverage={
                "minimum_complete_card_gain": 1,
                "minimum_exact_ability_gain": 1,
                "minimum_material_residual_reduction": 1,
            },
            cohort_fingerprints={
                "bundle:public-static-action-legality": "0" * 64
            },
        )["measurements"][0]
        self.assertEqual("bounded_executable", measured["decision"])
        self.assertEqual(1, measured["affected_commander_cards"])
        self.assertEqual(1, measured["complete_card_gain"])
        self.assertEqual(1, measured["exact_ability_gain"])
        self.assertEqual(1, measured["material_residual_reduction"])

    def test_public_intervening_if_trigger_probe_requires_closed_composition(self):
        families = [
            "event_binding:intervening-if-and-reflexive-trigger-grammar",
            "event_binding:normalized-event-binding",
        ]
        record = minimal_card_record(
            oracle_id="public-intervening-if-trigger-fixture",
            name="Public Intervening If Trigger Fixture",
            mana_cost="{2}{U}",
            mana_value=3.0,
            type_line="Creature — Advisor",
            oracle_text=(
                "At the beginning of your upkeep, if you control an artifact, "
                "draw a card."
            ),
            power="2",
            toughness="2",
            colors=("U",),
            color_identity=("U",),
            released_at="2026-09-28",
        )
        measured = build_work_selection_cohort_measurements(
            frontier={
                "cards": [
                    {
                        "oracle_id": record.oracle_id,
                        "oracle_ir_status": "unresolved",
                        "exact_ability_count": 0,
                        "minimum_known_blocker_set": families,
                        "abilities": [
                            {
                                "ability_id": "front:n1",
                                "face_id": "front",
                                "source_line": 1,
                                "status": "unresolved",
                                "residuals": [{"family_ids": families}],
                            }
                        ],
                    }
                ]
            },
            bundle_policies=[
                {
                    "bundle_id": "bundle:public-intervening-if-trigger-closure",
                    "member_family_ids": families,
                    "measurement_probe_id": (
                        "public-intervening-if-trigger-closure-existing-owner-v1"
                    ),
                }
            ],
            cards_by_oracle_id={record.oracle_id: record},
            coverage={
                "minimum_complete_card_gain": 1,
                "minimum_exact_ability_gain": 1,
                "minimum_material_residual_reduction": 1,
            },
            cohort_fingerprints={
                "bundle:public-intervening-if-trigger-closure": "0" * 64
            },
        )["measurements"][0]
        self.assertEqual("bounded_executable", measured["decision"])
        self.assertEqual(1, measured["affected_commander_cards"])
        self.assertEqual(1, measured["complete_card_gain"])
        self.assertEqual(1, measured["exact_ability_gain"])
        self.assertEqual(1, measured["material_residual_reduction"])

    def test_public_event_binding_closure_probe_and_measurement_are_closed(self):
        probe_id = "public-event-binding-closure-existing-owner-v1"
        equipment = SimpleNamespace(
            name="Equipment Fixture",
            type_line="Artifact — Equipment",
            faces=(),
        )
        ability = {"face_id": "front", "source_line": 1}
        self.assertTrue(
            _matches_probe(
                probe_id,
                "Whenever equipped creature attacks, draw a card.",
                card_record=equipment,
                ability=ability,
            )
        )
        creature = SimpleNamespace(
            name="Creature Fixture",
            type_line="Creature — Dragon",
            faces=(),
        )
        self.assertTrue(
            _matches_probe(
                probe_id,
                "At the beginning of the end step, return this creature "
                "to its owner's hand.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertTrue(
            _matches_probe(
                probe_id,
                "Whenever equipped creature attacks alone, draw a card.",
                card_record=equipment,
                ability=ability,
            )
        )
        self.assertTrue(
            _matches_probe(
                probe_id,
                "Whenever equipped creature attacks, put a +1/+1 counter "
                "on it.",
                card_record=equipment,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                probe_id,
                "Whenever equipped creature attacks alone or blocks, draw a card.",
                card_record=equipment,
                ability=ability,
            )
        )
        self.assertTrue(
            _matches_probe(
                "fixed-spell-cast-characteristic-trigger-existing-owner-v2",
                "Whenever you cast a white spell, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        action_probe = "public-action-event-binding-closure-existing-owner-v1"
        self.assertFalse(
            _matches_probe(
                probe_id,
                "Whenever you attack with two or more creatures, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertTrue(
            _matches_probe(
                action_probe,
                "Whenever you attack with two or more creatures, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                action_probe,
                "Whenever equipped creature attacks, draw a card.",
                card_record=equipment,
                ability=ability,
            )
        )
        multi_probe = "fixed-multi-event-trigger-existing-owner-v1"
        self.assertTrue(
            _matches_probe(
                multi_probe,
                "Whenever this creature enters or attacks, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                probe_id,
                "Whenever this creature enters or attacks, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                action_probe,
                "Whenever this creature enters or attacks, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                multi_probe,
                "When you cycle this card and when this creature dies, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertTrue(
            _matches_probe(
                action_probe,
                "Whenever this creature becomes tapped, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )
        self.assertFalse(
            _matches_probe(
                action_probe,
                "Whenever this creature becomes tapped for the first time each turn, draw a card.",
                card_record=creature,
                ability=ability,
            )
        )

        record = SimpleNamespace(
            oracle_id="public-event-closure",
            name="Public event closure",
            oracle_text="Whenever equipped creature attacks, draw a card.",
            type_line="Artifact — Equipment",
            faces=(),
        )
        frontier = {
            "cards": [
                {
                    "oracle_id": record.oracle_id,
                    "abilities": [
                        {
                            "ability_id": "front:n1",
                            "face_id": "front",
                            "source_line": 1,
                            "status": "unresolved",
                            "residuals": [{"residual_id": "r1"}],
                        }
                    ],
                }
            ]
        }
        node = SimpleNamespace(
            exact=True,
            span=SimpleNamespace(line=1),
            template_id="fixed-typed-effect-public-attack-trigger-v1",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            capability_dependencies=(
                "attachment.reference.current_or_lki",
                "trigger.effect.fixed_event",
            ),
        )
        compiled = SimpleNamespace(
            faces=(SimpleNamespace(face_id="front", nodes=(node,)),),
            material_residuals=(),
            status="exact",
        )
        with (
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "_matches_public_event_binding_closure_probe",
                return_value=True,
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "load_default_capability_registry",
                return_value=object(),
            ),
            mock.patch(
                "scripts.work_selection_cohort_measurements."
                "compile_oracle_card",
                return_value=compiled,
            ),
        ):
            measurement = _public_event_binding_closure_measurement(
                frontier=frontier,
                bundle_id="bundle:public-normalized-event-binding-closure",
                probe_id=probe_id,
                cards_by_oracle_id={record.oracle_id: record},
                coverage={
                    "minimum_complete_card_gain": 1,
                    "minimum_exact_ability_gain": 1,
                    "minimum_material_residual_reduction": 1,
                },
                cohort_fingerprint="0" * 64,
            )
        self.assertEqual("bounded_executable", measurement["decision"])
        self.assertEqual(1, measurement["affected_commander_cards"])
        self.assertEqual(1, measurement["complete_card_gain"])
        self.assertEqual(1, measurement["exact_ability_gain"])
        self.assertEqual(1, measurement["material_residual_reduction"])

    def test_current_transition_measurement_is_generated_not_policy_counted(self):
        work_selection = self.catalog["work_selection"]
        declaration = work_selection["semantic_transition_declaration"]
        if declaration["bundle_id"] is None:
            self.assertIsNone(declaration["expected_complete_card_gain"])
            self.assertTrue(declaration["non_harvest_reason"])
            self.assertEqual(
                [],
                self.work_inputs["cohort_measurements"][
                    "transition_measurements"
                ],
            )
            pending = self.work_inputs["harvest_outcome_history"][
                "pending_transition"
            ]
            if pending is None:
                self.assertEqual(
                    "current",
                    self.work_inputs["harvest_outcome_history"][
                        "semantic_outcome_status"
                    ],
                )
                current = next(
                    row
                    for row in self.work_inputs["harvest_outcome_history"][
                        "non_harvest_transitions"
                    ]
                    if row["transition_id"] == declaration["transition_id"]
                )
            else:
                self.assertEqual("non_harvest", pending["outcome_kind"])
                current = pending
            self.assertEqual("non_harvest", current["outcome_kind"])
            self.assertEqual(
                declaration["transition_id"], current["transition_id"]
            )
            return
        if declaration.get("measurement_id") is None:
            self.assertIsNone(declaration["expected_complete_card_gain"])
            current = next(
                row for row in self.work_inputs["harvest_outcome_history"]["entries"]
                if row.get("transition_id") == declaration["transition_id"]
            )
            self.assertEqual(declaration["bundle_id"], current["bundle_id"])
            self.assertIsNone(current["expected_complete_card_gain"])
            self.assertFalse(any(
                row["transition_id"] == declaration["transition_id"]
                for row in self.work_inputs["cohort_measurements"]["transition_measurements"]
            ))
            return
        bundle = next(
            row
            for row in work_selection["coverage_family"]["candidate_bundles"]
            if row["bundle_id"] == declaration["bundle_id"]
        )

        self.assertRegex(declaration["measurement_id"], r"^measurement:")
        self.assertNotIn("expected_complete_card_gain", declaration)
        self.assertEqual("generated_probe", bundle["measurement_status"])
        self.assertFalse(
            any(field.startswith("frontier_") for field in bundle)
        )
        transition_measurement = next(
            row
            for row in self.work_inputs["cohort_measurements"][
                "transition_measurements"
            ]
            if row["transition_id"] == declaration["transition_id"]
        )
        measurement = transition_measurement["measurement"]
        self.assertEqual(
            declaration["measurement_id"], measurement["measurement_id"]
        )
        self.assertEqual(bundle["bundle_id"], measurement["bundle_id"])
        if bundle["measurement_probe_id"] != measurement["probe_id"]:
            current = next(
                row
                for row in self.work_inputs["harvest_outcome_history"]["entries"]
                if row.get("transition_id") == declaration["transition_id"]
            )
            self.assertEqual(
                bundle["measurement_probe_id"],
                current["forecast_correction"]["measurement_probe_id"],
            )
        coverage = work_selection["coverage_family"]
        self.assertGreater(measurement["complete_card_gain"], 0)
        self.assertTrue(
            transition_measurement_matches_policy(
                measurement,
                bundle=bundle,
                coverage=coverage,
            )
        )
        self.assertTrue(
            measurement["complete_card_gain"]
            >= coverage["minimum_complete_card_gain"]
            or measurement["exact_ability_gain"]
            >= coverage["minimum_exact_ability_gain"]
            or measurement["material_residual_reduction"]
            >= coverage["minimum_material_residual_reduction"]
        )

    def test_stale_generated_measurement_fails_before_selection(self):
        inputs = _without_pending_harvest_transition(self.work_inputs)
        token = next(
            row
            for row in inputs["cohort_measurements"]["measurements"]
            if row["bundle_id"] == "bundle:fixed-token-creation-contexts"
        )
        token["cohort_fingerprint"] = "0" * 64
        _refingerprint(inputs["cohort_measurements"])

        with self.assertRaisesRegex(WorkSelectionError, "identity or metric"):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=self.catalog["work_selection"],
                inputs=inputs,
            )

    def test_measurement_freshness_ignores_unrelated_frontier_churn(self):
        inputs = _with_satisfied_exit_and_no_pending_transition(self.work_inputs)
        coverage = self.catalog["work_selection"]["coverage_family"]
        baseline = validated_candidate_frontier_measurements(
            inputs["card_unlock_frontier"], coverage["candidate_bundles"],
            coverage["value_weights"], inputs["cohort_measurements"], coverage,
        )
        self.assertTrue(baseline)
        frontier = inputs["card_unlock_frontier"]
        frontier["fingerprint"] = "f" * 64
        measured_family_ids = {
            family_id
            for bundle in self.catalog["work_selection"]["coverage_family"][
                "candidate_bundles"
            ]
            if bundle["measurement_probe_id"] is not None
            for family_id in bundle["member_family_ids"]
        }
        unrelated = next(
            row
            for row in frontier["family_candidates"]
            if row["family_id"] not in measured_family_ids
        )
        unrelated["affected_cards"] += 1
        inputs["cohort_measurements"]["frontier_fingerprint"] = "f" * 64
        _refingerprint(inputs["cohort_measurements"])

        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )

        current = validated_candidate_frontier_measurements(
            frontier, coverage["candidate_bundles"], coverage["value_weights"],
            inputs["cohort_measurements"], coverage,
        )
        self.assertEqual(baseline, current)
        # Other atomic families may legitimately become eligible as support
        # grows; validate selection without pinning the whole queue to none.
        selected_work_candidate(work)

    def test_relevant_frontier_change_requires_generated_remeasurement(self):
        inputs = _without_pending_harvest_transition(self.work_inputs)
        inputs["card_unlock_frontier"]["fingerprint"] = "e" * 64
        token_family = next(
            row
            for row in inputs["card_unlock_frontier"]["family_candidates"]
            if row["family_id"] == "effect_clause:create-token"
        )
        token_family["affected_cards"] += 1
        inputs["cohort_measurements"]["frontier_fingerprint"] = "e" * 64
        _refingerprint(inputs["cohort_measurements"])

        with self.assertRaisesRegex(WorkSelectionError, "identity or metric"):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=self.catalog["work_selection"],
                inputs=inputs,
            )

    def test_completed_bundle_retires_and_upper_bound_requires_bounded_cohort(self):
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=self.work_inputs,
        )
        candidate_ids = {
            candidate["candidate_id"] for candidate in work["candidates"]
        }
        self.assertTrue(
            {
                "bundle:commander-pairing-keywords",
                "bundle:fixed-optional-effect-choices",
            }.isdisjoint(candidate_ids)
        )
        optional_measurement = next(
            row
            for row in self.work_inputs["cohort_measurements"]["measurements"]
            if row["bundle_id"] == "bundle:fixed-optional-effect-choices"
        )
        self.assertEqual(
            "retired_below_harvest_floor", optional_measurement["decision"]
        )
        coverage_policy = self.catalog["work_selection"]["coverage_family"]
        for metric, threshold in (
            ("complete_card_gain", "minimum_complete_card_gain"),
            ("exact_ability_gain", "minimum_exact_ability_gain"),
            (
                "material_residual_reduction",
                "minimum_material_residual_reduction",
            ),
        ):
            with self.subTest(metric=metric):
                self.assertLess(
                    optional_measurement[metric],
                    coverage_policy[threshold],
                )
        self.assertFalse(optional_measurement["grants_gameplay_trust"])

        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        measurement = candidate_frontier_measurements(
            frontier, policies, weights, {}
        )[0]
        status, reason = bundle_measurement_decision(
            "upper_bound_only",
            measurement["bounded_executable_verified"],
        )

        self.assertTrue(measurement["bounded_executable_verified"])
        self.assertEqual("upper_bound_only", status)
        self.assertIn("only an upper bound", reason)

    def test_implementation_backed_bundle_uses_measured_exact_ability_floor(self):
        measurement = {
            "measurement_outcome_current": True,
            "bounded_executable_verified": True,
            "members": [{"lowerable_untrusted_abilities": 0}],
        }
        gains = {"exact_abilities": 101}
        lowerable = bundle_lowerable_abilities(measurement, gains)
        coverage = self.catalog["work_selection"]["coverage_family"]
        readiness, eligible, _reason = _frontier_decision(
            candidate_id="bundle:implementation-backed-fixture",
            complete_gain=16,
            ability_gain=101,
            residual_gain=86,
            lowerable_untrusted_abilities=lowerable,
            sole_blockers=16,
            prerequisites=(),
            effort="small",
            policy={
                **coverage,
                "consecutive_subthreshold_harvests": 0,
            },
        )

        self.assertEqual(101, lowerable)
        self.assertTrue(eligible)
        self.assertEqual(
            "major_exact_ability_harvest",
            readiness,
        )

        measurement["measurement_outcome_current"] = False
        self.assertEqual(
            0, bundle_lowerable_abilities(measurement, gains)
        )

    def test_bounded_bundle_fails_closed_when_lowerable_census_drifts(self):
        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        measurement = candidate_frontier_measurements(
            frontier, policies, weights, {}
        )[0]
        self.assertTrue(measurement["bounded_executable_verified"])

        frontier["family_candidates"][0][
            "lowerable_untrusted_abilities"
        ] = 0
        measurement = candidate_frontier_measurements(
            frontier, policies, weights, {}
        )[0]
        status, reason = bundle_measurement_decision(
            policies[0]["measurement_status"],
            measurement["bounded_executable_verified"],
        )

        self.assertFalse(measurement["bounded_executable_verified"])
        self.assertEqual("upper_bound_only", status)
        self.assertIn("no longer matches", reason)

    def test_completed_candidate_bundle_retires_when_all_members_disappear(self):
        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        frontier["family_candidates"] = []

        self.assertEqual(
            [],
            candidate_frontier_measurements(frontier, policies, weights, {}),
        )

    def test_partially_missing_candidate_bundle_remains_invalid(self):
        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        frontier["family_candidates"].pop()

        with self.assertRaisesRegex(
            WorkSelectionBundleError,
            "references missing families: keyword_dependency:fixture-b",
        ):
            candidate_frontier_measurements(frontier, policies, weights, {})

    def test_partially_missing_bundle_retires_only_with_current_empty_probe_evidence(self):
        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        frontier['family_candidates'].pop()
        bundle=policies[0];bundle['measurement_probe_id']='empty-current-fixture'
        outcome={'probe_id':bundle['measurement_probe_id'],'cohort_fingerprint':bundle_measurement_fingerprint(frontier,bundle),
                 'decision':'retired_below_harvest_floor','affected_commander_cards':0,'complete_card_gain':0,
                 'exact_ability_gain':0,'material_residual_reduction':0,'one_additional_blocker_cards':0,
                 'two_additional_blocker_cards':0,'grants_gameplay_trust':False}
        self.assertEqual([],candidate_frontier_measurements(frontier,policies,weights,{bundle['bundle_id']:outcome}))
        for mutation in ({'cohort_fingerprint':'stale'},{'probe_id':'different'},{'affected_commander_cards':True},
                         {'complete_card_gain':1},{'exact_ability_gain':True},{'grants_gameplay_trust':True}):
            with self.assertRaises(WorkSelectionBundleError):
                candidate_frontier_measurements(frontier,policies,weights,{bundle['bundle_id']:{**outcome,**mutation}})

    def test_current_retired_partial_cohort_keeps_only_live_family_rows(self):
        frontier, policies, weights = _bounded_candidate_bundle_fixture()
        frontier['family_candidates'].pop()
        bundle=policies[0];bundle['measurement_probe_id']='current-retired-fixture'
        outcome={'probe_id':bundle['measurement_probe_id'],'cohort_fingerprint':bundle_measurement_fingerprint(frontier,bundle),
                 'decision':'retired_below_harvest_floor','affected_commander_cards':4,'complete_card_gain':0,
                 'exact_ability_gain':0,'material_residual_reduction':0,'one_additional_blocker_cards':0,
                 'two_additional_blocker_cards':0,'grants_gameplay_trust':False}
        result=candidate_frontier_measurements(frontier,policies,weights,{bundle['bundle_id']:outcome})
        self.assertEqual(1,len(result))
        self.assertEqual(1,len(result[0]['members']))
        self.assertEqual(0,result[0]['gains']['exact_cards'])
        for mutation in ({'cohort_fingerprint':'stale'},{'decision':'bounded_executable'},{'complete_card_gain':1}):
            with self.assertRaises(WorkSelectionBundleError):
                candidate_frontier_measurements(frontier,policies,weights,{bundle['bundle_id']:{**outcome,**mutation}})

        self.assertEqual(
            [],
            candidate_frontier_measurements(
                frontier,
                policies,
                weights,
                {},
                completed_bundle_ids={policies[0]["bundle_id"]},
            ),
        )

    def test_material_residual_threshold_is_disjunctive(self):
        inputs = deepcopy(self.work_inputs)
        inputs["card_unlock_frontier"]["family_candidates"] = [
            {
                "family_id": "effect_clause:residual-floor-fixture",
                "base_family": "effect_clause",
                "expected_exact_card_gain": 10,
                "estimated_effort": "medium",
                "prerequisites": [],
                "runtime_compiler_readiness": "missing_lowering",
                "affected_cards": 140,
                "sole_blocker_cards": 10,
                "one_additional_blocker_cards": 30,
                "two_additional_blocker_cards": 40,
                "expected_exact_ability_gain": 20,
                "expected_material_residual_gain": 120,
                "lowerable_untrusted_abilities": 120,
                "interaction_risk": "medium",
            },
            *_reviewed_frontier_comparisons(inputs),
        ]
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=self.catalog["work_selection"],
            inputs=inputs,
        )
        candidate = next(
            row
            for row in work["candidates"]
            if row["candidate_id"]
            == "frontier:effect_clause:residual-floor-fixture"
        )

        self.assertTrue(candidate["eligible"])
        self.assertEqual(
            "major_material_residual_harvest",
            candidate["runtime_readiness"]["status"],
        )

    def test_covered_fail_closed_pressure_does_not_create_false_foreground(self):
        inputs = _with_satisfied_exit_and_no_pending_transition(self.work_inputs)
        reviewed_comparisons = _reviewed_frontier_comparisons(inputs)
        inputs["card_unlock_frontier"]["family_candidates"] = [
            {
                "family_id": "effect_clause:major-ability-fixture",
                "base_family": "effect_clause:major-ability-fixture",
                "expected_exact_card_gain": 0,
                "estimated_effort": "large",
                "prerequisites": [],
                "runtime_compiler_readiness": "missing_lowering",
                "affected_cards": 108,
                "sole_blocker_cards": 0,
                "one_additional_blocker_cards": 20,
                "two_additional_blocker_cards": 40,
                "expected_exact_ability_gain": 108,
                "expected_material_residual_gain": 108,
                "lowerable_untrusted_abilities": 108,
                "interaction_risk": "medium",
            },
            *reviewed_comparisons,
        ]
        policy = deepcopy(self.catalog["work_selection"])
        policy["coverage_family"]["candidate_limit"] = len(
            inputs["card_unlock_frontier"]["family_candidates"]
        )
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=policy,
            inputs=inputs,
        )
        candidates = [
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"].startswith(
                "interaction-implementation:"
            )
        ]
        pressure = max(
            candidates,
            key=lambda candidate: candidate["interaction_debt_introduced"][
                "high_risk_fail_closed_pair_incidence"
            ],
        )

        self.assertTrue(candidates)
        selected = selected_work_candidate(work)
        if selected is not None:
            self.assertNotEqual(pressure["candidate_id"], selected["candidate_id"])
            if any(row["implementation_eligible"] for row in work["candidates"]):
                self.assertTrue(selected["implementation_eligible"])
            else:
                self.assertFalse(selected["implementation_eligible"])
                self.assertEqual("cohort_measurement", selected["work_state"])
                self.assertFalse(selected["measurement_task"]["grants_gameplay_trust"])
        structural = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:major-ability-fixture"
        )
        self.assertFalse(structural["eligible"])
        self.assertEqual(
            "structural_nonexecuting",
            structural["runtime_readiness"]["status"],
        )
        self.assertFalse(pressure["eligible"])
        self.assertEqual(
            "safe_but_unimplemented",
            pressure["runtime_readiness"]["status"],
        )
        self.assertGreater(
            pressure["interaction_debt_introduced"][
                "high_risk_fail_closed_pair_incidence"
            ],
            0,
        )
        self.assertIn("does not block", pressure["reranking_reason"])
        architecture = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "architecture:engine-mutation-and-specificity-debt"
        )
        self.assertFalse(architecture["eligible"])
        self.assertEqual(
            "rolling_nonblocking",
            architecture["runtime_readiness"]["status"],
        )

    def test_structural_frontier_volume_cannot_become_foreground(self):
        inputs = _with_dependency_ready_compiler_harvest(self.work_inputs)
        inputs["card_unlock_frontier"]["family_candidates"].insert(
            0,
            {
                "family_id": "effect_clause:structural-fixture",
                "base_family": "effect_clause:structural-fixture",
                "expected_exact_card_gain": 0,
                "estimated_effort": "small",
                "prerequisites": [],
                "runtime_compiler_readiness": "missing_lowering",
                "affected_cards": 900,
                "sole_blocker_cards": 0,
                "one_additional_blocker_cards": 400,
                "two_additional_blocker_cards": 300,
                "expected_exact_ability_gain": 900,
                "expected_material_residual_gain": 900,
                "interaction_risk": "medium",
            },
        )
        policy = deepcopy(self.catalog["work_selection"])
        policy["coverage_family"]["candidate_limit"] = len(
            inputs["card_unlock_frontier"]["family_candidates"]
        )
        work = build_work_selection(
            selected_batch=self.queue["selected_batch"],
            policy=policy,
            inputs=inputs,
        )
        structural = next(
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_id"]
            == "frontier:effect_clause:structural-fixture"
        )

        self.assertFalse(structural["eligible"])
        self.assertEqual(
            "structural_nonexecuting",
            structural["runtime_readiness"]["status"],
        )
        selected = selected_work_candidate(work)
        self.assertIsNotNone(selected)
        self.assertTrue(selected["implementation_eligible"])
        self.assertNotEqual(structural["candidate_id"], selected["candidate_id"])
        fixture = next(row for row in work["candidates"]
                       if row["candidate_id"] == "frontier:effect_clause:fixture-harvest")
        self.assertTrue(fixture["implementation_eligible"])

    def test_scheduler_markdown_represents_no_eligible_candidate(self):
        queue = deepcopy(self.queue)
        work = queue["work_selection"]
        work["selected_candidate_id"] = None
        work["eligible_candidate_count"] = 0
        work["implementation_eligible_candidate_count"] = 0
        for candidate in work["candidates"]:
            candidate["eligible"] = False
            candidate["implementation_eligible"] = False
            if candidate["selection_state"] == "selected":
                candidate["selection_state"] = "blocked"
        markdown = _compact_markdown(queue)
        self.assertIn("Selected cross-program work: `none`", markdown)
        self.assertIn("Selected work class: `none`", markdown)
        self.assertIn("Selected work state: `none`", markdown)
        self.assertIn("No serious candidate currently meets", markdown)

    def test_work_selection_selected_candidate_contract_handles_none(self):
        work = deepcopy(self.queue["work_selection"])
        work["selected_candidate_id"] = None
        for candidate in work["candidates"]:
            candidate["eligible"] = False
            candidate["implementation_eligible"] = False
            if candidate["selection_state"] == "selected":
                candidate["selection_state"] = "blocked"
        work["eligible_candidate_count"] = 0
        work["implementation_eligible_candidate_count"] = 0
        self.assertIsNone(selected_work_candidate(work))

        eligible = deepcopy(work)
        eligible["candidates"][0]["eligible"] = True
        eligible["eligible_candidate_count"] = 1
        with self.assertRaisesRegex(
            WorkSelectionError,
            "none are eligible",
        ):
            selected_work_candidate(eligible)

        missing = deepcopy(self.queue["work_selection"])
        missing["selected_candidate_id"] = "fixture:missing"
        with self.assertRaisesRegex(
            WorkSelectionError,
            "one eligible selected row",
        ):
            selected_work_candidate(missing)

        outranked = deepcopy(work)
        selected, implementation = outranked["candidates"][:2]
        outranked["selected_candidate_id"] = selected["candidate_id"]
        selected["eligible"] = True
        selected["implementation_eligible"] = False
        selected["selection_state"] = "selected"
        implementation["eligible"] = True
        implementation["implementation_eligible"] = True
        implementation["selection_state"] = "deferred"
        outranked["eligible_candidate_count"] = 2
        outranked["implementation_eligible_candidate_count"] = 1
        with self.assertRaisesRegex(
            WorkSelectionError,
            "cannot outrank implementation-eligible work",
        ):
            selected_work_candidate(outranked)

    def test_runtime_text_candidates_are_split_by_declared_subsystem(self):
        work = self.queue["work_selection"]
        candidates = [
            candidate
            for candidate in work["candidates"]
            if candidate["candidate_class"]
            == "prohibited_runtime_semantics"
        ]
        self.assertNotIn(
            "architecture:runtime-oracle-text-subsystem-attribution",
            {candidate["candidate_id"] for candidate in candidates},
        )
        runtime_total = int(
            self.work_inputs["architecture_audit"]["architecture"]
            ["runtime_oracle_text_access"]
            ["prohibited_runtime_interpretation_count"]
        )
        self.assertEqual(
            runtime_total,
            sum(
                int(candidate["runtime_oracle_text_removal"]["expected_count"])
                for candidate in candidates
            ),
        )
        subsystems_with_debt = {
            str(capsule["id"])
            for capsule in self.work_inputs["architecture_audit"]
            ["architecture"]["subsystem_capsules"]
            if int(capsule["prohibited_runtime_oracle_text_accesses"]) > 0
        }
        self.assertEqual(
            subsystems_with_debt,
            {candidate["universal_subsystem"] for candidate in candidates},
        )

    def test_every_serious_candidate_carries_auditable_reranking_context(self):
        required = {
            "candidate_id",
            "candidate_class",
            "universal_subsystem",
            "reusable_piece_ids",
            "rules_dependency_ids",
            "compiler_readiness",
            "runtime_readiness",
            "assurance_readiness",
            "affected_commander_cards",
            "sole_blocker_cards",
            "one_additional_blocker_cards",
            "two_additional_blocker_cards",
            "expected_exact_ability_gain",
            "expected_complete_card_gain",
            "expected_material_residual_reduction",
            "interaction_debt_introduced",
            "architecture_debt_removed",
            "direct_write_migration",
            "engine_extraction",
            "runtime_oracle_text_removal",
            "estimated_effort",
            "reranking_reason",
            "eligible",
            "implementation_eligible",
            "work_state",
            "measurement_task",
            "priority_within_class",
            "bundle",
            "rank",
            "selection_state",
        }
        candidates = self.queue["work_selection"]["candidates"]
        self.assertTrue(candidates)
        for candidate in candidates:
            self.assertEqual(required, set(candidate))
            self.assertTrue(candidate["reranking_reason"])
            self.assertTrue(candidate["universal_subsystem"])
        history = self.queue["work_selection"]["reviewed_rerank_history"]
        self.assertEqual(
            self.catalog["work_selection"]["reviewed_rerank_history"],
            history,
        )
        candidate_ids = {candidate["candidate_id"] for candidate in candidates}
        for row in history:
            self.assertEqual(
                {"candidate_id", "selected_over", "reason"}, set(row)
            )
            self.assertRegex(row["candidate_id"], r"^(rules|compiler):")
            self.assertIn(row["selected_over"], candidate_ids)
            self.assertNotEqual(row["candidate_id"], row["selected_over"])
            self.assertGreaterEqual(len(row["reason"].split()), 12)

    def test_single_family_static_probe_policy_is_closed(self):
        policy = deepcopy(self.catalog["work_selection"])
        measured = next(
            row
            for row in policy["coverage_family"]["candidate_bundles"]
            if row["bundle_id"]
            == "bundle:fixed-public-state-characteristics"
        )
        bundles, _weights = validate_bundle_policy(
            policy["coverage_family"]
        )
        self.assertEqual(["static"], measured["source_contexts"])
        self.assertEqual(1, len(measured["member_family_ids"]))
        self.assertIn(measured, bundles)

        measured["member_family_ids"] = []
        with self.assertRaisesRegex(
            WorkSelectionBundleError, "closed identities"
        ):
            validate_bundle_policy(policy["coverage_family"])

    def test_work_selection_policy_fails_closed(self):
        policy = deepcopy(self.catalog["work_selection"])
        policy["priority_classes"].append(policy["priority_classes"][0])
        with self.assertRaisesRegex(
            WorkSelectionError, "priority classes"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=policy,
                inputs=self.work_inputs,
            )

        policy = deepcopy(self.catalog["work_selection"])
        duplicate_context_bundle = next(
            row
            for row in policy["coverage_family"]["candidate_bundles"]
            if row["measurement_status"] == "generated_probe"
        )
        duplicate_context_bundle["source_contexts"].append(
            duplicate_context_bundle["source_contexts"][0]
        )
        with self.assertRaisesRegex(
            WorkSelectionError, "closed identities"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=policy,
                inputs=self.work_inputs,
            )

        policy = deepcopy(self.catalog["work_selection"])
        measured = next(
            row
            for row in policy["coverage_family"]["candidate_bundles"]
            if row["measurement_status"] == "generated_probe"
        )
        measured["source_contexts"] = ["spell"]
        bundles, _weights = validate_bundle_policy(
            policy["coverage_family"]
        )
        self.assertIn(measured, bundles)

        inputs = deepcopy(self.work_inputs)
        measured = next(
            row
            for row in inputs["cohort_measurements"]["measurements"]
            if row["bundle_id"] == "bundle:fixed-token-creation-contexts"
        )
        measured["grants_gameplay_trust"] = True
        _refingerprint(inputs["cohort_measurements"])
        with self.assertRaisesRegex(
            WorkSelectionError, "identity or metric"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=self.catalog["work_selection"],
                inputs=inputs,
            )

        inputs = deepcopy(self.work_inputs)
        measured = next(
            row
            for row in inputs["cohort_measurements"]["measurements"]
            if row["bundle_id"] == "bundle:fixed-token-creation-contexts"
        )
        measured["exact_ability_gain"] = 100
        _refingerprint(inputs["cohort_measurements"])
        with self.assertRaisesRegex(
            WorkSelectionError, "contradicts the harvest floors"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=self.catalog["work_selection"],
                inputs=inputs,
            )

        inputs = deepcopy(self.work_inputs)
        inputs["harvest_outcome_history"]["entries"][-1][
            "actual_complete_card_gain"
        ] += 1
        with self.assertRaisesRegex(
            WorkSelectionError, "fingerprint is stale"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=self.catalog["work_selection"],
                inputs=inputs,
            )

        policy = deepcopy(self.catalog["work_selection"])
        policy["reviewed_rerank_history"][0]["selected_over"] = (
            "frontier:missing-completed-candidate"
        )
        with self.assertRaisesRegex(
            WorkSelectionError, "selected_over must reference a current candidate"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=policy,
                inputs=self.work_inputs,
            )

        policy = deepcopy(self.catalog["work_selection"])
        policy["coverage_family"]["approved_prerequisite_exceptions"] = [
            *policy["coverage_family"]["approved_prerequisite_exceptions"],
            {
                "candidate_id": "frontier:missing-prerequisite-fixture",
                "expected_downstream_complete_card_gain": 100,
                "reason": "A missing candidate must never become an exception.",
            }
        ]
        with self.assertRaisesRegex(
            WorkSelectionError, "current serious frontier candidate"
        ):
            build_work_selection(
                selected_batch=self.queue["selected_batch"],
                policy=policy,
                inputs=self.work_inputs,
            )

        with self.assertRaisesRegex(
            RulesSchedulerError, "work-selection inputs"
        ):
            build_rules_dependency_queue(
                self.rule_index,
                self.conformance,
                self.catalog,
                self.capabilities,
                repository_root=ROOT,
            )


if __name__ == "__main__":
    unittest.main()
