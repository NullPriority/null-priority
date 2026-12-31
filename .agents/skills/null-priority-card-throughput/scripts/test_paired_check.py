"""Catalog selection and receipt behavior for the focused paired runner."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import paired_check as paired


class PairedCheckTests(unittest.TestCase):
    def test_compact_lane_cannot_reuse_an_inherited_pinned_database(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)
            compact, pinned = repo / "ci.sqlite3", repo / "source.sqlite3"
            compact.touch()
            pinned.touch()
            args = SimpleNamespace(compact_db=compact, pinned_db=None, pinned_only=False)
            original = {
                "MTG_CARD_DB": str(pinned),
                "QUORUNE_PINNED_CARD_DB": str(pinned),
                "QUORUNE_PINNED_ORACLE_SHA256": "a" * 64,
            }
            self.assertEqual(paired.catalog_paths(repo, args, original), (compact, pinned))
            first = paired.lane_environment(repo, original, "compact", compact)
            second = paired.lane_environment(repo, original, "pinned", pinned)
            for key in ("MTG_CARD_DB", "NP_TEST_DATABASE", "QUORUNE_TEST_DB"):
                self.assertEqual(first[key], str(compact))
                self.assertEqual(second[key], str(pinned))
            for key in ("QUORUNE_PINNED_CARD_DB", "QUORUNE_PINNED_ORACLE_SHA256"):
                self.assertNotIn(key, first)
                self.assertEqual(second[key], original[key])

    def test_missing_or_identical_databases_and_unmatched_pins_fail_before_launch(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)
            pinned = repo / "source.sqlite3"
            pinned.touch()
            args = SimpleNamespace(compact_db=pinned, pinned_db=pinned, pinned_only=False)
            with self.assertRaisesRegex(ValueError, "distinct"):
                paired.catalog_paths(repo, args, {})
            args.compact_db = repo / "missing"
            with self.assertRaisesRegex(ValueError, "compact-db"):
                paired.catalog_paths(repo, args, {})
            args.pinned_only = True
            self.assertEqual(paired.catalog_paths(repo, args, {}), (None, pinned))
            with self.assertRaisesRegex(ValueError, "Oracle SHA-256"):
                paired.catalog_paths(repo, args, {"QUORUNE_PINNED_CARD_DB": str(pinned)})

    def test_a_zero_exit_without_a_ran_case_is_not_evidence(self):
        for text, expected in (
            ("", False),
            ("Ran 0 tests in 0.0s\nOK\n", False),
            ("Ran 1 test in 0.1s\nOK (skipped=1)\n", False),
            ("Ran 2 tests in 0.1s\nFAILED (errors=1)\n", False),
            ("Ran 2 tests in 0.2s\nOK (skipped=1)\n", True),
        ):
            with self.subTest(text=text):
                receipt = {"returncode": 0, **paired.parse_unittest_output(text)}
                self.assertEqual(paired.lane_passed(receipt), expected)
                self.assertFalse(paired.lane_passed({**receipt, "returncode": 1}))


if __name__ == "__main__":
    unittest.main()
