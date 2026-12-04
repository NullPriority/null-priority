from __future__ import annotations

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from quorune.work_selection_evidence import ADMISSION_RECOVERY_IDS
from quorune.work_selection_history_metrics import CATALOG_SNAPSHOT_CHANGE
from tests.common import ROOT
from scripts.validate_pr_body import (
    EVIDENCE_CLASSES,
    validate_body,
    validate_generated_evidence,
    validate_status_changes,
)
from scripts.pr_evidence import (
    CAPABILITY_CLOSED_IDENTITY_FIELD,
    _capability_closed_retention,
    build_pr_evidence,
    render_pr_evidence_markdown,
    semantic_evidence_metadata,
    require_support_delivery_floor,
    PullRequestEvidenceError,
)


TEMPLATE = (ROOT / ".github" / "pull_request_template.md").read_text(
    encoding="utf-8"
)


def valid_body() -> str:
    evidence = "\n".join(
        f"| {name} | N/A — this CI-policy change does not alter that behavioral surface. |"
        for name in EVIDENCE_CLASSES
    )
    return f"""# Summary

Validate pull-request descriptions before expensive certification jobs begin.

## Change class and authority

- Change class: tooling
- Governing rules or capabilities: N/A — repository policy only.
- Oracle/rulings snapshot: N/A — no card data is changed.
- Supported profile affected: N/A — protocol behavior is unchanged.
- Exact source head: current GitHub PR head; see PR / Plan summary.

## Ownership and implementation

- Shared owner: deterministic early CI validator
- Supported grammar or mechanic: N/A — CI policy only.
- Explicit exclusions: gameplay and compiler behavior are unchanged.
- User-visible or semantic effect: pull-request review metadata is smaller.
- Duplicate or superseded paths removed: none
- Compiler/CardProgram effect: none

## Evidence

| Class | Result |
| --- | --- |
{evidence}

## Generated artifacts

- Source inputs changed: none
- Generators run: N/A — no generated source or output changed.
- Outputs changed: none
- Freshness checks: canonical finalizer check remains in public CI.

## Documentation and decisions

- Current documents changed: CI contributor guidance
- ADR added or superseded: N/A — this applies an existing policy.
- Changelog effect: none

## Limitations and rollback

- Exact remaining limitations: semantic evidence quality still requires review.
- Rollback plan: revert the validator and workflow step together.
- Compatibility or migration risk: none

## Safety checklist

- [x] Each mechanic has a reviewable ownership and evidence boundary; unrelated cleanup is excluded.
- [x] Advertised actions and accepted commands use the same authoritative legality path, or this is N/A with a reason above.
- [x] No card-name, collector-number, set-code, or Oracle-ID behavior was added to the generic runtime.
- [x] No direct `GameState` write was added outside a declared owner.
- [x] Deterministic replay, protocol/schema versions, privacy projection, and rollback are preserved or explicitly versioned and certified.
- [x] Generated outputs were regenerated only by their owners and contain no hand-edited metrics.
- [x] No credential, capability, private hand, library order, checkpoint, live record, bulk archive, database, cache, or artwork was added.
- [x] Third-party content remains within `docs/LEGAL_CONTENT_BOUNDARY.md`.
- [x] Required checks were not weakened, bypassed, renamed, or made optional.
- [x] Every N/A above includes a concrete reason.
"""


