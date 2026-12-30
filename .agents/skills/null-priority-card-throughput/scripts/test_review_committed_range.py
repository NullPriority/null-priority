"""Read-only range and export checks with an in-memory Git object inventory."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import review_committed_range as review


BASE = "1" * 40
HEAD = "2" * 40
TREE = "a" * 40


class CommittedRangeTests(unittest.TestCase):
    def test_range_requires_full_commit_ids_and_exact_parent_edges(self):
        row = f"{HEAD} {TREE} {BASE}\n"
        self.assertEqual(
            review.linear_history(BASE, HEAD, row.encode()),
            [{"commit": HEAD, "tree": TREE, "parent": BASE}],
        )
        for value in ("", row.replace(BASE, TREE), row.rstrip() + " " + HEAD, row.replace(HEAD, HEAD[:9])):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review.linear_history(BASE, HEAD, value.encode())

    def test_changed_tests_need_one_primary_shard_and_retire_deleted_entries(self):
        rows = [
            {"path": "tests/test_added.py", "status": "A"},
            {"path": "tests/test_existing.py", "status": "M"},
            {"path": "tests/test_removed.py", "status": "D"},
            {"path": "tests/common.py", "status": "M"},
        ]
        manifest = {"primary_shards": {"one": ["tests.test_added", "test_existing", "test_removed"],
                                       "two": ["test_existing"]}}
        self.assertEqual(
            review.test_routes(rows, manifest)["routing_errors"],
            ["test_added", "test_existing", "test_removed"],
        )
        manifest["primary_shards"] = {"one": ["test_added", "test_existing"]}
        self.assertFalse(review.test_routes(rows, manifest)["routing_errors"])

    def test_export_uses_pinned_bytes_and_refuses_changes_omissions_or_extras(self):
        payload = b"one\ntwo\n"
        entries = {"test.txt": (review._blob_id(payload), "100644")}
        with TemporaryDirectory() as dirname:
            directory = Path(dirname)
            path = directory / "test.txt"
            with self.assertRaises(ValueError):
                review.verify_export(directory, entries)
            path.write_bytes(payload)
            self.assertEqual(review.verify_export(directory, entries), 1)
            path.write_bytes(b"one\r\ntwo\r\n")
            with self.assertRaises(ValueError):
                review.verify_export(directory, entries)
            path.write_bytes(payload)
            (directory / "untracked.txt").write_bytes(payload)
            with self.assertRaises(ValueError):
                review.verify_export(directory, entries)

    def test_unsafe_export_names_or_link_modes_are_rejected(self):
        with TemporaryDirectory() as dirname:
            directory = Path(dirname).resolve()
            for path in ("../outside", "/absolute", "x/.Git/config", "x/y:z", "a\\b", "trailing/"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    review.export_path(directory, path)
            for mode in ("120000 blob", "160000 commit"):
                row = f"{mode} {HEAD}\tlink\0".encode()
                with patch.object(review, "_git", return_value=row), self.assertRaises(ValueError):
                    review._tree_files(directory, HEAD)

    def test_export_is_fresh_and_stays_outside_the_checkout(self):
        with TemporaryDirectory() as dirname:
            directory = Path(dirname).resolve()
            repo = directory / "repo"
            repo.mkdir()
            with patch.object(review, "_git", return_value=str(repo).encode()):
                with self.assertRaises(ValueError):
                    review.write_export(repo, repo / "bad", {})
                with self.assertRaises(FileExistsError):
                    review.write_export(repo, directory, {})


if __name__ == "__main__":
    unittest.main()
