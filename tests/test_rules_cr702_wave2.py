"""Wave 2 verification checks for promoted CR 702 keyword rules."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from quorune.banding_model import LEGENDARY_BANDING
from quorune.continuous_effects import keyword_is_removed
from quorune.landwalk_vocabulary import LANDWALK_KEYWORDS, LANDWALK_REQUIREMENTS
from quorune.rules.sectors import Sector


ROOT = Path(__file__).resolve().parents[1]
RULE_INDEX = ROOT / "rules" / "rule-index.json"
VERIFIED_FILE = ROOT / "rules" / "conformance-reviews" / "cr-702-unreviewed-verified.json"
BLOCKED_FILE = ROOT / "rules" / "conformance-reviews" / "cr-702-unreviewed-blocked.json"
LANDWALK_FILE = ROOT / "rules" / "conformance-reviews" / "cr-702-landwalk.json"


class Cr702Wave2Tests(unittest.TestCase):
    def test_landwalk_vocabulary_covers_all_cr702_14c_forms(self) -> None:
        expected = {
            "plainswalk", "islandwalk", "swampwalk", "mountainwalk", "forestwalk",
            "desertwalk", "artifact landwalk", "legendary landwalk",
            "nonbasic landwalk", "snow landwalk",
            "snow plainswalk", "snow islandwalk", "snow swampwalk",
            "snow mountainwalk", "snow forestwalk",
        }
        self.assertEqual(expected, set(LANDWALK_KEYWORDS))
        self.assertEqual(15, len(LANDWALK_REQUIREMENTS))

    def test_banding_loss_asymmetry_and_sector_enum_boundaries(self) -> None:
        self.assertTrue(keyword_is_removed(LEGENDARY_BANDING, "Banding"))
        self.assertFalse(keyword_is_removed("Banding", LEGENDARY_BANDING))
        self.assertEqual({"alpha", "beta", "gamma"}, {s.value for s in Sector})

    def test_wave2_promoted_and_blocked_files_are_disjoint_and_pinned(self) -> None:
        rules = {r["rule_id"]: r for r in json.loads(RULE_INDEX.read_text(encoding="utf-8"))["rules"]}
        verified = json.loads(VERIFIED_FILE.read_text(encoding="utf-8"))["cases"]
        blocked = json.loads(BLOCKED_FILE.read_text(encoding="utf-8"))["cases"]
        landwalk = json.loads(LANDWALK_FILE.read_text(encoding="utf-8"))["cases"]

        v_ids = {c["rule_id"] for c in verified}
        b_ids = {c["rule_id"] for c in blocked}
        self.assertFalse(v_ids & b_ids)
        self.assertEqual(300, len(v_ids) + len(b_ids))
        for case in (*verified, *landwalk):
            row = rules[case["rule_id"]]
            self.assertEqual(row["text_sha256"], case["rule_text_sha256"])
            if case["status"] == "passing":
                self.assertTrue(case["reviewed"])
                self.assertEqual("executable_engine", case["assertion_kind"])
                self.assertEqual([], case["blockers"])
                self.assertTrue(case["executable_test_ids"])
                self.assertEqual(set(case["required_scenarios"]), set(case["covered_scenarios"]))