class PullRequestBodyPolicyTests(unittest.TestCase):
    def test_capability_closed_retention_exposes_losses_at_zero_net_gain(self):
        closed = ("exact", "trusted", "capability_closed")
        reviewed = ("exact", "trusted", "legacy_reviewed")
        base = {
            "card_data_snapshot": {"schema_version": 1},
            "cards_considered": 3,
            "capability_closed_programs": 2,
            "_card_states": {"retained": closed, "lost": closed, "gained": reviewed},
        }
        head = {**base, "_card_states": {"retained": closed, "lost": reviewed, "gained": closed}}
        self.assertEqual(
            {"gained_oracle_ids": ["gained"], "lost_oracle_ids": ["lost"]},
            _capability_closed_retention(base, head),
        )

        with self.assertRaisesRegex(PullRequestEvidenceError, "counts disagree"):
            _capability_closed_retention(base, {**head, "capability_closed_programs": 3})

        legacy = {**head, "_card_states": {**head["_card_states"], "lost": ("exact", "trusted", "")}}
        self.assertIsNone(_capability_closed_retention(base, legacy))
        self.assertIsNone(_capability_closed_retention(base, {**head, "card_data_snapshot": {"schema_version": 2}}))

    def test_optional_capability_closed_summary_must_match_exact_evidence(self):
        label = CAPABILITY_CLOSED_IDENTITY_FIELD
        value = "gained `1` and lost `1` on the pinned roster"
        supplied = f"## Generated base/head evidence\n\n- {label}: {value}\n"
        changed = supplied.replace("lost `1`", "lost `0`")
        duplicate = changed + f"- {label}: {value}\n"
        earlier = "## Generated base/head evidence\n"
        with patch("scripts.validate_pr_body.pr_evidence_markdown_fields", side_effect=lambda fields: dict(fields)):
            expected = {label: value}
            self.assertEqual((), validate_generated_evidence(supplied, expected))
            self.assertEqual((), validate_generated_evidence(earlier, expected))
            self.assertEqual(
                ("stale-pr-evidence",),
                tuple(f.code for f in validate_generated_evidence(changed, expected)),
            )
            self.assertEqual(
                ("stale-pr-evidence",),
                tuple(f.code for f in validate_generated_evidence(duplicate, expected)),
            )
            self.assertEqual(
                ("stale-pr-evidence",),
                tuple(f.code for f in validate_generated_evidence(supplied, {})),
            )

    def test_pr_receipt_comparison_reuses_only_identical_report_bytes(self):
        from scripts import harvest_outcome_history as history

        shared = ("shared-oid", b'{"shared": true}')
        before = {"shared.json": shared, "edited.json": ("same-oid", b'{"value": 1}')}
        after = {"shared.json": shared, "edited.json": ("same-oid", b'{"value": 2}')}
        paths = (("shared.json", False), ("edited.json", False))

        def receipt(*, commit, reports, shared_blob_receipts=None):
            return {
                "commit": commit,
                "reports": reports,
                "blobs": {path: {"hash": path} for path in reports},
                "reused_receipts": shared_blob_receipts,
            }

        with patch.object(history, "_report_specs", return_value=paths), patch.object(
            history, "_blobs", side_effect=(before, after)
        ), patch.object(history, "_receipt_from_reports", side_effect=receipt), patch.object(
            history, "_json_object", wraps=history._json_object
        ) as decode:
            base, head = history._receipt_pair(ROOT, "base", "head")
        self.assertEqual(3, decode.call_count)
        self.assertIs(base["reports"]["shared.json"][2], head["reports"]["shared.json"][2])
        self.assertEqual({"value": 2}, head["reports"]["edited.json"][2])
        self.assertEqual({"shared.json": base["blobs"]["shared.json"]}, head["reused_receipts"])

    def test_support_delivery_requires_500_actual_net_whole_cards(self) -> None:
        catalog = {"work_selection": {"coverage_family": {"minimum_pr_complete_card_gain": 500}}}
        evidence = {"cards": {"capability_closed": 499},
            "source_metadata": {"bundle_id": "bundle:combined-mechanics", "expected_complete_card_gain": 1000}}
        with self.assertRaisesRegex(PullRequestEvidenceError, "499.*500"):
            require_support_delivery_floor(evidence, catalog)
        evidence["cards"]["capability_closed"] = 500
        require_support_delivery_floor(evidence, catalog)
        evidence["cards"]["capability_closed"] = 750
        require_support_delivery_floor(evidence, catalog)

    def test_support_floor_cannot_be_avoided_by_metadata_or_ability_counts(self) -> None:
        catalog = {"work_selection": {"coverage_family": {"minimum_pr_complete_card_gain": 500}}}
        evidence = {"cards": {"capability_closed": 499}, "abilities": {"oracle_exact_node_delta": 1000},
            "source_metadata": {"bundle_id": None, "expected_complete_card_gain": None}}
        with self.assertRaisesRegex(PullRequestEvidenceError, "whole-card delivery"):
            require_support_delivery_floor(evidence, catalog)
        evidence["cards"]["capability_closed"] = 0
        require_support_delivery_floor(evidence, catalog)
        catalog["work_selection"]["coverage_family"]["minimum_pr_complete_card_gain"] = 499
        with self.assertRaisesRegex(PullRequestEvidenceError, "minimum of 500"):
            require_support_delivery_floor(evidence, catalog)

    def test_support_floor_requires_exact_proof_for_admission_recovery(self) -> None:
        catalog = {"work_selection": {"coverage_family": {"minimum_pr_complete_card_gain": 500}}}
        scope = ["00000000-0000-4000-8000-000000000001"]
        evidence = {
            "cards": {"capability_closed": 1},
            "source_metadata": {"bundle_id": None, ADMISSION_RECOVERY_IDS: scope},
        }
        with self.assertRaisesRegex(PullRequestEvidenceError, "lacks exact base/head proof"):
            require_support_delivery_floor(evidence, catalog)
        evidence["verified_admission_recovery_oracle_ids"] = scope
        require_support_delivery_floor(evidence, catalog)
        for mutation in (
            {"cards": {"capability_closed": 2}},
            {"source_metadata": {"bundle_id": "bundle:new-feature", ADMISSION_RECOVERY_IDS: scope}},
            {"verified_admission_recovery_oracle_ids": ["00000000-0000-4000-8000-000000000002"]},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(PullRequestEvidenceError):
                require_support_delivery_floor({**evidence, **mutation}, catalog)

    def test_catalog_refresh_has_unscored_delivery_evidence(self) -> None:
        change = {
            "base": {"oracle_source_sha256": "a" * 64, "rulings_source_sha256": "b" * 64},
            "head": {"oracle_source_sha256": "c" * 64, "rulings_source_sha256": "d" * 64},
        }
        catalog = {"work_selection": {"coverage_family": {"minimum_pr_complete_card_gain": 500}}}
        metadata = {"bundle_id": None, CATALOG_SNAPSHOT_CHANGE: change}
        evidence = {"cards": {"capability_closed": None}, "source_metadata": metadata}
        with self.assertRaisesRegex(PullRequestEvidenceError, "exact unscored base/head proof"):
            require_support_delivery_floor(evidence, catalog)
        evidence["verified_catalog_snapshot_change"] = change
        require_support_delivery_floor(evidence, catalog)
        for mutation in (
            {"cards": {"capability_closed": 1}},
            {"source_metadata": {**metadata, "bundle_id": "bundle:some-gain"}},
            {"verified_catalog_snapshot_change": {**change, "head": change["base"]}},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(PullRequestEvidenceError):
                require_support_delivery_floor({**evidence, **mutation}, catalog)

    def test_semantic_evidence_omits_internal_compiler_guard(self) -> None:
        catalog = json.loads(
            (ROOT / "platform" / "rules-subsystems.json").read_text(
                encoding="utf-8"
            )
        )

        metadata = semantic_evidence_metadata(catalog)
        declaration = catalog["work_selection"]["semantic_transition_declaration"]
        for field in (ADMISSION_RECOVERY_IDS, CATALOG_SNAPSHOT_CHANGE):
            if field in declaration:
                self.assertEqual(declaration[field], metadata.pop(field))

        self.assertEqual(
            {
                "transition_id",
                "bundle_id",
                "candidate_ids",
                "family_ids",
                "capability_ids",
                "expected_complete_card_gain",
                "measurement_id",
                "non_harvest_reason",
            },
            set(metadata),
        )

    def test_semantic_evidence_does_not_inherit_base_transition(self) -> None:
        catalog = json.loads(
            (ROOT / "platform" / "rules-subsystems.json").read_text(
                encoding="utf-8"
            )
        )

        metadata = semantic_evidence_metadata(
            catalog,
            previous_catalog=catalog,
        )

        self.assertIsNone(metadata["transition_id"])
        self.assertEqual([], metadata["family_ids"])
        self.assertIn("No semantic support transition", metadata["non_harvest_reason"])

    def test_ci_entrypoint_imports_repository_package(self) -> None:
        result = subprocess.run(
            [sys.executable, "scripts/validate_pr_body.py", "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(0, result.returncode, result.stderr)

    def codes(self, body: str) -> set[str]:
        return {failure.code for failure in validate_body(body, TEMPLATE)}

    def test_complete_description_is_accepted(self) -> None:
        self.assertEqual(set(), self.codes(valid_body()))

    def test_untouched_template_comment_is_rejected(self) -> None:
        comment = TEMPLATE.split("<!--", 1)[1].split("-->", 1)[0]
        body = valid_body().replace(
            "Validate pull-request descriptions",
            "<!--" + comment + "-->\n\n"
            "Validate pull-request descriptions",
        )
        self.assertIn("template-comment", self.codes(body))

    def test_missing_and_empty_required_sections_are_rejected(self) -> None:
        missing = valid_body().replace("# Summary", "# Overview", 1)
        self.assertIn("missing-section", self.codes(missing))
        empty = valid_body().replace(
            "Validate pull-request descriptions before expensive certification jobs begin.",
            "",
            1,
        )
        self.assertIn("empty-section", self.codes(empty))

    def test_structured_fields_cannot_be_left_blank(self) -> None:
        body = valid_body().replace(
            "- Shared owner: deterministic early CI validator", "- Shared owner:"
        )
        self.assertIn("blank-field", self.codes(body))

    def test_every_evidence_row_requires_a_result_or_reasoned_not_applicable(self) -> None:
        blank = valid_body().replace(
            "| Architecture and ownership | N/A — this CI-policy change does not alter that behavioral surface. |",
            "| Architecture and ownership | |",
        )
        self.assertIn("blank-evidence", self.codes(blank))
        bare = valid_body().replace(
            "| Headless browser and protocol | N/A — this CI-policy change does not alter that behavioral surface. |",
            "| Headless browser and protocol | N/A |",
        )
        self.assertIn("bare-not-applicable", self.codes(bare))

    def test_generated_claim_requires_canonical_write_finalizer(self) -> None:
        claimed = valid_body().replace(
            "- Source inputs changed: none",
            "- Source inputs changed: platform/readiness-source.json",
        ).replace(
            "- Outputs changed: none",
            "- Outputs changed: coverage/platform-readiness.json",
        )
        self.assertIn("missing-finalizer", self.codes(claimed))
        finalized = claimed.replace(
            "- Generators run: N/A — no generated source or output changed.",
            "- Generators run: `.\\.venv\\Scripts\\python.exe scripts/finalize_generated.py --write`",
        )
        self.assertNotIn("missing-finalizer", self.codes(finalized))

        generator_row = "- Generators run: N/A — no generated source or output changed."
        for commands, complete in (
            ("python scripts/finalize_generated.py --assemble", False),
            ("python scripts/cloud_generated_artifacts.py install-bundle", False),
            (
                "python scripts/finalize_generated.py --assemble and "
                "python scripts/cloud_generated_artifacts.py install-bundle",
                True,
            ),
        ):
            with self.subTest(commands=commands):
                cloud = claimed.replace(generator_row, "- Generators run: " + commands)
                self.assertEqual(not complete, "missing-finalizer" in self.codes(cloud))

    def test_pr_evidence_reconciles_cardprogram_and_architecture_deltas(self) -> None:
        catalog = json.loads(
            (ROOT / "platform" / "rules-subsystems.json").read_text(
                encoding="utf-8"
            )
        )
        provenance = {
            row["bundle_id"]: row
            for row in catalog["work_selection"]["harvest_provenance"]
        }

        def evidence(bundle_id: str, family_id: str, capability_id: str):
            row = provenance[bundle_id]
            head_program = json.loads(
                subprocess.run(
                    [
                        "git",
                        "show",
                        f"{row['head_commit']}:coverage/"
                        "card-program-coverage-commander.json",
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                ).stdout
            )
            return build_pr_evidence(
                ROOT,
                base_revision=row["base_commit"],
                head_revision=row["head_commit"],
                metadata={
                    "transition_id": bundle_id.removeprefix("bundle:"),
                    "compiler_version": head_program["compiler_version"],
                    "bundle_id": bundle_id,
                    "candidate_ids": row["candidate_ids"],
                    "family_ids": [family_id],
                    "capability_ids": [capability_id],
                    "expected_complete_card_gain": row[
                        "expected_complete_card_gain"
                    ],
                    "non_harvest_reason": None,
                },
            )

        tap_costs = evidence(
            "bundle:fixed-activated-tap-costs",
            "activated_cost:fixed-tap-costs",
            "activation.tap_untap_cost.fixed_set",
        )
        self.assertEqual(47, tap_costs["cards"]["oracle_exact"])
        self.assertEqual(47, tap_costs["cards"]["trusted"])
        self.assertEqual(
            67, tap_costs["abilities"]["oracle_exact_node_delta"]
        )
        self.assertEqual(
            0, tap_costs["abilities"]["card_program_record_delta"]
        )

        impulse = evidence(
            "bundle:fixed-impulse-access",
            "effect_clause:fixed-impulse-access",
            "zone.impulse_access.fixed",
        )
        self.assertEqual(41, impulse["abilities"]["oracle_exact_node_delta"])
        self.assertEqual(24, impulse["abilities"]["card_program_record_delta"])
        actual = impulse["architecture"]["actual_pr_source"]
        self.assertEqual(7064, actual["base"]["commander_engine_logical_lines"])
        self.assertEqual(7065, actual["head"]["commander_engine_logical_lines"])
        self.assertEqual(1, actual["delta"]["commander_engine_logical_lines"])
        baseline = impulse["architecture"]["reviewed_baseline"]
        self.assertEqual(
            7096, baseline["base"]["commander_engine_logical_lines"]
        )
        self.assertEqual(
            7065, baseline["head"]["commander_engine_logical_lines"]
        )
        self.assertEqual(-31, baseline["delta"]["commander_engine_logical_lines"])
        self.assertTrue(baseline["separate_from_actual_pr_source_delta"])

        body = valid_body()
        prefix, suffix = body.split("## Evidence", 1)
        body = prefix + render_pr_evidence_markdown(impulse) + "## Evidence" + suffix
        self.assertEqual((), validate_generated_evidence(body, impulse))
        stale = body.replace(impulse["exact_head_sha"], "f" * 40, 1)
        self.assertEqual(
            {"stale-pr-evidence"},
            {
                failure.code
                for failure in validate_generated_evidence(stale, impulse)
            },
        )

    def test_broad_local_success_claim_requires_command_and_numeric_result(self) -> None:
        unsupported = valid_body().replace(
            "canonical finalizer check remains in public CI.",
            "The full local test suite passed.",
        )
        self.assertIn("unsupported-local-claim", self.codes(unsupported))
        supported = unsupported.replace(
            "The full local test suite passed.",
            "The full local test suite passed: `python -m unittest tests.test_pr_body_policy`; 12 tests passed.",
        )
        self.assertNotIn("unsupported-local-claim", self.codes(supported))

    def test_broad_ci_success_claim_requires_actions_run_url(self) -> None:
        unsupported = valid_body().replace(
            "Validate pull-request descriptions before expensive certification jobs begin.",
            "Validate pull-request descriptions before expensive certification "
            "jobs begin. All required CI checks passed.",
        )
        self.assertIn("unsupported-ci-claim", self.codes(unsupported))
        supported = unsupported.replace(
            "All required CI checks passed.",
            "All required CI checks passed in "
            "https://github.com/MoellerJDev/quorune/actions/runs/31340000000.",
        )
        self.assertNotIn("unsupported-ci-claim", self.codes(supported))

    def test_unchecked_safety_assertion_is_rejected(self) -> None:
        body = valid_body().replace(
            "- [x] Each mechanic has a reviewable", "- [ ] Each mechanic has a reviewable"
        )
        self.assertIn("unchecked-safety", self.codes(body))

    def test_missing_safety_assertion_is_rejected(self) -> None:
        body = valid_body().replace(
            "- [x] Required checks were not weakened, bypassed, renamed, or made optional.\n",
            "",
        )
        self.assertIn("missing-safety", self.codes(body))

    def test_new_volatile_status_provenance_is_rejected(self) -> None:
        before = {"milestones": []}
        after = {
            "milestones": [
                {
                    "evidence": (
                        "PR #175 passed exact-head run 31340000000 on "
                        "rules/example-branch."
                    )
                }
            ]
        }
        failures = validate_status_changes(
            before, after, source="platform/readiness-source.json"
        )
        self.assertEqual({"volatile-status-provenance"}, {row.code for row in failures})

    def test_source_paths_under_branch_named_directories_are_not_provenance(self) -> None:
        before = {"scope": {"state_owner_modules": []}}
        after = {
            "scope": {
                "state_owner_modules": [
                    "quorune/rules/casting/commit.py",
                    "quorune/rules/activation/commit.py",
                ]
            }
        }
        self.assertEqual(
            (),
            validate_status_changes(
                before,
                after,
                source="platform/architecture-audit-source.json",
            ),
        )

    def test_standalone_feature_branch_remains_volatile_provenance(self) -> None:
        failures = validate_status_changes(
            {"milestones": []},
            {"milestones": [{"source": "rules/example-branch"}]},
            source="platform/readiness-source.json",
        )
        self.assertEqual({"volatile-status-provenance"}, {row.code for row in failures})

    def test_durable_repository_paths_are_not_feature_branch_provenance(self) -> None:
        failures = validate_status_changes(
            {"subsystems": []},
            {
                "subsystems": [
                    {
                        "adrs": [
                            "docs/adr/0018-unified-trigger-batch-ownership.md"
                        ]
                    }
                ]
            },
            source="platform/architecture-audit-source.json",
        )
        self.assertEqual((), failures)

    def test_new_explicit_historical_observation_is_durable(self) -> None:
        failures = validate_status_changes(
            {"historical_observations": []},
            {
                "historical_observations": [
                    {
                        "baseline_main_commit": "a" * 40,
                        "certification": {
                            "run_id": 31340000000,
                            "url": (
                                "https://github.com/MoellerJDev/quorune/"
                                "actions/runs/31340000000"
                            ),
                        },
                    }
                ]
            },
            source="platform/architecture-audit-source.json",
        )
        self.assertEqual((), failures)

    def test_unchanged_historical_provenance_is_not_reinterpreted(self) -> None:
        value = {
            "audit": {"baseline_main_commit": "a" * 40},
            "ci": {"run_id": 12345678},
        }
        self.assertEqual(
            (),
            validate_status_changes(
                value, value, source="platform/architecture-audit-source.json"
            ),
        )

    def test_changed_volatile_field_is_rejected_but_durable_policy_is_allowed(self) -> None:
        failures = validate_status_changes(
            {"ci": {"run_id": 12345678}},
            {"ci": {"run_id": 12345679}},
            source="platform/architecture-audit-source.json",
        )
        self.assertEqual(1, len(failures))
        durable = validate_status_changes(
            {"repository": {"default_branch": "main"}, "policy": "old"},
            {
                "repository": {"default_branch": "main"},
                "policy": "Exact-head public CI remains the merge authority.",
            },
            source="platform/readiness-source.json",
        )
        self.assertEqual((), durable)


if __name__ == "__main__":
    unittest.main()
