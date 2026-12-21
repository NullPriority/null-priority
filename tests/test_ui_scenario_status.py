"""Family evidence must stay narrower than a claim about all scenario variants."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.ui_command_evidence import summarize
from scripts.ui_scenario_status import ROOT, report


class ScenarioStatusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / "web/tests/interaction-voting-live.spec.ts"
        self.source.parent.mkdir(parents=True)
        self.source.write_text(
            'test("planar ballots advance by seat", async () => {});\n'
            'test(scene + " keeps commitments private", async () => {});\n', encoding="utf-8")
        self.catalogue = {
            "families": [
                {"id": "F47", "scope": "Planar vote", "decisions": ["semantic.choice"]},
                {"id": "F24", "scope": "Commitment", "decisions": ["semantic.choice"]},
                {"id": "F39", "scope": "Faces", "decisions": ["permanent.timestamp_order"]},
            ],
            "scenarios": [
                {"id": name, "status": "fixture_slice", "scope": name,
                 "family_ids": ids, "boundaries": ["a", "b"]}
                for name, ids in (("NP-FX-013", ["F47"]), ("NP-FX-014", ["F47", "F24"]),
                                  ("NP-FX-008", ["F24"]))
            ],
            "witnesses": [
                {"test": title, "families": [family], "file": self.source.relative_to(self.root).as_posix(),
                 "scope": "One bounded offer", "status": "browser_server_verified"}
                for title, family in (("planar ballots advance", "F47"), ("keeps commitments private", "F24"))
            ],
        }

    def observed(self, line=1, passed=True):
        offer = {"kind": "semantic.choice", "operation": "private_marker", "controls": ["select"],
                 "submitted": ["select"], "duplicate": False}
        result = {"status": "passed" if passed else "failed",
                  "annotations": [{"type": "issued-action-v2", "description": json.dumps(offer)}]}
        case = {"projectName": "chromium", "status": "expected", "expectedStatus": "passed", "results": [result]}
        spec = {"file": self.source.name, "line": line, "tags": ["@interaction-live"],
                "title": "private test title", "tests": [case]}
        return summarize({"suites": [{"specs": [spec]}]}, {})

    def test_related_ballot_and_secret_evidence_never_certifies_a_different_scenario(self):
        result = report(self.catalogue, self.observed(), root=self.root)
        self.assertEqual(result["scenarios"]["NP-FX-013"]["reviewed_slice"]["matched_sites"], ["witnesses/0"])
        unrelated = result["scenarios"]["NP-FX-014"]
        self.assertEqual(unrelated["related_live_families"], ["F47", "F24"])
        self.assertFalse(unrelated["reviewed_slice"]["live_witnesses"])
        self.assertEqual(unrelated["variant_coverage"], "not_established")
        self.assertEqual(result["unobserved_decisions"], ["permanent.timestamp_order"])
        self.assertNotIn("private_marker", json.dumps(result))
        self.assertNotIn("private test title", json.dumps(result))

    def test_parameterized_test_does_not_identify_the_exercised_variant(self):
        result = report(self.catalogue, self.observed(2), root=self.root)
        self.assertEqual(result["counts"]["matched_live_sites"], 0)
        self.assertEqual(result["scenarios"]["NP-FX-008"]["reviewed_slice"]["shared_sites"], ["witnesses/1"])
        self.assertEqual(result["scenarios_without_matching_site"], ["NP-FX-013"])

    def test_failed_missing_and_stale_runs_are_separate(self):
        without = report(self.catalogue, root=self.root)
        self.assertIsNone(without["unobserved_decisions"])
        self.assertIsNone(without["live_witnesses_without_matching_site"])
        self.assertEqual(without["missing_live_families"], ["F39"])
        failed = report(self.catalogue, self.observed(passed=False), root=self.root)
        self.assertIn("semantic.choice", failed["unobserved_decisions"])
        moved = report(self.catalogue, self.observed(99), root=self.root)
        self.assertEqual(moved["unmatched_observation_sites"], 1)
        self.assertEqual(moved["counts"]["matched_live_sites"], 0)
        self.assertNotIn("semantic.choice", moved["unobserved_decisions"])

    def test_seed_index_keeps_reviewed_slices_separate_from_full_coverage(self):
        catalogue = json.loads((ROOT / "platform/ui-interactions.json").read_text(encoding="utf-8"))
        result = report(catalogue)
        self.assertEqual(set(result["scenarios"]), {row["id"] for row in catalogue["scenarios"]})
        self.assertTrue(result["scenarios"]["NP-FX-001"]["reviewed_slice"]["live_witnesses"])
        self.assertTrue(all(row["variant_coverage"] == "not_established" for row in result["scenarios"].values()))
